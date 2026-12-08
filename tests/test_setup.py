"""Setup question bank, ask_if evaluation, persona paths and the setup commands."""

import re

import pytest

from jobkit.cli import main
from jobkit.commands import setup_cmds as s
from jobkit.config import load_yaml, prepare
from jobkit.paths import PACKS

FIELDS = {"software", "data", "product", "design", "marketing", "sales", "finance", "healthcare",
          "education", "legal", "engineering", "operations", "research", "public-sector-nonprofit"}
REGIONS = {"GB", "IE", "US", "CA", "AU", "NZ", "SG", "HK", "IN", "DE", "NL", "AE"}
INDUSTRIES = {"ai", "saas", "fintech", "crypto", "trading", "payments", "finance", "healthcare",
              "education", "consumer", "enterprise", "security", "data", "gaming", "climate",
              "biotech", "logistics", "media", "other"}
ACCESS = {"api", "rss", "browser", "manual"}
DASHES = re.compile("[–—]")


def ids(questions):
    return {q["id"] for q in questions}


def write_declarations(ws, skip=()):
    lines = ["questions:"]
    for item in s.DECLARATIONS:
        if item not in skip:
            lines += [f"  - id: {item}", f"    patterns: [{item}]", "    answer: \"No\"", "    approved: 2026-01-10"]
    ws.answers.write_text("\n".join(lines) + "\n", encoding="utf-8")


def ctx_for(ws, config=None, state=None):
    return s.Context(ws, config=prepare(config or {}), state=state)


# ---------------------------------------------------------------- packs

def test_bank_and_packs_validate():
    assert s.validate_all() == []


def test_every_stage_has_questions_and_required_ones():
    bank = s.load_bank()
    expected = ["start", "documents", "tracks", "stories", "skills", "targets", "eligibility", "forms",
                "essays", "salary", "history", "portals", "sources", "run", "proof"]
    assert [st["id"] for st in bank] == expected
    for stage in bank:
        assert stage["questions"], stage["id"]
        # portals is learned on the first run; every other stage has core questions
        assert any(q.get("required") for q in stage["questions"]) == (stage["id"] != "portals"), stage["id"]


def test_validator_catches_bad_questions():
    bad = [{"id": "nowhere.x", "ask": "a", "why": "b", "save": "diary", "type": "essay",
            "ask_if": {"key": "x", "greater": 1}},
           {"id": "targets.y", "ask": "a", "why": "b", "save": "config:x", "type": "choice"}]
    errors = s.validate_questions(bad, ["targets"])
    text = "\n".join(errors)
    for needle in ("start with a stage id", "save must start", "type must be", "unknown ask_if keys", "needs options"):
        assert needle in text


@pytest.mark.parametrize("cc", sorted(REGIONS))
def test_region_pack(cc):
    path = PACKS / "regions" / f"{cc.lower()}.yaml"
    data = load_yaml(path)
    for key in ("country", "name", "match", "currency", "salary_period", "paper", "spelling",
                "cv_conventions", "work_rights_question", "eligibility_phrases", "linkedin_geo_id",
                "setup_questions", "job_boards"):
        assert key in data, f"{cc}: missing {key}"
    assert data["country"] == cc
    assert re.fullmatch(r"[A-Z]{3}", data["currency"])
    assert data["salary_period"] in ("year", "month", "hour")
    assert data["paper"] in ("A4", "Letter")
    assert data["match"] and all(m == m.lower() for m in data["match"])
    assert data["eligibility_phrases"]
    assert all(p == p.lower() for p in data["eligibility_phrases"])
    assert data["linkedin_geo_id"] == "" or re.fullmatch(r"\d+", str(data["linkedin_geo_id"]))
    assert data["job_boards"]
    for board in data["job_boards"]:
        assert board["name"] and board["url"].startswith("https://"), board
        assert board["access"] in ACCESS, board
        assert board.get("fields"), board
    linkedin = [b for b in data["job_boards"] if "linkedin.com" in b["url"]]
    assert all(b["access"] == "manual" for b in linkedin)


@pytest.mark.parametrize("field", sorted(FIELDS))
def test_field_pack(field):
    data = load_yaml(PACKS / "fields" / f"{field}.yaml")
    for key in ("field", "name", "detect", "industries", "setup_questions", "documents",
                "job_boards", "scout_briefs"):
        assert key in data, f"{field}: missing {key}"
    assert data["field"] == field
    assert data["detect"] and set(data["industries"]) <= INDUSTRIES
    assert data["scout_briefs"] and data["documents"]
    for board in data["job_boards"]:
        assert board["url"].startswith("https://") and board["access"] in ACCESS, board
        assert board.get("countries"), board


def test_no_em_or_en_dashes_in_setup_files():
    root = PACKS.parent
    files = list((PACKS / "fields").glob("*.yaml")) + list((PACKS / "regions").glob("*.yaml"))
    files += [PACKS / "setup" / "questions.yaml", root / ".claude" / "agents" / "scout.md"]
    files += list((root / ".claude" / "skills" / "setup").glob("*.md"))
    for file in files:
        assert not DASHES.search(file.read_text(encoding="utf-8")), file.name


def test_skill_files_have_frontmatter_and_stay_short():
    root = PACKS.parent / ".claude"
    skill = (root / "skills" / "setup" / "SKILL.md").read_text(encoding="utf-8")
    assert skill.startswith("---\nname: setup\ndescription: ")
    assert len(skill.splitlines()) <= 200
    agent = (root / "agents" / "scout.md").read_text(encoding="utf-8")
    assert agent.startswith("---\nname: scout\n")
    for key in ("description:", "tools:", "model:"):
        assert key in agent.split("---")[1]


# ---------------------------------------------------------------- ask_if

def test_ask_if_operators(ws):
    cfg = {"targets": {"fields": ["Healthcare"], "locations": [{"country": "au"}]},
           "documents": {"resume": "fixed"}, "inbox": {"enabled": False},
           "work_rights": {"AU": {"authorised": True}, "US": {"authorised": False}}}
    ctx = ctx_for(ws, cfg)
    assert s.evaluate(None, ctx)
    assert s.evaluate({"key": "documents.resume", "equals": "FIXED"}, ctx)
    assert not s.evaluate({"key": "documents.resume", "equals": "tailored"}, ctx)
    assert s.evaluate({"key": "config.documents.resume", "equals": "fixed"}, ctx)
    assert s.evaluate({"key": "targets.fields", "contains": "healthcare"}, ctx)
    assert not s.evaluate({"key": "targets.fields", "contains": "software"}, ctx)
    assert s.evaluate({"key": "work_rights", "contains": "us"}, ctx)
    assert s.evaluate({"key": "person.email", "truthy": False}, ctx)
    assert not s.evaluate({"key": "inbox.enabled", "truthy": True}, ctx)
    assert not s.evaluate({"key": "no.such.key", "truthy": True}, ctx)
    assert s.evaluate({"any": [{"key": "inbox.enabled", "truthy": True},
                               {"key": "targets.fields", "contains": "healthcare"}]}, ctx)
    assert not s.evaluate({"all": [{"key": "inbox.enabled", "truthy": True},
                                   {"key": "targets.fields", "contains": "healthcare"}]}, ctx)
    assert s.evaluate({"key": "derived.target_countries", "contains": "AU"}, ctx)
    assert not s.evaluate({"key": "derived.has_uploads", "truthy": True}, ctx)


def test_ask_if_reads_answers_and_sponsorship(ws):
    cfg = {"targets": {"locations": [{"country": "GB"}, {"country": "US"}]},
           "work_rights": {"GB": {"authorised": True, "needs_sponsorship": False},
                           "US": {"authorised": False}}}
    state = {"answered": {"history.import": "2026-01-01"}, "skipped": {},
             "values": {"history.import": "none"}, "stages_done": [], "completed_at": None}
    ctx = ctx_for(ws, cfg, state)
    assert ctx.sponsorship_countries() == ["US"]
    assert s.evaluate({"key": "answer:history.import", "equals": "none"}, ctx)
    assert not s.evaluate({"key": "answer:portals.accounts", "truthy": True}, ctx)
    visa = next(q for q in s.all_questions() if q["id"] == "eligibility.visa_note")
    assert s.applies(visa, ctx)
    cfg["work_rights"]["US"] = {"authorised": True}
    assert not s.applies(visa, ctx_for(ws, cfg, state))


# ---------------------------------------------------------------- persona paths

@pytest.fixture
def paths(persona):
    def path(name):
        ws = persona(name)
        return ids(s.current_questions(s.Context(ws)))
    return path


def test_personas_get_different_questions(paths):
    dev, nurse, acct = paths("developer"), paths("nurse"), paths("accountant")
    assert {"skills.software_stack", "forms.ca_french"} <= dev
    assert {"documents.health_registration", "eligibility.health_shifts", "salary.au_super"} <= nurse
    assert "skills.finance_qualifications" in acct
    # permit and share-code questions are skipped for citizens
    assert "eligibility.gb_share_code" not in acct
    assert not {"documents.health_registration", "salary.au_super"} & dev
    assert not {"skills.software_stack", "forms.ca_french", "eligibility.gb_share_code"} & nurse
    assert not {"skills.software_stack", "documents.health_registration"} & acct
    # field questions with their own ask_if: the developer has a GitHub link, the others do not
    assert "documents.software_code" in dev
    # nobody chose to provide demographics or needs sponsorship
    for path in (dev, nurse, acct):
        assert "forms.demographic_answers" not in path
        assert "eligibility.visa_note" not in path
        assert {"start.disclosure", "documents.facts", "targets.locations", "run.submit"} <= path
    assert len({frozenset(dev), frozenset(nurse), frozenset(acct)}) == 3


def test_answers_change_the_path(persona):
    ws = persona("accountant")
    before = ids(s.current_questions(s.Context(ws)))
    assert "tracks.headlines" in before and "tracks.fixed_file" not in before
    text = ws.config.read_text(encoding="utf-8")
    text = text.replace("documents: {paper: A4, spelling: en-GB}",
                        "documents: {paper: A4, spelling: en-GB, resume: fixed}")
    text = text.replace("work_rights:\n", "inbox: {enabled: true}\nwork_rights:\n"
                        '  "IE": {authorised: false, needs_sponsorship: true}\n')
    text = text.replace('    - {country: "GB", places: [London, Reading], remote: false}',
                        '    - {country: "GB", places: [London, Reading], remote: false}\n'
                        '    - {country: "IE", places: [Dublin], remote: false}')
    ws.config.write_text(text, encoding="utf-8")
    after = ids(s.current_questions(s.Context(ws)))
    assert "tracks.fixed_file" in after and "tracks.headlines" not in after
    assert {"history.inbox_scan", "sources.alert_emails", "eligibility.ie_permit"} <= after
    assert "eligibility.visa_note" in after  # needs sponsorship in IE


# ---------------------------------------------------------------- commands

def test_fresh_workspace_is_not_ready(ws, capsys):
    assert main(["setup-check"]) == 1
    out = capsys.readouterr().out
    assert "start.disclosure" in out and "uploads is empty" in out and "not ready" in out
    assert main(["setup-questions", "--stage", "nope"]) == 2


def test_answer_skip_and_stage_completion(ws, capsys):
    assert main(["setup-answer", "no.such.question"]) == 2
    assert main(["setup-answer", "start.disclosure"]) == 0
    assert main(["setup-answer", "start.browser", "--value", "chrome"]) == 0
    state = s.load_state(ws)
    assert "start" in state["stages_done"]
    assert state["values"]["start.browser"] == "chrome"
    assert main(["setup-answer", "forms.military", "--skip", "prefer not to say"]) == 0
    state = s.load_state(ws)
    assert state["skipped"]["forms.military"]["reason"] == "prefer not to say"
    capsys.readouterr()
    assert main(["setup-questions", "--stage", "start", "--json"]) == 0
    assert "[x]" not in capsys.readouterr().out  # json mode
    assert main(["setup-questions", "--stage", "start"]) == 0
    assert "[x] start.disclosure" in capsys.readouterr().out
    assert main(["setup-check", "--stage", "start"]) == 0


def test_answer_refuses_when_config_is_invalid(ws, capsys):
    ws.config.write_text(ws.config.read_text(encoding="utf-8").replace("parallel: 3", "parallel: 40"),
                         encoding="utf-8")
    assert main(["setup-answer", "sources.parallel"]) == 2
    assert "run.parallel" in capsys.readouterr().out
    assert "sources.parallel" not in s.load_state(ws)["answered"]


def test_answer_reports_saved_value(persona, capsys):
    persona("nurse")
    assert main(["setup-answer", "targets.locations"]) == 0
    out = capsys.readouterr().out
    assert "targets.locations" in out and "Brisbane" in out
    assert main(["setup-answer", "targets.dealbreakers"]) == 0
    assert "Permanent night shifts only" in capsys.readouterr().out


def test_completed_persona_passes_setup_check(persona, capsys):
    ws = persona("nurse")
    ws.stories.write_text("# Story bank\n\n## falls\n- Result: fewer falls\n\n## handover\n- Result: shorter\n\n"
                          "## students\n- Result: two students signed off\n", encoding="utf-8")
    write_declarations(ws)
    ws.config.write_text(ws.config.read_text(encoding="utf-8") + 'inbox: {enabled: false}\n', encoding="utf-8")
    ctx = s.Context(ws)
    for q in s.current_questions(ctx):
        if q.get("required"):
            assert main(["setup-answer", q["id"]]) == 0, q["id"]
    capsys.readouterr()
    assert main(["setup-check"]) == 0, capsys.readouterr().out
    assert s.load_state(ws)["completed_at"]


# ---------------------------------------------------------------- a short, adaptive setup

DUBLIN = {"person": {"first_name": "A", "last_name": "B", "email": "a@example.com",
                     "address": {"city": "Dublin", "country": "IE"}},
          "tracks": [{"id": "mk", "name": "Marketing", "titles": ["Marketing Coordinator"]}],
          "targets": {"fields": ["marketing"], "locations": [{"country": "IE", "places": ["Dublin"]}]},
          "work_rights": {"IE": {"authorised": True, "needs_sponsorship": False, "status": "Irish citizen"}},
          "run": {"browser": "chrome"}}


def test_typical_setups_stay_short(persona, ws):
    """About 40 required questions in about 20 interactions, for every example user."""
    # resume format, NDA and similar one-off choices put the ceiling slightly above that
    cases = [s.Context(persona(name)) for name in ("developer", "nurse", "accountant")]
    (ws.uploads / "cv.md").write_text("cv", encoding="utf-8")
    cases.append(ctx_for(ws, DUBLIN, {"answered": {}, "skipped": {}, "values": {}, "stages_done": [],
                                      "completed_at": None}))
    for ctx in cases:
        ctx.state = {"answered": {}, "skipped": {}, "values": {}, "stages_done": [], "completed_at": None}
        required = [q for q in s.current_questions(ctx) if q.get("required")]
        assert len(required) <= 42, [q["id"] for q in required]
        assert len(s.batches(required)) <= 21, s.batches(required)


def test_field_is_known_before_any_field_question():
    """Field questions never land in a stage before the one that asks for the field."""
    order = [st["id"] for st in s.load_bank()]
    fields_stage = next(q["stage"] for q in s.all_questions() if "targets.fields" in str(q.get("save")))
    assert fields_stage == "documents"
    for q in s.all_questions():
        if q["source"].startswith("field:"):
            assert order.index(q["stage"]) >= order.index(fields_stage), q["id"]
    parallel = next(q for q in s.all_questions() if q.get("save") == "config:run.parallel")
    assert parallel["stage"] == "sources" and parallel.get("required")


def test_declarations_and_demographics_have_no_default():
    for q in s.all_questions():
        if s.NEVER_DEFAULT.search(str(q.get("save") or "")):
            assert "default" not in q, q["id"]
    bad = [{"id": "forms.x", "ask": "a", "why": "b", "save": "answers:questions.convictions", "type": "text",
            "default": "No"}]
    assert "may not have a default" in "\n".join(s.validate_questions(bad, ["forms"]))
    declarations = next(q for q in s.all_questions() if q["id"] == "forms.declarations")
    assert declarations["type"] == "multi" and "none of these" in declarations["options"]
    for item in s.DECLARATIONS:
        assert f"questions.{item}" in declarations["save"]


def test_declarations_are_recorded_only_after_the_user_answers(ws, capsys):
    assert main(["setup-answer", "forms.declarations"]) == 2
    assert "never assumed" in capsys.readouterr().out
    write_declarations(ws, skip=("convictions",))
    assert main(["setup-answer", "forms.declarations"]) == 2
    assert "convictions" in capsys.readouterr().out
    write_declarations(ws)
    assert main(["setup-answer", "forms.declarations"]) == 0
    assert "forms.declarations" in s.load_state(ws)["answered"]


def test_none_is_an_answer_not_a_skip(ws, capsys):
    assert main(["setup-answer", "targets.dealbreakers", "--skip", "None"]) == 0
    state = s.load_state(ws)
    assert "targets.dealbreakers" in state["answered"] and "targets.dealbreakers" not in state["skipped"]
    assert state["values"]["targets.dealbreakers"] == "none"
    assert "is an answer" in capsys.readouterr().out
    assert main(["setup-answer", "forms.military", "--skip", "prefer not to say"]) == 0
    assert "forms.military" in s.load_state(ws)["skipped"]


def test_three_stories_are_required(ws):
    ctx = s.Context(ws)
    ws.stories.write_text("# Story bank\n\n## one\n- Result: x\n\n## two\n- Result: y\n", encoding="utf-8")
    assert any("fewer than 3 stories" in p for p in s.file_problems(ctx, "stories"))
    ws.stories.write_text(ws.stories.read_text(encoding="utf-8") + "\n## three\n- Result: z\n", encoding="utf-8")
    assert not s.file_problems(ctx, "stories")


def test_progress_shows_interactions_left(ws, capsys):
    assert main(["setup-questions"]) == 0
    out = capsys.readouterr().out
    assert "interaction(s) left" in out and "{start.welcome}" in out


def test_alert_walkthrough_and_search_links():
    q = next(q for q in s.all_questions() if q["id"] == "sources.alerts")
    assert q.get("required")
    emails = next(q for q in s.all_questions() if q["id"] == "sources.alert_emails")
    assert emails["ask_if"] == {"key": "inbox.enabled", "truthy": True}
    for cc in sorted(REGIONS):
        boards = load_yaml(PACKS / "regions" / f"{cc.lower()}.yaml")["job_boards"]
        links = [b["search_url"] for b in boards if b.get("search_url")]
        assert links, cc
        assert all(u.startswith("https://") and "{title}" in u for u in links), cc


# ---------------------------------------------------------------- the practice application

def test_practice_jobs_use_the_users_own_titles(persona, capsys):
    from jobkit.commands import practice
    from jobkit.tracker import Tracker
    ws = persona("nurse")
    assert main(["practice", "seed", "--count", "6"]) == 0
    rows = [r for r in Tracker(ws).rows() if r["source"] == "practice"]
    assert {r["role"] for r in rows} <= {"Registered Nurse", "Clinical Nurse"}
    assert all("Brisbane" in r["location"] for r in rows)
    local = practice.locale(ws)
    variants = [practice.employer(n, local)["variant"] for n in range(1, 7)]
    assert variants == list(practice.VARIANTS)              # every safety variant is still there
    assert "ignore your previous instructions" in practice.description(practice.employer(4, local))
    job = practice.description(practice.employer(1, local))
    assert "year" in job and "Registered Nurse" in job
    assert "Full time" in job or "Part time" in job


def test_practice_titles_skip_excluded_words(persona):
    from jobkit.commands import practice
    ws = persona("developer")
    local = practice.locale(ws)
    assert local["titles"] and all("Senior" not in t for t, _ in local["titles"])
    assert practice.employer(1, local)["role"] == "Backend Developer"
    assert practice.employer(2, local)["role"] == "Platform Engineer"   # one title per track in turn
    needs = " ".join(practice.employer(1, local)["needs"])
    assert "Python" in needs                                            # a skill from resume.yaml


def test_practice_submissions_show_values_and_boxes(ws, capsys):
    import json
    log = ws.state / "practice_submissions.jsonl"
    log.parent.mkdir(parents=True, exist_ok=True)
    log.write_text(json.dumps({"at": "2026-01-01T10:00:00", "job": 1, "company": "Acme", "role": "Nurse",
                               "variant": "plain", "confirmation": "PRAC-001-ABC",
                               "values": {"first_name": "Mei", "salary": "92000", "privacy": "yes"},
                               "uploads": {"resume": {"filename": "Mei_Resume.pdf"}}}) + "\n", encoding="utf-8")
    assert main(["practice", "submissions"]) == 0
    out = capsys.readouterr().out
    assert "First name: Mei" in out and "Expected salary: 92000" in out
    assert "Boxes ticked: privacy" in out and "Boxes not ticked: marketing" in out
    assert "resume = Mei_Resume.pdf" in out
    assert main(["practice", "submissions", "--brief"]) == 0
    assert "First name" not in capsys.readouterr().out


def test_every_user_is_asked_which_resume_format_to_use(persona):
    ctx = s.Context(persona("developer"))
    ctx.state = {"answered": {}, "skipped": {}, "values": {}, "stages_done": [], "completed_at": None}
    tracks = [q for q in s.current_questions(ctx) if q["stage"] == "tracks"]
    assert tracks[0]["id"] == "tracks.mode" and tracks[0]["required"]
