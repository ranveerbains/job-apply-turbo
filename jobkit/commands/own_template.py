"""jk own-template: set up `documents.resume: own_docx`, the user's own Word design tailored per job.

  status            converter, template, map and approval at a glance
  map [--file F]    propose workspace/own_docx_map.yaml from the .docx (refuses unsafe layouts)
  outline           the template's paragraphs, numbered, with their role in the map
  check             everything a build relies on, plus a preview in reports/own_docx_preview/
  approve           record that the user approved the preview (asks permission in Claude Code)
"""

import shutil
from pathlib import Path

from ..cli import emit
from ..config import dump_yaml, load_config, load_yaml
from ..errors import EXIT_FAIL, EXIT_OK, ConfigError, EnvError
from .. import docx_pdf, own_docx, render_pdf, resume, writing


def _template(ws, config, file_arg=None):
    path = Path(file_arg).expanduser() if file_arg else own_docx.template_path(ws, config)
    if file_arg and not path.is_absolute():
        path = (ws.path / path) if (ws.path / path).exists() else path.resolve()
    return path, own_docx.Template.open(path)


def _relative(ws, path: Path) -> str:
    try:
        return str(path.resolve().relative_to(ws.path))
    except ValueError:
        return str(path)


def status(args, ws) -> int:
    config = load_config(ws)
    converter = docx_pdf.find()
    info = {"mode": config.get("documents.resume"), "template": config.get("documents.own_docx"),
            "converter": converter["label"] if converter else None, "map": own_docx.map_path(ws).exists(),
            "approval": ""}
    lines = [f"documents.resume: {info['mode']}",
             f"PDF converter: {docx_pdf.describe() or 'none. ' + docx_pdf.NO_CONVERTER}",
             f"template: {info['template'] or '(documents.own_docx not set)'}",
             f"map: {'yes' if info['map'] else 'no (./jk own-template map)'}"]
    if info["template"] and info["map"]:
        info["approval"] = own_docx.approval_problem(ws, config) or "approved"
        lines.append(f"approval: {info['approval']}")
    emit(args, info, "\n".join(lines))
    return EXIT_OK if converter else EXIT_FAIL


def make_map(args, ws) -> int:
    config = load_config(ws)
    target = own_docx.map_path(ws)
    if target.exists() and not args.force:
        raise ConfigError(f"{target.name} exists: use --force to replace it (your edits to it would be lost)")
    try:
        path, t = _template(ws, config, args.file)
        problems = own_docx.refusals(t)
        if problems:
            raise own_docx.Refused(problems)
        data = load_yaml(ws.resume, default=None) if ws.resume.exists() else None
        mp = own_docx.propose(t, data)
        if not mp["sections"]:
            raise own_docx.Refused(["no section headings were found outside tables (for example EXPERIENCE). "
                                    "Layouts that put the whole resume in table columns or text boxes cannot be "
                                    "tailored safely"])
    except own_docx.Refused as exc:
        return _refused(args, exc)
    own_docx.write_map(ws, mp, _relative(ws, path))
    problems = own_docx.validate_map(t, mp)
    wrote = [str(target)]
    if args.write_resume:
        existing = load_yaml(ws.resume, default=None) or {}
        if ws.resume.exists():
            ws.backups.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(ws.resume, ws.backups / "resume.before-own-template.yaml")
        data = {"sections": own_docx.resume_sections(t, mp), "tracks": existing.get("tracks") or {}}
        chips = own_docx.template_chips(t, mp)
        if chips:     # the template's chips first, then any the user already approved
            seen = {own_docx.norm(c) for c in chips}
            data["chips"] = chips + [c for c in existing.get("chips") or [] if own_docx.norm(c) not in seen]
        _seed_tracks(t, mp, data, config)
        pruned = _prune_tracks(data)
        dump_yaml(ws.resume, data)
        wrote.append(str(ws.resume))
        if pruned:
            wrote.append(f"(removed from tracks, not in your template: {', '.join(pruned)})")
    report = {"ok": not problems, "wrote": wrote, "problems": problems, "outline": own_docx.outline(t, mp)}
    text = [f"wrote {', '.join(wrote)}", "", *report["outline"], ""]
    text += [f"FIX {m}" for m in problems] or ["the map is consistent; next: ./jk own-template check"]
    emit(args, report, "\n".join(text))
    return EXIT_FAIL if problems else EXIT_OK


def _seed_tracks(t, mp, data, config):
    """Start each track's headline and summary from the template's own, so a first preview changes nothing."""
    headline = t.text(mp["headline"]["p"]).strip() if mp.get("headline") else ""
    summary = [" ".join(t.text(i).split()) for i in (mp.get("summary") or {}).get("paras") or []]
    for track in config.data.get("tracks") or []:
        block = data["tracks"].setdefault(track.get("id"), {}) or {}
        data["tracks"][track.get("id")] = block
        if headline and not block.get("headline"):
            block["headline"] = headline
        if summary and not block.get("summary"):
            block["summary"] = summary


def _prune_tracks(data) -> list:
    """Drop track orders and hides that name ids the template does not have. Returns what was dropped."""
    index = resume.index(data)
    dropped = []
    for block in (data.get("tracks") or {}).values():
        if not isinstance(block, dict):
            continue
        for key in ("section_order", "hide"):
            keep = [i for i in block.get(key) or [] if i in index]
            dropped += [i for i in block.get(key) or [] if i not in index]
            if key in block:
                block[key] = keep
        orders = block.get("bullet_order") or {}
        for entry_id in list(orders):
            if index.get(entry_id, ("",))[0] != "entry":
                dropped.append(entry_id)
                del orders[entry_id]
                continue
            keep = [b for b in orders[entry_id] or [] if index.get(b, ("", None, None))[2] == entry_id]
            dropped += [b for b in orders[entry_id] or [] if b not in keep]
            orders[entry_id] = keep
    return list(dict.fromkeys(dropped))


def _refused(args, exc) -> int:
    lines = ["Your Word file cannot be tailored safely:"] + [f"  - {r}" for r in exc.reasons]
    lines += ["", "Fix the file and run this again, or choose another resume option: documents.resume: tailored "
              "(the built-in template, tailored per job) or fixed (your own PDF, sent unchanged)."]
    emit(args, {"ok": False, "refused": exc.reasons}, "\n".join(lines))
    return EXIT_FAIL


def show_outline(args, ws) -> int:
    config = load_config(ws)
    try:
        _, t = _template(ws, config, args.file)
    except own_docx.Refused as exc:
        return _refused(args, exc)
    mp = load_yaml(own_docx.map_path(ws), default=None)
    lines = own_docx.outline(t, mp if isinstance(mp, dict) and mp.get("sections") else None)
    emit(args, {"outline": lines}, "\n".join(["   #  place          * = bullet  role in the map           text",
                                              *lines]))
    return EXIT_OK


def run_checks(ws, config, track=None, preview=True) -> dict:
    """Everything a job build relies on. {'fails', 'warns', 'files', 'pages'}."""
    fails, warns, files, pages = [], [], [], None
    try:
        path, t = _template(ws, config)
        problems = own_docx.refusals(t)
        if problems:
            raise own_docx.Refused(problems)
    except own_docx.Refused as exc:
        return {"fails": exc.reasons, "warns": [], "files": [], "pages": None, "refused": True}
    mp = own_docx.load_map(ws)
    problems = own_docx.validate_map(t, mp)
    if problems:
        return {"fails": [f"map: {m}" for m in problems], "warns": [], "files": [], "pages": None}
    data = resume.load_resume(ws)
    fails += own_docx.compare_resume(t, mp, data)

    # Round trip: an empty spec must give back the same document, part for part.
    same = own_docx.render(t, mp, data, {"track": None})
    out = own_docx.Template(same.data)
    if [own_docx.xml_bytes(p) for p in out.paras] != [own_docx.xml_bytes(p) for p in t.paras]:
        fails.append("round trip: re-saving without changes altered a paragraph")
    import io
    import zipfile
    with zipfile.ZipFile(io.BytesIO(same.data)) as z:
        for name in t.zip.namelist():
            if name != "word/document.xml" and z.read(name) != t.zip.read(name):
                fails.append(f"round trip: {name} changed")

    # Each editable paragraph takes a reworded first and last word without losing its formatting.
    ix = own_docx.Index(t, mp)
    targets = [i for i, owner in ix.owner.items() if ix.kind.get(owner) in
               ("headline", "summary", "bullet", "item", "line", "text", "chip")]
    for i in sorted(targets):
        warn = _probe(t, i)
        if warn:
            warns.append(f"paragraph {i} ({ix.owner[i]}): {warn}; it can still be moved or hidden")

    # Banned terms and hidden characters in the template would fail every build. Its style is the user's own.
    rules = writing.load_rules()
    result = writing.check_text(own_docx.docx_text(t.data), "resume", rules=rules, guard=config.get("guard") or {})
    if result["guard"] or result["hidden"]:
        fails += [f"your template: {m}" for m in writing.describe({**result, "hard": [], "soft": []})]
    warns += [f"your template (your own wording, not blocked): {m}"
              for m in writing.describe({**result, "guard": [], "hidden": []})]

    if preview:
        converter = docx_pdf.find()
        if not converter:
            fails.append(docx_pdf.NO_CONVERTER)
        else:
            track = track or config.track()["id"]
            out_dir = ws.reports / "own_docx_preview"
            out_dir.mkdir(parents=True, exist_ok=True)
            docx_path = out_dir / f"{config.file_prefix}_Resume.docx"
            pdf_path = out_dir / f"{config.file_prefix}_Resume.pdf"
            rendered = own_docx.render(t, mp, data, {"track": track})
            docx_path.write_bytes(rendered.data)
            docx_pdf.convert(docx_path, pdf_path)
            pages = render_pdf.page_count(pdf_path.read_bytes())
            files = [str(docx_path), str(pdf_path)]
            limit = int((config.get("documents.max_pages") or {}).get("resume") or 2)
            if pages > limit:
                warns.append(f"the preview is {pages} pages (limit {limit}): each job's spec.trim_order must cut it")
            body = writing.flat(writing.read_text(pdf_path)).lower()
            if not body:
                fails.append("the PDF has no extractable text (an applicant tracking system could not read it)")
            for label, value in (("name", config.full_name), ("email", config.get("person.email"))):
                if body and value and writing.flat(str(value)).lower() not in body:
                    fails.append(f"the PDF text does not contain your {label} ({value}): is it in a picture "
                                 "or text box?")
            squashed = "".join(body.split())
            unreadable = [i for i in targets if "".join(t.text(i).lower().split())[:60] not in squashed]
            if body and unreadable:
                warns.append(f"{len(unreadable)} mapped paragraph(s) do not come out word for word in the PDF text "
                             f"(first: paragraph {unreadable[0]}); check hyphenation or special characters")
    return {"fails": fails, "warns": warns, "files": files, "pages": pages}


def _probe(t, i) -> str:
    """'' if paragraph i can be reworded at both ends; otherwise why not."""
    original = t.text(i)
    lead = own_docx.glyph_lead(original)
    words = original[len(lead):].split(" ")
    if not "".join(words).strip():
        return "it has no text"
    for n in (0, len(words) - 1):
        trial = t.fresh()
        p = trial.paras[i]
        changed = list(words)
        changed[n] = "Reworded" if changed[n].strip() else changed[n]
        before = {own_docx.xml_bytes(r.find(own_docx.w("rPr"))) for r in own_docx.runs_of(p)
                  if r.find(own_docx.w("rPr")) is not None}
        ppr = p.find(own_docx.w("pPr"))
        ppr_xml = own_docx.xml_bytes(ppr) if ppr is not None else b""
        try:
            own_docx.set_text(p, lead + " ".join(changed))
        except own_docx.EditError as exc:
            return f"cannot be reworded ({exc})"
        after = {own_docx.xml_bytes(r.find(own_docx.w("rPr"))) for r in own_docx.runs_of(p)
                 if r.find(own_docx.w("rPr")) is not None}
        if not after <= before or (own_docx.xml_bytes(ppr) if ppr is not None else b"") != ppr_xml:
            return "rewording changed its formatting"
    return ""


def check(args, ws) -> int:
    config = load_config(ws)
    if config.get("documents.resume") != "own_docx":
        raise ConfigError("documents.resume is not own_docx")
    result = run_checks(ws, config, args.track)
    lines = [f"FAIL {m}" for m in result["fails"]] + [f"WARN {m}" for m in result["warns"]]
    if result["files"]:
        lines.append(f"preview ({result['pages']} page{'s' if result['pages'] != 1 else ''}): " +
                     ", ".join(result["files"]))
    if not result["fails"]:
        lines.append("PASS: show the user the preview PDF; after they agree, ./jk own-template approve")
    elif result.get("refused"):
        lines.append("Choose documents.resume: tailored or fixed instead, or fix the file and run ./jk "
                     "own-template map --force")
    emit(args, {"ok": not result["fails"], **result}, "\n".join(lines))
    return EXIT_FAIL if result["fails"] else EXIT_OK


def approve(args, ws) -> int:
    config = load_config(ws)
    if config.get("documents.resume") != "own_docx":
        raise ConfigError("documents.resume is not own_docx")
    if not docx_pdf.find():
        raise EnvError(docx_pdf.NO_CONVERTER)
    result = run_checks(ws, config)
    if result["fails"]:
        emit(args, {"ok": False, **result}, "\n".join(["not approved: the check fails"] +
                                                     [f"FAIL {m}" for m in result["fails"]]))
        return EXIT_FAIL
    record = own_docx.record_approval(ws, config)
    emit(args, {"ok": True, **record}, f"approved {record['template']} with its map ({record['approved']})")
    return EXIT_OK


def register(subparsers, common):
    parser = subparsers.add_parser("own-template", parents=[common],
                                   help="tailor your own Word resume: map, check and approve it")
    sub = parser.add_subparsers(dest="action", metavar="<action>", required=True)
    add = sub.add_parser
    sub.add_parser = lambda name, **kw: add(name, **{"allow_abbrev": False, **kw})
    sub.add_parser("status", parents=[common], help="converter, template, map, approval").set_defaults(func=status)
    p = sub.add_parser("map", parents=[common], help="propose own_docx_map.yaml from your .docx")
    p.add_argument("--file", help="the .docx (default documents.own_docx)")
    p.add_argument("--write-resume", action="store_true",
                   help="also write resume.yaml sections from the template (old file kept in state/backups)")
    p.add_argument("--force", action="store_true", help="replace an existing map")
    p.set_defaults(func=make_map)
    p = sub.add_parser("outline", parents=[common], help="numbered paragraphs and their roles")
    p.add_argument("--file")
    p.set_defaults(func=show_outline)
    p = sub.add_parser("check", parents=[common], help="check the map, round trip and preview")
    p.add_argument("--track")
    p.set_defaults(func=check)
    sub.add_parser("approve", parents=[common], help="record the user's approval").set_defaults(func=approve)
