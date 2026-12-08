"""jk setup-questions / setup-answer / setup-check: the question bank behind /setup.

The bank lives in packs/setup/questions.yaml. Region packs (packs/regions/<cc>.yaml)
and field packs (packs/fields/<id>.yaml) add their own `setup_questions`; a
question's stage is the first part of its id ("eligibility.gb_dbs" -> eligibility).
Region questions apply only when that country is a target, field questions only
when that field is in targets.fields, and both also honour their own `ask_if`.

`ask_if` keys:
  <dotted.path> or config.<dotted.path>   a value in config.yaml (defaults filled in)
  answer:<question id>                    the --value recorded by setup-answer
  derived.target_countries                countries in targets.locations and remote.countries
  derived.sponsorship_countries           target countries where work_rights says sponsorship is needed
  derived.has_uploads                     workspace/uploads holds at least one file
  derived.non_citizen_countries           target countries whose work_rights status does not say "citizen"
Operators: equals, contains, truthy (true or false); or any: [...], all: [...].

`batch` groups questions asked together in one interaction. Legal declarations and
demographic questions may not carry a default, and a declaration question is recorded
as answered only once answers.yaml holds the user's answer to each item. A "none"
answer is an answer: `--skip none` is recorded as answered with the value "none".
"""

import datetime as _dt
import re
from pathlib import Path

from ..cli import emit
from ..config import Config, dump_yaml, load_yaml, prepare, validate
from ..errors import EXIT_FAIL, EXIT_OK, EXIT_USAGE, ConfigError
from ..locking import locked
from ..paths import PACKS
from ..salary import config_errors as salary_config_errors

BANK = PACKS / "setup" / "questions.yaml"
TYPES = ("text", "choice", "multi", "number", "bool", "files", "confirm")
SAVE_ROOTS = ("config", "facts", "resume", "stories", "answers", "rules", "secrets",
              "portals", "watchlist", "setup")
OPERATORS = ("equals", "contains", "truthy")
QUESTION_KEYS = ("id", "ask", "why", "save", "type", "options", "default", "required",
                 "ask_if", "follow_up", "propose", "batch")
# Answers only the user can give: a question saving to one of these never has a default.
NEVER_DEFAULT = re.compile(r"questions\.(relatives|non_compete|government|convictions|disciplinary|military|"
                           r"regulated|political\w*|self_id\w*)\b|forms\.demographic", re.I)
# Declarations: setup-answer refuses until answers.yaml holds an answer for each one saved.
DECLARATIONS = ("relatives", "non_compete", "government", "convictions", "disciplinary")
# A skip "reason" that is really an answer.
NONE_WORDS = {"none", "nothing", "no", "n/a", "na", "nil", "not applicable", "no one", "nobody", "none of these"}
STORIES_MIN = 3


# ---------------------------------------------------------------- loading

def load_bank(path: Path = BANK) -> list:
    data = load_yaml(path, default={}) or {}
    return data.get("stages") or []


def load_packs(kind: str) -> dict:
    """{pack id: data} for packs/regions or packs/fields."""
    out = {}
    folder = PACKS / kind
    for file in sorted(folder.glob("*.yaml")) if folder.is_dir() else []:
        data = load_yaml(file, default={}) or {}
        key = data.get("country") if kind == "regions" else data.get("field")
        if key is False:  # YAML reads a bare NO as false
            key = "NO"
        out[str(key or file.stem).upper() if kind == "regions" else str(key or file.stem)] = data
    return out


def all_questions(bank=None, regions=None, fields=None) -> list:
    """Every question with its stage and source, in interview order."""
    bank = load_bank() if bank is None else bank
    regions = load_packs("regions") if regions is None else regions
    fields = load_packs("fields") if fields is None else fields
    order = [s.get("id") for s in bank]
    found = {sid: [] for sid in order}
    for stage in bank:
        for q in stage.get("questions") or []:
            found[stage["id"]].append(dict(q, stage=stage["id"], source="bank"))
    for kind, packs in (("region", regions), ("field", fields)):
        for pack_id, pack in packs.items():
            for q in pack.get("setup_questions") or []:
                stage = str(q.get("id", "")).split(".")[0]
                found.setdefault(stage, []).append(dict(q, stage=stage, source=f"{kind}:{pack_id}"))
    return [q for sid in found for q in found[sid]]


def stage_titles(bank=None) -> dict:
    return {s["id"]: s.get("title", s["id"]) for s in (load_bank() if bank is None else bank)}


# ---------------------------------------------------------------- validation

def _check_condition(cond, where: str, errors: list) -> None:
    if cond in (None, {}):
        return
    if not isinstance(cond, dict):
        errors.append(f"{where}: ask_if must be a mapping")
        return
    for group in ("any", "all"):
        if group in cond:
            if not isinstance(cond[group], list) or not cond[group]:
                errors.append(f"{where}: ask_if.{group} must be a non-empty list")
            else:
                for item in cond[group]:
                    _check_condition(item, where, errors)
    if "key" in cond:
        ops = [op for op in OPERATORS if op in cond]
        if not ops:
            errors.append(f"{where}: ask_if on '{cond['key']}' needs one of {', '.join(OPERATORS)}")
    unknown = set(cond) - {"key", "any", "all", *OPERATORS}
    if unknown:
        errors.append(f"{where}: unknown ask_if keys {sorted(unknown)}")
    if not ({"key", "any", "all"} & set(cond)):
        errors.append(f"{where}: ask_if needs key, any or all")


def validate_questions(questions: list, stage_ids, where: str = "bank") -> list:
    errors = []
    seen = set()
    for q in questions:
        qid = q.get("id")
        label = f"{where}: {qid or '<no id>'}"
        if not qid or not isinstance(qid, str):
            errors.append(f"{label}: missing id")
            continue
        if qid in seen:
            errors.append(f"{label}: duplicate id")
        seen.add(qid)
        if qid.split(".")[0] not in stage_ids:
            errors.append(f"{label}: id must start with a stage id ({', '.join(stage_ids)})")
        for key in ("ask", "why", "save", "type"):
            if not q.get(key):
                errors.append(f"{label}: missing {key}")
        if q.get("type") and q["type"] not in TYPES:
            errors.append(f"{label}: type must be one of {', '.join(TYPES)}")
        if q.get("type") in ("choice", "multi") and not q.get("options"):
            errors.append(f"{label}: {q['type']} needs options")
        save = str(q.get("save") or "")
        if save and save.split(":")[0] not in SAVE_ROOTS:
            errors.append(f"{label}: save must start with one of {', '.join(SAVE_ROOTS)}")
        if "required" in q and not isinstance(q["required"], bool):
            errors.append(f"{label}: required must be true or false")
        if "batch" in q and (not isinstance(q["batch"], str) or not q["batch"]):
            errors.append(f"{label}: batch must be a non-empty name")
        if "default" in q and NEVER_DEFAULT.search(save):
            errors.append(f"{label}: legal declaration and demographic questions may not have a default")
        unknown = set(q) - set(QUESTION_KEYS) - {"stage", "source"}
        if unknown:
            errors.append(f"{label}: unknown keys {sorted(unknown)}")
        _check_condition(q.get("ask_if"), label, errors)
    return errors


def validate_all(bank=None, regions=None, fields=None) -> list:
    bank = load_bank() if bank is None else bank
    stage_ids = [s.get("id") for s in bank]
    errors = []
    if len(stage_ids) != len(set(stage_ids)):
        errors.append("bank: duplicate stage ids")
    for stage in bank:
        if not stage.get("title"):
            errors.append(f"bank: stage {stage.get('id')} has no title")
    questions = all_questions(bank, regions, fields)
    by_source = {}
    for q in questions:
        by_source.setdefault(q["source"], []).append(q)
    for source, qs in by_source.items():
        errors += validate_questions(qs, stage_ids, source)
    ids = [q["id"] for q in questions]
    dupes = sorted({i for i in ids if ids.count(i) > 1})
    if dupes:
        errors.append(f"question ids used twice across bank and packs: {', '.join(dupes)}")
    return errors


# ---------------------------------------------------------------- state and context

def today() -> str:
    return _dt.date.today().isoformat()


def load_state(ws) -> dict:
    state = load_yaml(ws.setup_state, default={}) or {}
    for key in ("answered", "skipped", "values"):
        state[key] = state.get(key) or {}
    state["stages_done"] = state.get("stages_done") or []
    state.setdefault("completed_at", None)
    return state


def save_state(ws, state: dict) -> None:
    dump_yaml(ws.setup_state, state)


def load_raw_config(ws) -> dict:
    if not ws.config.exists():
        raise ConfigError(f"{ws.config} not found. Run ./jk init first")
    return prepare(load_yaml(ws.config, default={}))


class Context:
    def __init__(self, ws, config: dict | None = None, state: dict | None = None):
        self.ws = ws
        self.config = Config(load_raw_config(ws) if config is None else config)
        self.state = load_state(ws) if state is None else state

    def target_countries(self) -> list:
        out = []
        for loc in self.config.get("targets.locations") or []:
            if isinstance(loc, dict) and loc.get("country"):
                out.append(str(loc["country"]).upper())
        for code in self.config.get("targets.remote.countries") or []:
            out.append(str(code).upper())
        return list(dict.fromkeys(out))

    def sponsorship_countries(self) -> list:
        rights = self.config.get("work_rights") or {}
        out = []
        for code in self.target_countries():
            entry = rights.get(code) or {}
            if entry.get("needs_sponsorship") or entry.get("authorised") is False:
                out.append(code)
        return out

    def non_citizen_countries(self) -> list:
        """Target countries where work_rights does not record citizenship (unknown counts as not)."""
        rights = self.config.get("work_rights") or {}
        return [code for code in self.target_countries()
                if "citizen" not in str((rights.get(code) or {}).get("status") or "").lower()]

    def has_uploads(self) -> bool:
        folder = self.ws.uploads
        return folder.is_dir() and any(p.is_file() and not p.name.startswith(".") for p in folder.iterdir())

    def resolve(self, key: str):
        if key.startswith("answer:"):
            qid = key[len("answer:"):]
            if qid in self.state["values"]:
                return self.state["values"][qid]
            return qid in self.state["answered"]
        if key.startswith("derived."):
            name = key[len("derived."):]
            return {"target_countries": self.target_countries,
                    "sponsorship_countries": self.sponsorship_countries,
                    "non_citizen_countries": self.non_citizen_countries,
                    "has_uploads": self.has_uploads}.get(name, lambda: None)()
        if key.startswith("config."):
            key = key[len("config."):]
        return self.config.get(key)


def _same(a, b) -> bool:
    if isinstance(a, str) and isinstance(b, str):
        return a.strip().lower() == b.strip().lower()
    return a == b


def evaluate(cond, ctx: Context) -> bool:
    """True when the question should be asked."""
    if not cond:
        return True
    if "any" in cond and not any(evaluate(c, ctx) for c in cond["any"]):
        return False
    if "all" in cond and not all(evaluate(c, ctx) for c in cond["all"]):
        return False
    if "key" not in cond:
        return True
    value = ctx.resolve(cond["key"])
    if "equals" in cond and not _same(value, cond["equals"]):
        return False
    if "contains" in cond:
        target = cond["contains"]
        if isinstance(value, dict):
            hit = any(_same(str(k), str(target)) for k in value)
        elif isinstance(value, (list, tuple, set)):
            hit = any(_same(item, target) for item in value)
        elif isinstance(value, str):
            hit = str(target).lower() in value.lower()
        else:
            hit = False
        if not hit:
            return False
    if "truthy" in cond and bool(value) != bool(cond["truthy"]):
        return False
    return True


def applies(q: dict, ctx: Context) -> bool:
    source = q.get("source", "bank")
    if source.startswith("region:"):
        if source.split(":", 1)[1].upper() not in ctx.target_countries():
            return False
    elif source.startswith("field:"):
        if not any(_same(f, source.split(":", 1)[1]) for f in ctx.config.get("targets.fields") or []):
            return False
    return evaluate(q.get("ask_if"), ctx)


def status_of(qid: str, state: dict) -> str:
    if qid in state["answered"]:
        return "answered"
    if qid in state["skipped"]:
        return "skipped"
    return "open"


def current_questions(ctx: Context, stage: str | None = None, questions=None) -> list:
    out = []
    for q in all_questions() if questions is None else questions:
        if stage and q["stage"] != stage:
            continue
        if applies(q, ctx):
            out.append(dict(q, status=status_of(q["id"], ctx.state)))
    return out


def stage_complete(ctx: Context, stage: str, questions=None) -> bool:
    return all(q["status"] != "open" for q in current_questions(ctx, stage, questions)
               if q.get("required", False))


# ---------------------------------------------------------------- file checks

def _facts_lines(path: Path) -> int:
    if not path.exists():
        return 0
    count, section = 0, ""
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.startswith("## "):
            section = line[3:].strip().lower()
        elif line.lstrip().startswith("- ") and section != "never claim":
            count += 1
    return count


def _story_count(path: Path) -> int:
    if not path.exists():
        return 0
    text = re.sub(r"<!--.*?-->", "", path.read_text(encoding="utf-8"), flags=re.S)
    return sum(1 for line in text.splitlines() if line.startswith("## "))


def _own_docx_problems(ws, cfg) -> list:
    from .. import docx_pdf, own_docx
    path = cfg.get("documents.own_docx")
    if not path or not (ws.path / str(path)).is_file():
        return ["documents.own_docx does not point to a .docx in the workspace"]
    out = [] if docx_pdf.find() else [docx_pdf.NO_CONVERTER]
    problem = own_docx.approval_problem(ws, cfg)
    return out + ([f"own template: {problem}"] if problem else [])


def _resume_problems(path: Path) -> list:
    if not path.exists():
        return ["resume.yaml is missing (documents stage)"]
    try:
        data = load_yaml(path, default={}) or {}
    except ConfigError as exc:
        return [str(exc)]
    sections = data.get("sections") or []
    if not sections:
        return ["resume.yaml has no sections"]
    problems, ids = [], []
    for sec in sections:
        ids.append(sec.get("id"))
        if sec.get("type") not in ("entries", "list", "skills", "text"):
            problems.append(f"resume.yaml section {sec.get('id')}: type must be entries, list, skills or text")
        for entry in sec.get("entries") or []:
            ids.append(entry.get("id"))
            ids += [b.get("id") for b in entry.get("bullets") or []]
        ids += [i.get("id") for i in sec.get("items") or []]
    if any(not i for i in ids):
        problems.append("resume.yaml: every section, entry, bullet and item needs an id")
    dupes = sorted({str(i) for i in ids if i and ids.count(i) > 1})
    if dupes:
        problems.append(f"resume.yaml: ids used twice: {', '.join(dupes)}")
    return problems


def file_problems(ctx: Context, stage: str | None = None) -> list:
    """Missing or incomplete workspace files, by the stage that produces them."""
    ws, cfg = ctx.ws, ctx.config
    checks = []

    def want(*stages):
        return stage is None or stage in stages

    if want("start", "run"):
        checks += [f"config.yaml: {e}" for e in validate(cfg.data)]
    if want("documents"):
        if not ctx.has_uploads():
            checks.append("workspace/uploads is empty: add your CV or resume")
        if _facts_lines(ws.facts) < 3:
            checks.append("facts.md has fewer than 3 facts")
        checks += _resume_problems(ws.resume)
        for key in ("person.first_name", "person.last_name", "person.email"):
            if not cfg.get(key):
                checks.append(f"config.yaml: {key} is empty")
    if want("tracks"):
        tracks = cfg.get("tracks") or []
        if not tracks:
            checks.append("config.yaml: no resume tracks")
        for track in tracks:
            if not track.get("titles"):
                checks.append(f"config.yaml: track {track.get('id')} has no titles")
        if cfg.get("documents.resume") == "fixed":
            fixed = cfg.get("documents.fixed_resume")
            if not fixed or not (ws.path / fixed).is_file():
                checks.append("documents.fixed_resume does not point to a file in the workspace")
        if cfg.get("documents.resume") == "own_docx":
            checks += _own_docx_problems(ws, cfg)
        if cfg.get("documents.resume") != "fixed" and ws.resume.exists():
            data = load_yaml(ws.resume, default={}) or {}
            for track in tracks:
                if track.get("id") not in (data.get("tracks") or {}):
                    checks.append(f"resume.yaml: no headline or order for track {track.get('id')}")
    if want("stories") and _story_count(ws.stories) < STORIES_MIN:
        checks.append(f"stories.md has fewer than {STORIES_MIN} stories")
    if want("targets") and not cfg.get("targets.locations") and not cfg.get("targets.remote.countries"):
        checks.append("config.yaml: no target locations")
    if want("eligibility"):
        rights = cfg.get("work_rights") or {}
        for code in ctx.target_countries():
            if code not in rights:
                checks.append(f"config.yaml: work_rights has no entry for {code}")
    if want("salary"):
        markets = cfg.get("salary.markets") or {}
        for code in ctx.target_countries():
            market = markets.get(code)
            if not market or not market.get("currency") or not market.get("period"):
                checks.append(f"config.yaml: salary.markets.{code} needs currency and period")
        if stage == "salary":   # a full check already ran validate()
            checks += [f"config.yaml: {e}" for e in salary_config_errors(cfg.data)]
    if want("essays") and ws.answers.exists():
        try:
            load_yaml(ws.answers, default={})
        except ConfigError as exc:
            checks.append(str(exc))
    if want("sources"):
        src = cfg.get("sources") or {}
        enabled = (src.get("industries") or src.get("boards") or src.get("workday") or src.get("rss")
                   or any((src.get("apis") or {}).values()) or src.get("manual")
                   or (src.get("linkedin") or {}).get("mode") not in (None, "off"))
        if not enabled:
            checks.append("config.yaml: no job sources configured")
    return checks


# ---------------------------------------------------------------- save-target checks

def _path_values(data, path: str):
    """Values at a dotted path; `name[]` walks every item of a list."""
    nodes = [data]
    for part in path.split("."):
        nxt = []
        for node in nodes:
            if part.endswith("[]"):
                items = node.get(part[:-2]) if isinstance(node, dict) else None
                nxt += list(items or [])
            elif isinstance(node, dict) and part in node:
                nxt.append(node[part])
        nodes = nxt
    return nodes


def _empty(value) -> bool:
    return value is None or value == "" or value == [] or value == {}


def save_report(ctx: Context, q: dict) -> tuple:
    """(errors, notes) about where this question's answer should now be."""
    save = str(q.get("save") or "")
    root, _, rest = save.partition(":")
    errors, notes = [], []
    if root == "config":
        errors = validate(ctx.config.data)
        for path in [p.strip() for p in rest.split(",") if p.strip()]:
            values = _path_values(ctx.config.data, path)
            shown = values[0] if len(values) == 1 else values
            notes.append(f"{path} = {shown!r}")
            if not values or all(_empty(v) for v in values):
                notes.append(f"warning: {path} is empty; fine only if that is the user's answer")
    elif root == "facts" and _facts_lines(ctx.ws.facts) == 0:
        notes.append("warning: facts.md has no facts yet")
    elif root == "stories" and _story_count(ctx.ws.stories) == 0:
        notes.append("warning: stories.md has no stories yet")
    elif root == "resume":
        notes += [f"warning: {p}" for p in _resume_problems(ctx.ws.resume)]
    elif root == "answers" and rest:
        data = load_yaml(ctx.ws.answers, default={}) if ctx.ws.answers.exists() else {}
        for target in [t.strip() for t in rest.split(",") if t.strip()]:
            kind, _, ident = target.partition(".")
            items = (data or {}).get(kind) or []
            field = "type" if kind == "essays" else "id"
            entry = next((i for i in items if isinstance(i, dict) and str(i.get(field)) == ident), None)
            answered = entry is not None and not _empty(entry.get("answer"))
            if kind == "questions" and ident in DECLARATIONS and not answered:
                errors.append(f"answers.yaml has no answer for the declaration '{ident}'. Record the "
                              "user's own answer first; declarations are never assumed")
            elif entry is None:
                notes.append(f"warning: answers.yaml has no {kind} entry with {field} '{ident}'")
    return errors, notes


# ---------------------------------------------------------------- commands

def _find(qid: str, questions: list):
    return next((q for q in questions if q["id"] == qid), None)


def _parse_value(text):
    if text is None:
        return None
    try:
        import yaml
        return yaml.safe_load(text)
    except Exception:
        return text


def batches(questions: list) -> list:
    """Interactions, in order: questions sharing a batch are one; any other question is one."""
    out = []
    for q in questions:
        key = q.get("batch") or q["id"]
        if key not in out:
            out.append(key)
    return out


def _mark(q: dict) -> str:
    return {"answered": "[x]", "skipped": "[-]", "open": "[ ]"}[q["status"]]


def run_questions(args, ws) -> int:
    ctx = Context(ws)
    questions = all_questions()
    stages = stage_titles()
    if args.stage and args.stage not in {q["stage"] for q in questions} | set(stages):
        print(f"unknown stage '{args.stage}'. Stages: {', '.join(stages)}")
        return EXIT_USAGE
    current = current_questions(ctx, args.stage, questions)
    if args.pending:
        current = [q for q in current if q["status"] == "open"]
    lines, last = [], None
    everything = current_questions(ctx, None, questions)
    required = [q for q in everything if q.get("required")]
    done = sum(1 for q in required if q["status"] != "open")
    open_batches = batches([q for q in required if q["status"] == "open"])
    extras = sum(1 for q in everything if not q.get("required") and q["status"] == "open")
    lines.append(f"setup progress: {done} of {len(required)} required questions handled; "
                 f"{len(open_batches)} interaction(s) left; {extras} optional extra(s) for later")
    for q in current:
        if q["stage"] != last:
            last = q["stage"]
            flag = " (done)" if last in ctx.state["stages_done"] else ""
            lines.append(f"\n## {last}: {stages.get(last, last)}{flag}")
        extra = "" if q["source"] == "bank" else f"  [{q['source']}]"
        req = "" if q.get("required") else " (optional)"
        group = f" {{{q['batch']}}}" if q.get("batch") else ""
        lines.append(f"{_mark(q)} {q['id']}{req}{group}{extra}: {str(q.get('ask', '')).strip()}")
    emit(args, {"progress": {"handled": done, "total": len(required), "interactions_left": len(open_batches),
                             "optional_open": extras}, "stages": list(stages),
                "stages_done": ctx.state["stages_done"], "questions": current}, "\n".join(lines))
    return EXIT_OK


def run_answer(args, ws) -> int:
    questions = all_questions()
    q = _find(args.qid, questions)
    if not q:
        print(f"unknown question '{args.qid}'. See ./jk setup-questions")
        return EXIT_USAGE
    with locked(ws.setup_state):
        ctx = Context(ws)
        notes = []
        if not applies(q, ctx):
            notes.append("note: this question does not apply to your current answers; recorded anyway")
        skip, value = args.skip, args.value
        if skip is not None and skip.strip().lower().rstrip(".") in NONE_WORDS:
            notes.append(f"note: '{skip}' is an answer, not a skip; recorded as answered with the value none")
            skip, value = None, "none" if value is None else value
        if skip:
            ctx.state["skipped"][q["id"]] = {"reason": skip, "at": today()}
            ctx.state["answered"].pop(q["id"], None)
        else:
            errors, more = save_report(ctx, q)
            notes += more
            if errors:
                where = "answers.yaml" if str(q.get("save", "")).startswith("answers") else "config.yaml"
                print(f"{where} is not ready; fix this before recording the answer:")
                print("\n".join(f"  {e}" for e in errors))
                return EXIT_USAGE
            ctx.state["answered"][q["id"]] = today()
            ctx.state["skipped"].pop(q["id"], None)
            if value is not None:
                ctx.state["values"][q["id"]] = _parse_value(value)
        stage = q["stage"]
        done = stage_complete(ctx, stage, questions)
        if done and stage not in ctx.state["stages_done"]:
            ctx.state["stages_done"].append(stage)
        elif not done and stage in ctx.state["stages_done"]:
            ctx.state["stages_done"].remove(stage)
        ctx.state["completed_at"] = None if not done else ctx.state["completed_at"]
        save_state(ws, ctx.state)
    verb = "skipped" if skip else "answered"
    text = "\n".join([f"{q['id']}: {verb}"] + notes + ([f"stage {stage} complete"] if done else []))
    emit(args, {"id": q["id"], "status": verb, "notes": notes, "stage_complete": done}, text)
    return EXIT_OK


def run_check(args, ws) -> int:
    ctx = Context(ws)
    questions = all_questions()
    if args.stage and args.stage not in stage_titles():
        print(f"unknown stage '{args.stage}'")
        return EXIT_USAGE
    current = current_questions(ctx, args.stage, questions)
    missing = [q for q in current if q.get("required") and q["status"] == "open"]
    skipped = [q for q in current if q.get("required") and q["status"] == "skipped"]
    problems = file_problems(ctx, args.stage)
    ok = not missing and not problems
    if ok and not args.stage:
        with locked(ws.setup_state):
            state = load_state(ws)
            state["completed_at"] = state.get("completed_at") or today()
            save_state(ws, state)
    lines = []
    if missing:
        lines.append("unanswered required questions:")
        lines += [f"  {q['id']} ({q['stage']}): {str(q.get('ask', '')).strip()}" for q in missing]
    if problems:
        lines.append("missing or incomplete:")
        lines += [f"  {p}" for p in problems]
    if skipped:
        lines.append("required questions you chose to skip:")
        lines += [f"  {q['id']}: {ctx.state['skipped'][q['id']].get('reason', '')}" for q in skipped]
    lines.append("setup check: " + ("ready" if ok else "not ready"))
    emit(args, {"ready": ok, "missing": [q["id"] for q in missing], "problems": problems,
                "skipped_required": [q["id"] for q in skipped]}, "\n".join(lines))
    return EXIT_OK if ok else EXIT_FAIL


def register(subparsers, common):
    p = subparsers.add_parser("setup-questions", parents=[common],
                              help="print the setup questions that apply now")
    p.add_argument("--stage", help="only this stage")
    p.add_argument("--pending", action="store_true", help="only questions not yet handled")
    p.set_defaults(func=run_questions)

    p = subparsers.add_parser("setup-answer", parents=[common],
                              help="record a setup question as answered or skipped")
    p.add_argument("qid", help="question id, e.g. targets.locations")
    p.add_argument("--skip", metavar="REASON", help="record as skipped, with the user's reason")
    p.add_argument("--value", help="store a short answer in setup.yaml for later ask_if checks")
    p.set_defaults(func=run_answer)

    p = subparsers.add_parser("setup-check", parents=[common],
                              help="list unanswered required questions and missing files")
    p.add_argument("--stage", help="only this stage")
    p.set_defaults(func=run_check)
