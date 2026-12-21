"""jk build: render the resume, cover letter and statement, trim to page limits, check the result.

Results go into a marked block at the end of changes.md. That block is cut out
before any check reads changes.md, so a check can never pass by finding the
output of an earlier build.
"""

import re
import shutil
from pathlib import Path

from ..cli import emit
from ..config import load_config
from ..errors import CheckFailed, ConfigError, EnvError, EXIT_FAIL, EXIT_OK, EXIT_USAGE
from .. import docx_pdf, own_docx, render_docx, render_pdf, resume, writing
from ..safety import JobContext, other_companies_in
from ..text import same_company
from ..tracker import now

BLOCK_START = "<!-- jk build: start. Written by ./jk build; no check reads this block. -->"
BLOCK_END = "<!-- jk build: end -->"
_BLOCK = re.compile(r"<!-- jk build: start.*?(?:<!-- jk build: end -->|\Z)", re.S)


def doc_writer_notes(changes_text: str) -> str:
    """changes.md without any block `build` wrote."""
    return _BLOCK.sub("", changes_text or "")


def write_block(path: Path, lines: list) -> None:
    current = path.read_text(encoding="utf-8") if path.exists() else ""
    kept = doc_writer_notes(current).rstrip()
    block = "\n".join([BLOCK_START, "## Build", *lines, BLOCK_END])
    path.write_text((kept + "\n\n" if kept else "") + block + "\n", encoding="utf-8")


def header_model(config) -> dict:
    return {"name": config.full_name, "contact": resume.contact_parts(config), "headline": "", "summary": [],
            "sections": []}


def _text_check(name: str, body: str, kind: str, config, rules, fails, results, own_text=None):
    result = writing.check_text(body, kind, rules=rules, guard=config.get("guard") or {}, own_text=own_text)
    results[name] = result
    if not result["ok"]:
        fails += writing.describe(result, name)


def _pdf_check(path: Path, config, fails):
    body = writing.flat(writing.read_text(path)).lower()
    if not body:
        fails.append(f"{path.name}: no text can be extracted (an ATS could not read it)")
        return
    for label, value in (("name", config.full_name), ("email", config.get("person.email"))):
        if value and writing.flat(str(value)).lower() not in body:
            fails.append(f"{path.name}: the extracted text does not contain your {label} ({value})")


def _render_resume(data, config, spec, fonts_text, base_dir, trims, max_pages):
    hidden = []
    trims = list(trims or [])
    fonts = render_pdf.pick_fonts(fonts_text, config.get("documents.font_path"), base_dir)
    paper = config.get("documents.paper") or "A4"
    while True:
        model = resume.compose(data, config, spec, hidden)
        pdf = render_pdf.resume_pdf(model, paper, fonts)
        pages = render_pdf.page_count(pdf)
        if pages <= max_pages or not trims:
            return model, pdf, pages, hidden, fonts
        hidden.append(trims.pop(0))


def _own_resume(ws, config, data, spec, docx_out: Path, pdf_out: Path, max_pages: int, trims, approved=True):
    """The user's own .docx with the spec applied, trimmed to the page limit. (rendered, pages, hidden, template)."""
    if approved:
        problem = own_docx.approval_problem(ws, config)
        if problem:
            raise ConfigError(problem)
    template = own_docx.Template.open(own_docx.template_path(ws, config))
    mp = own_docx.load_map(ws)
    mismatch = own_docx.compare_resume(template, mp, data)
    if mismatch:
        raise ConfigError("resume.yaml no longer matches your Word template (" + "; ".join(mismatch[:3]) +
                          "). Run ./jk own-template check")
    if not docx_pdf.find():
        raise EnvError(docx_pdf.NO_CONVERTER)
    hidden, trims = [], list(trims or [])
    while True:
        rendered = own_docx.render(template, mp, data, spec, hidden)
        docx_out.write_bytes(rendered.data)
        docx_pdf.convert(docx_out, pdf_out)
        pages = render_pdf.page_count(pdf_out.read_bytes())
        if pages <= max_pages or not trims:
            return rendered, pages, hidden, template
        hidden.append(trims.pop(0))


def _own_letter(ws, config, data, spec, letter, date_text, docx_out: Path, pdf_out: Path, warns) -> str | None:
    """The letter in the user's own Word design (header, page setup, fonts, footer). None, with a warning,
    when that cannot be made: the caller then uses the built-in layout."""
    try:
        problem = own_docx.approval_problem(ws, config)
        if problem:
            raise ConfigError(problem)
        if not docx_pdf.find():
            raise EnvError(docx_pdf.NO_CONVERTER)
        template = own_docx.Template.open(own_docx.template_path(ws, config))
        made = own_docx.letter_docx(template, own_docx.load_map(ws), data, spec, letter, config.full_name,
                                    date_text)
        docx_out.write_bytes(made)
        return docx_pdf.convert(docx_out, pdf_out)
    except (CheckFailed, ConfigError, EnvError, OSError) as exc:
        for path in (docx_out, pdf_out):
            path.unlink(missing_ok=True)
        warns.append(f"cover letter: built-in layout used, not your Word design ({str(exc)[:160]})")
        return None


def _all_text(config, data, spec) -> str:
    parts = [config.full_name, " ".join(resume.contact_parts(config)), str(spec.get("headline") or ""),
             " ".join(spec.get("summary") or []), " ".join((spec.get("rewrite") or {}).values())]
    if data:
        parts.append(resume.model_text(resume.compose(data, config, spec if spec.get("track") else
                                                      {"track": None})))
        parts += [str(s.get("title", "")) for s in data["sections"]]
        parts += [str(e.get(k, "")) for s in data["sections"] for e in s.get("entries") or []
                  for k in ("title", "org", "location")]
    for value in (spec.get("skills") or {}).items():
        parts.append(f"{value[0]} {' '.join(value[1] or [])}")
    parts += [str(c) for c in spec.get("chips") or []]
    letter, statement = spec.get("letter") or {}, spec.get("statement") or {}
    parts += [str(v) for k, v in letter.items() if isinstance(v, str)] + list(letter.get("paragraphs") or [])
    parts.append(str(statement.get("title") or ""))
    parts += [f"{s.get('criterion', '')} {s.get('response', '')}" for s in statement.get("sections") or []]
    return "\n".join(parts)


def build_base(args, ws) -> int:
    config = load_config(ws)
    data = resume.load_resume(ws)
    track = args.track or config.track()["id"]
    config.track(track)
    spec = {"track": track}
    out = Path(args.out).expanduser() if args.out else ws.reports / f"base_{track}"
    out.mkdir(parents=True, exist_ok=True)
    max_pages = int((config.get("documents.max_pages") or {}).get("resume") or 2)
    pdf_path = out / f"{config.file_prefix}_Resume.pdf"
    if config.get("documents.resume") == "own_docx":
        _, pages, _, _ = _own_resume(ws, config, data, spec, out / f"{config.file_prefix}_Resume.docx", pdf_path,
                                     max_pages, [], approved=False)
    else:
        model, pdf, pages, _, _ = _render_resume(data, config, spec, _all_text(config, data, spec), ws.path, [],
                                                 max_pages)
        pdf_path.write_bytes(pdf)
        render_docx.resume_docx(model, config.get("documents.paper") or "A4",
                                out / f"{config.file_prefix}_Resume.docx")
    fails, warns = [], []
    _pdf_check(pdf_path, config, fails)
    if pages > max_pages:
        warns.append(f"base resume is {pages} pages (limit {max_pages}): a job build trims with spec.trim_order")
    emit(args, {"files": [str(pdf_path)], "pages": pages, "fails": fails, "warns": warns},
         "\n".join([f"wrote {pdf_path} ({pages} page{'s' if pages != 1 else ''})"] +
                   [f"FAIL {m}" for m in fails] + [f"WARN {m}" for m in warns]))
    return EXIT_FAIL if fails else EXIT_OK


def build_job(args, ws) -> int:
    config = load_config(ws)
    ctx = JobContext(ws, args.id, config=config)
    folder, names = ctx.folder, ctx.names
    fails, warns, done = [], [], []
    fixed = config.get("documents.resume") == "fixed"
    own = config.get("documents.resume") == "own_docx"
    max_pages = {k: int(v) for k, v in (config.get("documents.max_pages") or {}).items() if v}
    spec = folder.read_json(folder.spec)
    data = None if fixed else resume.load_resume(ws)
    if spec is None:
        if fixed:
            spec = {}
        else:
            score = folder.read_json(folder.score, default={}) or {}
            track = score.get("track") if score.get("track") in [t.get("id") for t in config.data["tracks"]] else None
            spec = {"track": track or config.track()["id"]}
            warns.append(f"no spec.json: built the base '{spec['track']}' track")
    if not isinstance(spec, dict):
        raise ConfigError("spec.json must be a JSON object")
    if not fixed:
        extra = own_docx.SUMMARY_IDS if own else ()
        errors = resume.validate_spec(spec, data, config, extra_ids=extra)
        if spec.get("chips") and not own:
            errors.append("chips: only your own Word template (documents.resume: own_docx) has a chip grid")
        if own and not errors:
            mp = own_docx.load_map(ws)
            errors = own_docx.spec_errors(own_docx.Template.open(own_docx.template_path(ws, config)), mp, spec)
        if errors:
            emit(args, {"ok": False, "spec_errors": errors}, "spec.json is invalid:\n" + "\n".join(f"  {e}" for e in errors))
            return EXIT_USAGE
    rules = writing.load_rules()
    if rules.get("missing"):
        warns.append("packs/writing_rules.yaml not found: only hidden-character and guard checks ran")
    results = {}
    fonts_text = _all_text(config, data, spec)
    paper = config.get("documents.paper") or "A4"
    model = header_model(config)
    trimmed, pages = [], {}

    # Resume
    resume_pdf = folder.path / names["resume_pdf"]
    if fixed:
        source = Path(str(config.get("documents.fixed_resume") or "")).expanduser()
        source = source if source.is_absolute() else ws.path / source
        if not config.get("documents.fixed_resume") or not source.is_file():
            raise ConfigError(f"documents.resume is fixed but documents.fixed_resume ({source}) is not a file")
        if source.suffix.lower() != ".pdf":
            raise ConfigError("documents.fixed_resume must be a PDF")
        shutil.copyfile(source, resume_pdf)
        pages["resume"] = render_pdf.page_count(resume_pdf.read_bytes())
        done.append(resume_pdf.name)
        if not writing.flat(writing.read_text(resume_pdf)):
            warns.append(f"{resume_pdf.name}: your fixed resume has no extractable text; many ATS cannot read it")
    elif own:
        limit = max_pages.get("resume", 2)
        docx_path = folder.path / names["resume_docx"]
        try:
            rendered, pages["resume"], trimmed, template = _own_resume(
                ws, config, data, spec, docx_path, resume_pdf, limit, spec.get("trim_order"))
        except CheckFailed as exc:          # an unsafe edit or a failed integrity check: nothing is kept
            for path in (docx_path, resume_pdf):
                path.unlink(missing_ok=True)
            fails.append(f"resume: {exc}")
        else:
            done += [resume_pdf.name, names["resume_docx"]]
            if pages["resume"] > limit:
                fails.append(f"resume is {pages['resume']} pages after every trim_order id (limit {limit}): "
                             "add ids to trim_order or shorten bullets")
            _pdf_check(resume_pdf, config, fails)
            # Every word is checked for banned terms; style already in the user's own template is theirs.
            _text_check("resume", rendered.text, "resume", config, rules, fails, results,
                        own_text=own_docx.docx_text(template.data))
            facts = ws.facts.read_text(encoding="utf-8") if ws.facts.exists() else ""
            notes = doc_writer_notes(folder.changes.read_text(encoding="utf-8") if folder.changes.exists() else "")
            claim_fails, claim_warns = resume.claim_checks(spec, data, facts, notes)
            fails += claim_fails
            warns += claim_warns
            added = resume.numbers(rendered.text) - resume.numbers(own_docx.docx_text(template.data)) - \
                resume.numbers(facts)
            if added:
                fails.append(f"resume has numbers in neither your template nor facts.md: {', '.join(sorted(added))}")
    else:
        limit = max_pages.get("resume", 2)
        model, pdf, pages["resume"], trimmed, _ = _render_resume(
            data, config, spec, fonts_text, ws.path, spec.get("trim_order"), limit)
        resume_pdf.write_bytes(pdf)
        render_docx.resume_docx(model, paper, folder.path / names["resume_docx"])
        done += [resume_pdf.name, names["resume_docx"]]
        if pages["resume"] > limit:
            fails.append(f"resume is {pages['resume']} pages after every trim_order id (limit {limit}): "
                         "add ids to trim_order or shorten bullets")
        _pdf_check(resume_pdf, config, fails)
        _text_check("resume", resume.model_text(model), "resume", config, rules, fails, results)
        facts = ws.facts.read_text(encoding="utf-8") if ws.facts.exists() else ""
        notes = doc_writer_notes(folder.changes.read_text(encoding="utf-8") if folder.changes.exists() else "")
        claim_fails, claim_warns = resume.claim_checks(spec, data, facts, notes)
        fails += claim_fails
        warns += claim_warns

    fonts = render_pdf.pick_fonts(fonts_text, config.get("documents.font_path"), ws.path)

    # Cover letter
    letter = dict(spec.get("letter") or {})
    if letter.get("paragraphs"):
        letter["company"] = letter.get("company") or ctx.company
        letter["role"] = letter.get("role") or ctx.role
        if not same_company(letter["company"], ctx.company):
            fails.append(f"the letter is addressed to '{letter['company']}', but this job is at '{ctx.company}'."
                         f" If the tracker holds a job-board or legal-entity name rather than the employer's, run"
                         f" ./jk tracker set {ctx.row['id']} company=<employer>; otherwise fix the letter")
        date_text = resume.letter_date(config.get("documents.spelling") or "en-GB")
        path = folder.path / names["letter_pdf"]
        letter_docx = folder.path / names["letter_docx"]
        design = None
        if own:
            design = _own_letter(ws, config, data, spec, letter, date_text, letter_docx, path, warns)
        if design:
            pdf = path.read_bytes()
        else:
            pdf = render_pdf.letter_pdf(model, letter, paper, fonts, date_text)
            path.write_bytes(pdf)
            render_docx.letter_docx(model, letter, paper, date_text, letter_docx)
        done += [path.name, names["letter_docx"]]
        pages["letter"] = render_pdf.page_count(pdf)
        if pages["letter"] > max_pages.get("letter", 1):
            fails.append(f"cover letter is {pages['letter']} pages (limit {max_pages.get('letter', 1)}): shorten it")
        _pdf_check(path, config, fails)
        body = "\n".join([letter.get("greeting") or "", *letter["paragraphs"], letter.get("closing") or ""])
        _text_check("letter", body, "letter", config, rules, fails, results)
        for name in other_companies_in(body, ctx):
            fails.append(f"letter mentions another company you track: '{name}'")
    elif config.get("documents.cover_letter") == "always":
        fails.append("documents.cover_letter is always, but spec.json has no letter paragraphs")

    # Selection statement
    statement = spec.get("statement") or {}
    if statement.get("sections"):
        pdf = render_pdf.statement_pdf(model, statement, ctx.company, ctx.role, paper, fonts)
        path = folder.path / names["statement_pdf"]
        path.write_bytes(pdf)
        render_docx.statement_docx(model, statement, ctx.company, ctx.role, paper, folder.path / names["statement_docx"])
        done += [path.name, names["statement_docx"]]
        pages["statement"] = render_pdf.page_count(pdf)
        if pages["statement"] > max_pages.get("statement", 3):
            fails.append(f"statement is {pages['statement']} pages (limit {max_pages.get('statement', 3)})")
        _pdf_check(path, config, fails)
        body = "\n\n".join(str(s.get("response", "")) for s in statement["sections"])
        _text_check("statement", body, "letter", config, rules, fails, results)
        for name in other_companies_in(body, ctx):
            fails.append(f"statement mentions another company you track: '{name}'")

    lines = [f"- At: {now()}", f"- Track: {spec.get('track') or '(fixed resume)'}{' (your own .docx)' if own else ''}",
             f"- Files: {', '.join(done)}",
             f"- Pages: {', '.join(f'{k} {v}' for k, v in pages.items())}",
             f"- Trimmed to fit: {', '.join(trimmed) or 'nothing'}",
             f"- Rewrites: {', '.join(sorted((spec.get('rewrite') or {}).keys())) or 'none'}",
             f"- Result: {'FAIL' if fails else 'PASS'}"]
    lines += [f"- FAIL {m}" for m in fails] + [f"- WARN {m}" for m in warns]
    write_block(folder.changes, lines)
    report = {"ok": not fails, "files": done, "pages": pages, "trimmed": trimmed, "fails": fails, "warns": warns}
    text_out = [f"{ctx.id}: {'PASS' if not fails else 'FAIL'}  files: {', '.join(done)}",
                f"pages: {', '.join(f'{k} {v}' for k, v in pages.items())}; trimmed: {', '.join(trimmed) or 'nothing'}"]
    text_out += [f"FAIL {m}" for m in fails] + [f"WARN {m}" for m in warns]
    emit(args, report, "\n".join(text_out))
    return EXIT_FAIL if fails else EXIT_OK


def run(args, ws) -> int:
    if args.base:
        return build_base(args, ws)
    if not args.id:
        print("give a job id, or --base")
        return EXIT_USAGE
    return build_job(args, ws)


def register(subparsers, common):
    parser = subparsers.add_parser("build", parents=[common], help="render documents for a job, or the base resume")
    parser.add_argument("id", nargs="?")
    parser.add_argument("--base", action="store_true", help="render the base resume for a track")
    parser.add_argument("--track")
    parser.add_argument("--out", help="folder for --base output (default workspace/reports/base_<track>)")
    parser.set_defaults(func=run)
