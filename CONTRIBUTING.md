# Contributing

Thank you for helping. The most useful contributions are often small: a
portal rule that held for you, a job board for your country or field, a fix
to a playbook after a form changed. You do not need to write Python for
those.

## Never include personal data

- Never commit anything from `workspace/`. It is gitignored; keep it that way.
- Issues, pull requests, test fixtures and examples use invented people and
  invented employers only. `examples/personas/` shows the style.
- When you report a form problem, describe the field labels and what
  happened. Do not paste your `form_dump.json`, answers or documents.

## Where things live

| Folder | What |
|---|---|
| `jobkit/` | The Python package behind `./jk`. One module per command in `jobkit/commands/` |
| `.claude/skills/`, `.claude/agents/` | Instructions for Claude: the six skills and the six agents |
| `packs/` | Data: setup questions, field and region packs, company boards, portals, writing rules |
| `docs/` | Guides, `playbooks/` per portal, `standards/` for documents and answers, `diagrams/` |
| `examples/` | Invented personas and local practice forms |
| `tests/` | pytest tests, no network, no real data |

[docs/contracts.md](docs/contracts.md) defines every command, file format and
interface between the scripts, the skills and the packs. **When an interface
changes, change contracts.md first**, then the code, then the skills.

## Running the tests

```
./jk install
.venv/bin/python -m pip install -r requirements-dev.txt
.venv/bin/python -m pytest
```

On Windows use `.venv\Scripts\python.exe`. Tests must not touch the network
or any real workspace.

## Contributing data

### Portals (`packs/portals.yaml`)

Record what you learn in your own `workspace/portals.yaml` first. When a rule
holds for everyone, send it here. Each entry has exactly `match`, `status`,
`lanes`, `account`, `playbook` and `note`. Rules the tests enforce:

- `status` is `ok`, `try`, `desk` or `never`. Use `ok` only for a portal that
  has worked end to end without the user present; otherwise `try`.
- A portal with `account: required` cannot have `lanes: parallel`.
- `playbook` names a file in `docs/playbooks/`.
- Say "Seen once" in the note for a single observation, and "Unverified"
  when you have not tried it.
- More specific matches go before broader ones.

### Playbooks (`docs/playbooks/`)

One file per portal family, with the sections `## Open the form`,
`## Fields`, `## Uploads`, `## Consent boxes` and `## Success`. Write what a
form-filler needs to know that `generic.md` does not already say. Describe
what to do, never how to get around a CAPTCHA, a sign-in or a site's terms.

### Company boards (`packs/ats_boards.csv`)

Columns `company,ats,slug,industries,countries`, with `;` between several
values. The file is sorted by company name with no duplicate boards.
Teamtailor and Workday rows use the careers site URL as the slug. Check a
board with `./jk probe "<Company>"` before adding it.

### Region and field packs (`packs/regions/`, `packs/fields/`)

Shapes are in contracts.md. For job boards, set `access` honestly:

- `api` or `rss` only for a documented public endpoint. Set `adapter` when
  code in `jobkit/sources/` reads it (`mycareersfuture`, `adzuna`, `reed`,
  `nhsjobs`, `rss`). A board with no adapter is searched by agents, not by the scripted
  sweep;
- `browser` for a public page with no feed;
- `manual` when the terms forbid automated access, a login is needed, or the
  site blocks automated requests.

Add a `linkedin_geo_id` only if you checked it. Eligibility phrases should be
the plain wording postings use to exclude someone who needs sponsorship.

### Writing rules (`packs/writing_rules.yaml`)

Patterns are case-insensitive Python regular expressions. Add a test case in
`tests/test_packs.py` showing text the rule catches and plain human text it
leaves alone. Prefer soft rules; a hard rule fails a document on one hit.

## Contributing code

- Python 3.9 or newer, with `from __future__ import annotations`.
- Standard library plus `requirements.txt` only.
- No person, company preference, location, title or salary in code. Those
  belong in the user's workspace or in packs.
- A new command is a new module in `jobkit/commands/` with
  `register(subparsers, common)`; `cli.py` picks it up. Add it to the
  commands table in contracts.md.
- When a command needs both locks, lock `state/run.json` first, then the
  tracker.
- All network access goes through `jobkit.net`. Sources use public,
  documented endpoints only.
- Add tests for the behaviour, using the personas and fixtures.

## Contributing to skills and agents

- Every `./jk` command a skill or agent mentions must be in contracts.md;
  a test checks this.
- `SKILL.md` files stay under about 210 lines. Put detail in a file beside
  the skill and point to it.
- Agents never start other agents. Only the form-filler and form-vetter get
  browser tools, and the vetter's are read-only.
- Do not pre-approve browser tools or broad Bash in `.claude/settings.json`.
- The rules in "Rules nothing can loosen" (contracts.md and CLAUDE.md) are
  not open to change in a pull request that adds a feature. If you think one
  is wrong, open an issue to discuss it first.

## Style for anything a user reads

Plain, concrete words and short sentences, for a job seeker who may not be a
developer. No em dashes (a test checks the skills, playbooks, standards and
notices). No marketing language. Do not describe a feature the code does not
have.

## Pull requests

- One topic per pull request.
- Say what you changed, why, and how you checked it (tests, a practice run
  with `./jk practice`, or a real form you filled at your desk).
- For portal and playbook changes, say when you saw the behaviour.

By contributing you agree that your contribution is licensed under the MIT
licence in [LICENSE](LICENSE).
