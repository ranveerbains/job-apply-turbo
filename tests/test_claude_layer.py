"""Checks for the Claude Code layer: CLAUDE.md, .claude/skills, .claude/agents, .claude/settings.json.

No network, no workspace. These keep the instructions in step with docs/contracts.md.
"""

import json
import re
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parent.parent
CLAUDE = ROOT / ".claude"
CONTRACTS = ROOT / "docs" / "contracts.md"

PLAYBOOKS = {"greenhouse", "lever", "ashby", "workday", "smartrecruiters", "workable", "icims", "oracle",
             "successfactors", "ukg", "teamtailor", "recruitee", "linkedin-easy-apply", "mycareersfuture",
             "generic"}
STANDARDS = {"resume", "cover-letter", "answers", "answer-vetting", "ai-writing-patterns"}
ALLOWED_DOCS = ({"docs/", "docs/contracts.md", "docs/playbooks/", "docs/standards/"}
                | {f"docs/playbooks/{name}.md" for name in PLAYBOOKS}
                | {f"docs/standards/{name}.md" for name in STANDARDS})

OWN_AGENTS = {"researcher": "sonnet", "doc-writer": "inherit", "doc-reviewer": "inherit",
              "form-filler": "sonnet", "form-vetter": "sonnet"}
OWN_SKILLS = ("find-jobs", "tailor", "apply", "writing-check", "track")
MODELS = {"sonnet", "opus", "haiku", "inherit"}
# Same pattern as the official settings schema (schemastore claude-code-settings.json).
PERMISSION_RULE = re.compile(
    r"^((Agent|Artifact|Bash|Cd|Edit|EnterWorktree|ExitPlanMode|Glob|Grep|KillShell|LSP|Monitor|MultiEdit|"
    r"NotebookEdit|PowerShell|Read|ShareOnboardingGuide|Skill|TaskCreate|TaskGet|TaskList|TaskOutput|TaskStop|"
    r"TaskUpdate|TodoWrite|ToolSearch|WebFetch|WebSearch|Workflow|Write)(\([^)]+\))?|mcp__.*)$")


def layer_files():
    files = [ROOT / "CLAUDE.md"]
    files += sorted(p for p in CLAUDE.rglob("*.md"))
    return [p for p in files if p.exists()]


def frontmatter(path: Path) -> dict:
    text = path.read_text(encoding="utf-8")
    match = re.match(r"^---\n(.*?)\n---\n", text, re.S)
    assert match, f"{path.relative_to(ROOT)} has no front matter"
    data = yaml.safe_load(match.group(1))
    assert isinstance(data, dict), f"{path.relative_to(ROOT)} front matter is not a mapping"
    return data


def contract_commands() -> dict:
    """{command: set of literal words allowed as its first plain-word argument}."""
    text = CONTRACTS.read_text(encoding="utf-8")
    section = text.split("## Commands", 1)[1].split("### Event rules", 1)[0]
    commands: dict = {}
    for line in section.splitlines():
        if not line.startswith("| `"):
            continue
        first_cell = line.split(" | ")[0]
        for chunk in re.findall(r"`([^`]+)`", first_cell):
            tokens = chunk.replace("\\|", "|").split()
            name, words = tokens[0], commands.setdefault(tokens[0], set())
            for token in tokens[1:]:
                words.update(w for w in re.split(r"[|\[\]]", token) if re.fullmatch(r"[a-z][a-z-]*", w))
    return commands


def code_spans(text: str) -> list:
    """Inline code and fenced block lines: the only places commands are written."""
    spans = []
    fenced = re.findall(r"```[^\n]*\n(.*?)```", text, re.S)
    for block in fenced:
        spans.extend(block.splitlines())
    without_fences = re.sub(r"```.*?```", "", text, flags=re.S)
    spans.extend(re.findall(r"`([^`\n]+)`", without_fences))
    return spans


def jk_invocations():
    for path in layer_files():
        text = path.read_text(encoding="utf-8")
        for span in code_spans(text):
            for match in re.finditer(r"\./jk\s+([^\s`]+)((?:\s+[^\s`]+)*)", span):
                yield path, match.group(1), match.group(2).split()
        # prose mentions without code formatting still name a command
        for match in re.finditer(r"(?<![`\w])\./jk\s+([a-z][a-z-]*)", re.sub(r"`[^`]*`", "", text)):
            yield path, match.group(1), []


def test_contract_parsed():
    commands = contract_commands()
    for name in ("sweep", "score", "add", "run", "gate", "record", "practice", "tracker", "check-writing"):
        assert name in commands
    assert {"start", "next", "release", "end", "status"} <= commands["run"]
    assert {"submit-start", "submitted", "outcome", "flagged"} <= commands["record"]


def test_every_jk_command_is_in_the_contract():
    commands = contract_commands()
    found = list(jk_invocations())
    assert len(found) > 30, "the command scan found too little to be meaningful"
    problems = []
    for path, name, args in found:
        where = path.relative_to(ROOT)
        if name.startswith("<") or name == "<command>":
            continue
        if name not in commands:
            problems.append(f"{where}: ./jk {name}")
            continue
        # The first plain lowercase word before any option must be a word the contract names.
        for arg in args:
            if arg.startswith("-"):
                break
            if re.fullmatch(r"[a-z][a-z-]*", arg):
                if arg not in commands[name]:
                    problems.append(f"{where}: ./jk {name} {arg}")
                break
    assert not problems, "commands not in docs/contracts.md:\n" + "\n".join(problems)


def test_docs_paths_are_known():
    problems = []
    for path in layer_files():
        for ref in re.findall(r"docs/[A-Za-z0-9_<>./-]*", path.read_text(encoding="utf-8")):
            ref = ref.rstrip(".,)")
            if "<" in ref or ref in ALLOWED_DOCS:
                continue
            problems.append(f"{path.relative_to(ROOT)}: {ref}")
    assert not problems, "unknown docs paths:\n" + "\n".join(problems)


def test_referenced_claude_files_exist():
    missing = []
    for path in layer_files():
        for ref in re.findall(r"\.claude/(?:skills|agents)/[A-Za-z0-9_./-]+\.md", path.read_text(encoding="utf-8")):
            if not (ROOT / ref).exists():
                missing.append(f"{path.relative_to(ROOT)}: {ref}")
    assert not missing, "\n".join(missing)


@pytest.mark.parametrize("name, model", sorted(OWN_AGENTS.items()))
def test_own_agents(name, model):
    data = frontmatter(CLAUDE / "agents" / f"{name}.md")
    assert data["name"] == name
    assert data["model"] == model
    assert len(str(data["description"])) > 40
    tools = [t.strip() for t in str(data["tools"]).split(",")]
    assert tools and all(tools)
    assert "Agent" not in tools, "agents do not start agents"


def test_all_agents_parse():
    for path in sorted((CLAUDE / "agents").glob("*.md")):
        data = frontmatter(path)
        assert data.get("name") == path.stem, path.name
        assert data.get("description"), path.name
        if "model" in data:
            assert data["model"] in MODELS, path.name


def test_browser_tools_only_where_needed():
    for name in ("researcher", "doc-writer", "doc-reviewer"):
        assert "claude-in-chrome" not in str(frontmatter(CLAUDE / "agents" / f"{name}.md")["tools"])
    vetter = str(frontmatter(CLAUDE / "agents" / "form-vetter.md")["tools"])
    for writing_tool in ("form_input", "computer", "file_upload", "navigate", "Write", "Edit"):
        assert writing_tool not in vetter, f"form-vetter must be read-only: {writing_tool}"
    # Typed values, files and ticks are only visible through script, so the vetter has it,
    # limited by its instructions to the one read-back script.
    assert "javascript_tool" in vetter
    instructions = (CLAUDE / "agents" / "form-vetter.md").read_text(encoding="utf-8")
    assert "only to run the read-back script" in instructions
    script = (CLAUDE / "skills" / "apply" / "browser.md").read_text(encoding="utf-8")
    script = script.split("```js")[1].split("```")[0]
    for writes in (".click(", ".submit(", ".value=", ".checked=", "fetch(", "XMLHttpRequest", "location="):
        assert writes not in script, f"read-back script must only read: {writes}"
    filler = str(frontmatter(CLAUDE / "agents" / "form-filler.md")["tools"])
    assert "tabs_close_mcp" not in filler, "only the main session closes tabs"


def test_all_skills_parse():
    for path in sorted((CLAUDE / "skills").glob("*/SKILL.md")):
        data = frontmatter(path)
        assert data.get("name") == path.parent.name, path
        assert len(str(data.get("description", ""))) > 40, path


@pytest.mark.parametrize("skill", OWN_SKILLS)
def test_own_skills_are_short(skill):
    path = CLAUDE / "skills" / skill / "SKILL.md"
    lines = path.read_text(encoding="utf-8").count("\n")
    assert lines <= 210, f"{skill}/SKILL.md has {lines} lines; move detail to a file beside it"


def test_no_em_dashes():
    offenders = [str(p.relative_to(ROOT)) for p in layer_files() if "—" in p.read_text(encoding="utf-8")]
    assert not offenders, offenders


def test_settings():
    settings = json.loads((CLAUDE / "settings.json").read_text(encoding="utf-8"))
    permissions = settings["permissions"]
    assert set(settings) <= {"$schema", "permissions"}
    assert "defaultMode" not in permissions
    for rule in permissions.get("allow", []) + permissions.get("ask", []) + permissions.get("deny", []):
        assert PERMISSION_RULE.match(rule), rule
    allow = permissions["allow"]
    # Everyday commands run without a prompt; the user's consent steps and link fetches do not.
    for command in ("tracker", "build", "review", "gate", "record", "precheck", "run next", "add --from-sweep"):
        assert f"Bash(./jk {command}:*)" in allow, command
    jk_rules = [r for r in allow if r.startswith("Bash(./jk")]
    assert "Bash(./jk:*)" not in allow and "Bash(./jk run:*)" not in allow and "Bash(./jk add:*)" not in allow
    assert not any(r.startswith(("Bash(./jk run start", "Bash(./jk install", "Bash(./jk questions:")) for r in jk_rules)
    ask = set(permissions["ask"])
    assert {"Bash(./jk run start:*)", "Bash(./jk run *start*)", "Bash(./jk *--user-approved*)"} <= ask
    assert not any(rule.startswith("mcp__claude-in-chrome") for rule in allow), "browser tools are not pre-approved"
    assert not any(rule in ("Bash", "Write", "Edit") or rule.startswith(("Bash(curl", "Bash(python")) for rule in allow)
    deny = set(permissions["deny"])
    for tool in ("send_message", "reply", "forward", "trash_message", "trash_thread"):
        assert f"mcp__claude_ai_Gmail__{tool}" in deny


def test_claude_md_carries_the_fixed_rules():
    text = (ROOT / "CLAUDE.md").read_text(encoding="utf-8")
    contract = CONTRACTS.read_text(encoding="utf-8")
    rules = contract.split("## Rules nothing can loosen", 1)[1].split("\n## ", 1)[0]
    for line in rules.splitlines():
        if re.match(r"^\d\. ", line):
            assert line in text, f"CLAUDE.md is missing: {line}"
    assert "/setup" in text and "setup-check" in text


def test_skills_and_agents_never_write_state_files_by_hand():
    """state/ belongs to ./jk: no instruction tells an agent to add to or edit a state file itself."""
    bad = re.compile(r"\b(add|write|append|put|edit)\w*\s+(it|them|this|that|the \w+)?\s*(to|in|into)\s+"
                     r"`(workspace/)?state/", re.I)
    hits = [f"{path.name}: {m.group(0)}" for path in sorted(Path(ROOT, ".claude").rglob("*.md"))
            for m in bad.finditer(" ".join(path.read_text(encoding="utf-8").split()))]
    assert not hits, hits
