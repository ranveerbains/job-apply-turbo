"""One folder per application: workspace/applications/<bucket>/<Country>/<ID>_<Company>_<Role>/ (jobkit.layout)."""

import hashlib
import json
import os
import re
from pathlib import Path

from .config import _yaml
from .errors import CheckFailed


def slug(value: str, limit: int = 40) -> str:
    words = re.sub(r"[^A-Za-z0-9]+", " ", value or "").split()
    return "".join(w[:1].upper() + w[1:] for w in words)[:limit] or "Unknown"


def sha256(path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


class JobFolder:
    def __init__(self, path):
        self.path = Path(path)
        p = self.path
        self.jd = p / "jd.md"
        self.score = p / "score.json"
        self.fit_new = p / "fit.md"
        self.fit_legacy = p / "analysis.md"     # the name before fit.md; older job folders still have it
        self.spec = p / "spec.json"
        self.changes = p / "changes.md"
        self.form_questions = p / "form_questions.json"
        self.answers_draft = p / "answers_draft.md"
        self.form_dump = p / "form_dump.json"
        self.reviews = p / "reviews.json"
        self.submission = p / "submission.md"

    @property
    def fit(self) -> Path:
        """The fit verdict file: fit.md, or analysis.md in a folder written before the rename."""
        if not self.fit_new.exists() and self.fit_legacy.exists():
            return self.fit_legacy
        return self.fit_new

    def read_json(self, path, default=None):
        path = Path(path)
        if not path.exists():
            return default
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except json.JSONDecodeError as exc:
            raise CheckFailed(f"{path.name} is not valid JSON: {exc}")

    def write_json(self, path, data) -> None:
        path = Path(path)
        temp = path.with_name(path.name + ".tmp")
        temp.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        os.replace(temp, path)      # reviews.json and score.json are never left half written

    def read_jd(self):
        """Return (front matter dict, description text)."""
        if not self.jd.exists():
            return {}, ""
        text = self.jd.read_text(encoding="utf-8")
        match = re.match(r"^---\n(.*?)\n---\n?(.*)$", text, re.S)
        if not match:
            return {}, text
        return _yaml().safe_load(match.group(1)) or {}, match.group(2).strip()

    def write_jd(self, meta: dict, description: str) -> None:
        front = _yaml().safe_dump(meta, sort_keys=False, allow_unicode=True, width=200).strip()
        self.jd.write_text(f"---\n{front}\n---\n\n{description.strip()}\n", encoding="utf-8")

    def doc_names(self, config, company: str) -> dict:
        prefix, firm = config.file_prefix, slug(company, 30)
        return {
            "resume_pdf": f"{prefix}_Resume.pdf",
            "resume_docx": f"{prefix}_Resume.docx",
            "letter_pdf": f"{prefix}_CoverLetter_{firm}.pdf",
            "letter_docx": f"{prefix}_CoverLetter_{firm}.docx",
            "statement_pdf": f"{prefix}_Statement_{firm}.pdf",
            "statement_docx": f"{prefix}_Statement_{firm}.docx",
        }


def folder_for(ws, row: dict) -> JobFolder:
    if not row.get("folder"):
        raise CheckFailed(f"{row.get('id')}: no folder recorded")
    path = (ws.path / row["folder"]).resolve()
    if not path.exists() and ws.applications.is_dir():
        # moved by hand inside applications/: find it by its name, which never changes
        found = [p for p in ws.applications.rglob(Path(row["folder"]).name) if p.is_dir()]
        if len(found) == 1:
            path = found[0].resolve()
    if ws.path not in path.parents:
        raise CheckFailed(f"{row.get('id')}: folder is outside the workspace")
    return JobFolder(path)


def add_job(ws, editor, job, **fields) -> dict:
    """Create the tracker row, the folder and jd.md for a models.Job."""
    from .closing import clean, from_text

    closes = clean(job.closes) or from_text(job.description, country=job.country)
    values = dict(company=job.company, role=job.title, location=job.location, country=job.country,
                  source=job.source, posted=job.posted, salary=job.salary,
                  apply_url=job.apply_url or job.url, source_id=job.source_id, closes=closes)
    values.update(fields)
    row = editor.add(**values)
    from .layout import layout_of, target
    row["folder"] = f"{row['id']}_{slug(job.company, 30)}_{slug(job.title)}"   # the name; target() places it
    row["folder"] = target(ws, row, layout_of(ws))
    folder = JobFolder(ws.path / row["folder"])
    folder.path.mkdir(parents=True, exist_ok=True)
    meta = {"id": row["id"], "company": job.company, "role": job.title, "location": job.location,
            "country": job.country, "apply_url": job.apply_url or job.url, "source_url": job.url,
            "source": job.source, "posted": job.posted, "employment_type": job.employment_type,
            "salary": job.salary, "closes": closes}
    folder.write_jd(meta, job.description)
    return row
