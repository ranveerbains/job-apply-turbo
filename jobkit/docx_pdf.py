"""Turn a .docx into a PDF with an office program already on the computer.

Only `documents.resume: own_docx` needs this: the user's own Word design can
only be laid out by a word processor. Microsoft Word (macOS or Windows) is
tried first, because the design was most likely made in it; LibreOffice
(free, any system) second. No Python package is added for this.

`JOBKIT_DOCX_CONVERTER` forces one: `word`, `libreoffice`, or the full path
of a `soffice` program.
"""

import os
import shutil
import subprocess
import sys
import tempfile
import time
import uuid
from pathlib import Path

from .errors import EnvError
from .locking import locked

TIMEOUT = 150
MAC_WORD = Path("/Applications/Microsoft Word.app")
# Word on macOS is sandboxed: it opens files in its own container without asking for access.
MAC_WORD_TMP = Path.home() / "Library" / "Containers" / "com.microsoft.Word" / "Data" / "tmp" / "jobkit_export"
# Word also unpacks the fonts embedded in a document into its own cache while it lays the page out,
# and never removes them. Each conversion would leave about 8 MB behind, so the files this
# conversion made are removed once the PDF is written.
MAC_WORD_CACHE = Path.home() / "Library" / "Containers" / "com.microsoft.Word" / "Data" / "tmp" / "Content.MSO"
NO_CONVERTER = ("no PDF converter found. Your own Word design needs Microsoft Word or LibreOffice to become a "
                "PDF. Install LibreOffice (free, https://www.libreoffice.org/download/) or Microsoft Word, "
                "then run ./jk doctor. Until then choose documents.resume: tailored (the built-in template) "
                "or fixed (your own PDF, sent unchanged)")


def _soffice_paths() -> list:
    found = [shutil.which(name) for name in ("soffice", "libreoffice", "lowriter")]
    if sys.platform == "darwin":
        found.append("/Applications/LibreOffice.app/Contents/MacOS/soffice")
    elif os.name == "nt":
        for root in (os.environ.get("ProgramFiles"), os.environ.get("ProgramFiles(x86)")):
            if root:
                found.append(str(Path(root) / "LibreOffice" / "program" / "soffice.exe"))
    return [p for p in found if p and Path(p).is_file()]


def _windows_word() -> str | None:
    if os.name != "nt" or not shutil.which("powershell"):
        return None
    for root in (os.environ.get("ProgramFiles"), os.environ.get("ProgramFiles(x86)")):
        if not root:
            continue
        for sub in ("Microsoft Office/root/Office16", "Microsoft Office/Office16", "Microsoft Office/Office15"):
            exe = Path(root) / sub / "WINWORD.EXE"
            if exe.is_file():
                return str(exe)
    return None


def find() -> dict | None:
    """{'name': 'word'|'libreoffice', 'label': ..., 'path': ...} or None."""
    forced = (os.environ.get("JOBKIT_DOCX_CONVERTER") or "").strip()
    word = None
    if sys.platform == "darwin" and MAC_WORD.is_dir() and shutil.which("osascript"):
        word = {"name": "word", "label": "Microsoft Word", "path": str(MAC_WORD)}
    elif _windows_word():
        word = {"name": "word", "label": "Microsoft Word", "path": _windows_word()}
    office = _soffice_paths()
    libre = {"name": "libreoffice", "label": "LibreOffice", "path": office[0]} if office else None
    if forced.lower() == "word":
        return word
    if forced.lower() == "libreoffice":
        return libre
    if forced:
        return {"name": "libreoffice", "label": "LibreOffice", "path": forced} if Path(forced).is_file() else None
    return word or libre


def describe() -> str:
    found = find()
    return f"{found['label']} ({found['path']})" if found else ""


def _run(command: list, what: str) -> None:
    try:
        result = subprocess.run(command, capture_output=True, text=True, timeout=TIMEOUT)
    except subprocess.TimeoutExpired:
        raise EnvError(f"{what} took longer than {TIMEOUT} seconds (a dialog may be open in it)")
    except OSError as exc:
        raise EnvError(f"{what} could not start: {exc}")
    if result.returncode != 0:
        detail = " ".join((result.stderr or result.stdout or "").split())[:200]
        raise EnvError(f"{what} failed ({detail or f'exit {result.returncode}'})")


def _libreoffice(soffice: str, src: Path, dst: Path) -> None:
    with tempfile.TemporaryDirectory(prefix="jobkit_lo_") as tmp:
        profile = Path(tmp) / "profile"           # a private profile lets several conversions run at once
        work = Path(tmp) / "in.docx"
        shutil.copyfile(src, work)
        _run([soffice, f"-env:UserInstallation={profile.as_uri()}", "--headless", "--norestore",
              "--convert-to", "pdf", "--outdir", tmp, str(work)], "LibreOffice")
        made = Path(tmp) / "in.pdf"
        if not made.is_file():
            raise EnvError("LibreOffice did not write a PDF")
        shutil.move(str(made), dst)


def _cache_names(cache: Path) -> set:
    try:
        return {entry.name for entry in os.scandir(cache)}
    except OSError:
        return set()


def _sweep_cache(cache: Path, before: set, started: float) -> None:
    """Delete what Word added to its cache during this conversion. Never touches older files."""
    try:
        entries = list(os.scandir(cache))
    except OSError:
        return
    for entry in entries:
        try:
            if entry.name in before or not entry.is_file(follow_symlinks=False):
                continue
            if entry.stat(follow_symlinks=False).st_mtime >= started - 2:
                os.unlink(entry.path)
        except OSError:
            continue                              # in use, or already gone: leave it


_MAC_SCRIPT = """
on run argv
  set src to item 1 of argv
  set dst to item 2 of argv
  set srcName to do shell script "basename " & quoted form of src
  with timeout of 120 seconds
    tell application "Microsoft Word"
      open POSIX file src
      set d to missing value
      repeat 40 times
        try
          set d to document srcName
          exit repeat
        end try
        delay 0.5
      end repeat
      if d is missing value then error "the document did not open"
      save as d file name dst file format format PDF
      close d saving no
    end tell
  end timeout
end run
"""

_WIN_SCRIPT = """
$ErrorActionPreference = 'Stop'
$word = New-Object -ComObject Word.Application
$word.Visible = $false
$word.DisplayAlerts = 0
try {
  $doc = $word.Documents.Open($args[0], $false, $true)
  $doc.SaveAs([ref]$args[1], [ref]17)
  $doc.Close([ref]$false)
} finally { $word.Quit() }
"""


def _word(src: Path, dst: Path) -> None:
    # Word handles one document at a time: a lock lets parallel lanes queue for it.
    with locked(Path(tempfile.gettempdir()) / "jobkit_word", timeout=TIMEOUT * 2, stale=TIMEOUT * 2):
        if sys.platform == "darwin":
            MAC_WORD_TMP.mkdir(parents=True, exist_ok=True)
            tag = uuid.uuid4().hex[:10]
            work, made = MAC_WORD_TMP / f"{tag}.docx", MAC_WORD_TMP / f"{tag}.pdf"
            shutil.copyfile(src, work)
            before, started = _cache_names(MAC_WORD_CACHE), time.time()
            try:
                try:
                    result = subprocess.run(["osascript", "-", str(work), str(made)], input=_MAC_SCRIPT,
                                            capture_output=True, text=True, timeout=TIMEOUT)
                except subprocess.TimeoutExpired:
                    raise EnvError(f"Microsoft Word took longer than {TIMEOUT} seconds (a dialog may be open in it)")
                if not made.is_file():
                    detail = " ".join((result.stderr or result.stdout or "").split())[:200]
                    raise EnvError(f"Microsoft Word did not write a PDF ({detail or 'no message'}). If Word "
                                   "asked for permission or showed a dialog, answer it and build again")
                shutil.move(str(made), dst)
            finally:
                for path in (work, made):
                    path.unlink(missing_ok=True)
                _sweep_cache(MAC_WORD_CACHE, before, started)
        else:
            with tempfile.TemporaryDirectory(prefix="jobkit_word_") as tmp:
                script = Path(tmp) / "export.ps1"
                script.write_text(_WIN_SCRIPT, encoding="utf-8")
                work, made = Path(tmp) / "in.docx", Path(tmp) / "in.pdf"
                shutil.copyfile(src, work)
                _run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(script),
                      str(work), str(made)], "Microsoft Word")
                if not made.is_file():
                    raise EnvError("Microsoft Word did not write a PDF")
                shutil.move(str(made), dst)


def convert(src, dst) -> str:
    """Write `dst` (PDF) from `src` (DOCX). Returns the converter's label. Raises EnvError."""
    src, dst = Path(src).resolve(), Path(dst).resolve()
    found = find()
    if not found:
        raise EnvError(NO_CONVERTER)
    dst.parent.mkdir(parents=True, exist_ok=True)
    if found["name"] == "word":
        _word(src, dst)
    else:
        _libreoffice(found["path"], src, dst)
    if not dst.is_file() or dst.stat().st_size == 0:
        raise EnvError(f"{found['label']} wrote no PDF")
    return found["label"]
