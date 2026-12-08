"""Shape and behaviour checks for the knowledge packs and docs. No network."""
import csv
import re
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parent.parent
PACKS = ROOT / "packs"
DOCS = ROOT / "docs"

ATS_NAMES = ("greenhouse", "lever", "ashby", "smartrecruiters", "recruitee", "workable", "teamtailor", "workday",
             "pinpoint")
INDUSTRIES = set(
    "ai saas fintech crypto trading payments finance healthcare education consumer "
    "enterprise security data gaming climate biotech logistics media other".split()
)
PLAYBOOKS = {
    "greenhouse", "lever", "ashby", "workday", "smartrecruiters", "workable", "icims", "oracle",
    "successfactors", "ukg", "teamtailor", "recruitee", "linkedin-easy-apply", "mycareersfuture", "generic",
}
STANDARDS = {"resume.md", "cover-letter.md", "answers.md", "answer-vetting.md", "ai-writing-patterns.md"}
KINDS = {"letter", "answers", "resume"}
HIDDEN = re.compile("[​-‏⁠-⁤﻿­‪-‮⁦-⁩\U000E0000-\U000E007F]")


# ---------------------------------------------------------------- ats_boards.csv

def load_boards():
    with open(PACKS / "ats_boards.csv", encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


def test_boards_header_and_values():
    with open(PACKS / "ats_boards.csv", encoding="utf-8") as f:
        assert f.readline().strip() == "company,ats,slug,industries,countries"
    rows = load_boards()
    assert len(rows) > 500
    for r in rows:
        assert r["company"].strip() == r["company"] and r["company"], r
        assert r["ats"] in ATS_NAMES, r
        assert r["slug"] and " " not in r["slug"], r
        if r["ats"] in ("teamtailor", "workday"):
            assert r["slug"].startswith("https://"), r
        tags = r["industries"].split(";")
        assert tags and set(tags) <= INDUSTRIES, r
        assert len(tags) == len(set(tags)), r
        if r["countries"]:
            for cc in r["countries"].split(";"):
                assert re.fullmatch(r"[A-Z]{2}", cc), r


def test_boards_unique_and_sorted():
    rows = load_boards()
    keys = [(r["ats"], r["slug"].lower()) for r in rows]
    assert len(keys) == len(set(keys))
    names = [r["company"].lower() for r in rows]
    assert names == sorted(names)


# ---------------------------------------------------------------- portals.yaml

def test_portals_shape():
    data = yaml.safe_load((PACKS / "portals.yaml").read_text(encoding="utf-8"))
    portals = data["portals"]
    assert portals
    seen = set()
    for p in portals:
        assert {"match", "status", "lanes", "account", "playbook", "note"} <= set(p), p
        assert set(p) <= {"match", "status", "lanes", "account", "playbook", "note", "session_minutes"}, p
        if "session_minutes" in p:
            assert isinstance(p["session_minutes"], int) and 1 <= p["session_minutes"] <= 240, p
        assert p["match"] and p["match"] not in seen, p
        seen.add(p["match"])
        assert p["status"] in ("ok", "try", "desk", "never"), p
        assert p["lanes"] in ("parallel", "serial_by_host", "serial"), p
        assert p["account"] in ("none", "optional", "required"), p
        assert p["playbook"] in PLAYBOOKS, p
        assert isinstance(p["note"], str)
        if p["account"] == "required":
            assert p["lanes"] != "parallel", p


def test_portals_cover_every_playbook():
    data = yaml.safe_load((PACKS / "portals.yaml").read_text(encoding="utf-8"))
    used = {p["playbook"] for p in data["portals"]}
    assert used == PLAYBOOKS


# ---------------------------------------------------------------- docs

def test_playbooks_exist_with_sections():
    found = {p.stem for p in (DOCS / "playbooks").glob("*.md")}
    assert found == PLAYBOOKS
    for name in PLAYBOOKS:
        text = (DOCS / "playbooks" / f"{name}.md").read_text(encoding="utf-8")
        for heading in ("## Open the form", "## Fields", "## Uploads", "## Consent boxes", "## Success"):
            assert heading in text, (name, heading)


def test_standards_exist_and_are_short():
    found = {p.name for p in (DOCS / "standards").glob("*.md")}
    assert found == STANDARDS
    for name in STANDARDS:
        lines = (DOCS / "standards" / name).read_text(encoding="utf-8").splitlines()
        assert len(lines) <= 130, name


@pytest.mark.parametrize("path", [
    *(DOCS / "playbooks").glob("*.md"), *(DOCS / "standards").glob("*.md"),
    ROOT / "THIRD_PARTY_NOTICES.md", PACKS / "portals.yaml",
])
def test_docs_have_no_em_dashes_or_contact_details(path):
    text = path.read_text(encoding="utf-8")
    assert "—" not in text, path
    assert not HIDDEN.search(text), path
    assert not re.search(r"[\w.+-]+@[\w-]+\.[\w.]+", text), path          # email addresses
    assert not re.search(r"\+\d{1,3}[ -]?\d{3,4}[ -]?\d{3,4}", text), path  # phone numbers


def test_third_party_notices():
    text = (ROOT / "THIRD_PARTY_NOTICES.md").read_text(encoding="utf-8")
    assert "Copyright (c) 2025 Siqi Chen" in text
    assert "MIT License" in text and "THE SOFTWARE IS PROVIDED \"AS IS\"" in text
    assert "https://en.wikipedia.org/wiki/Wikipedia:Signs_of_AI_writing" in text
    assert "CC BY-SA 4.0" in text


# ---------------------------------------------------------------- writing_rules.yaml

def load_rules():
    return yaml.safe_load((PACKS / "writing_rules.yaml").read_text(encoding="utf-8"))


def check(text: str, kind: str):
    """Minimal reference checker for the pack: returns (hard hits, soft hits, passed)."""
    rules = load_rules()
    hard = [r["id"] for r in rules["hard"] if kind in r["kinds"]
            for _ in re.finditer(r["pattern"], text, re.I)]
    soft = [r["id"] for r in rules["soft"] if kind in r["kinds"]
            for _ in re.finditer(r["pattern"], text, re.I)]
    if rules.get("hidden_characters") and HIDDEN.search(text):
        hard.append("hidden_characters")
    return hard, soft, not hard and len(soft) <= rules["soft_limit"]


def test_rules_shape():
    rules = load_rules()
    assert rules["version"] == 1
    assert isinstance(rules["soft_limit"], int) and rules["soft_limit"] >= 0
    assert rules["hidden_characters"] is True
    ids = []
    for group in ("hard", "soft"):
        for r in rules[group]:
            assert set(r) == {"id", "pattern", "message", "kinds"}, r
            assert r["id"] and r["message"]
            assert r["kinds"] and set(r["kinds"]) <= KINDS, r
            re.compile(r["pattern"], re.I)
            ids.append(r["id"])
    assert len(ids) == len(set(ids))


CLEAN_LETTER = """Dear Hiring Team,

I am applying for the Staff Nurse role on the cardiac ward in Leeds. I have
worked nights on a 28-bed medical ward for three years, and most of my patients
are older adults with heart failure.

Last winter our ward had four falls in one month. I suggested we move the
evening medication round 30 minutes earlier so fewer patients walked to the
toilet half asleep. The ward manager agreed to a trial. We had one fall in the
next two months, and the change is still in place.

I also train new starters on the infusion pumps. Most of them are confident
after two shifts, and I keep a short checklist they can take home.

I can start in March and would be glad to talk through the falls trial.

Kind regards,
Sam Example"""

CLEAN_ANSWER = (
    "I want to work on a smaller team where I can see what happens to the reports "
    "I build. At my current firm I close the books for 12 entities, and I rarely hear "
    "whether anyone used the variance notes. Your finance team is six people and "
    "the posting says the analyst presents to the founders each month. That is the "
    "part of the job I would like most."
)

AI_LETTER = """Dear [Company] Hiring Manager,

I am writing to express my keen interest in this role. In today's fast-paced world,
your mission resonates deeply with me. My experience is not just about technical
skills, but about delivering transformative outcomes — a testament to my proven
track record. Additionally, I have spearheaded cutting-edge initiatives,
showcasing my innovative, collaborative, and dynamic approach.

Let's dive into what makes me a valuable asset. At its core, I am passionate
about leveraging synergy to foster a vibrant, robust landscape. In conclusion,
I am confident that my skills align perfectly with your needs.

I hope this helps!"""


def test_clean_human_prose_passes():
    for text, kind in ((CLEAN_LETTER, "letter"), (CLEAN_ANSWER, "answers")):
        hard, soft, ok = check(text, kind)
        assert ok, (kind, hard, soft)
        assert hard == []


def test_obvious_ai_prose_fails():
    hard, soft, ok = check(AI_LETTER, "letter")
    assert not ok
    for rule in ("em_dash", "placeholder", "negative_parallelism", "chatbot_residue", "staged_run_up"):
        assert rule in hard, (rule, hard)
    assert len(soft) > load_rules()["soft_limit"]


def test_hidden_characters_fail():
    hard, _, ok = check("I led the audit​ for two years.", "answers")
    assert not ok and "hidden_characters" in hard


def test_resume_date_ranges_are_allowed():
    hard, soft, ok = check("Analyst, Acme Ltd, Leeds   Jan 2022 – Mar 2024\nNurse   2019 – present", "resume")
    assert ok and not soft, soft
    _, soft, _ = check("I fixed it – and then it broke again.", "letter")
    assert "spaced_en_dash" in soft
