# Source scouting (sources stage)

Run after targets, eligibility and the run defaults for `run.parallel` are
known. If `run.parallel` is not set yet, ask it now (1 to 10, default 3).

## 1. Propose the team

Build one brief per scout from what is saved. Typical team:

| Scout | Brief |
|---|---|
| One per region x field | Boards in `packs/regions/<cc>.yaml` and `packs/fields/<field>.yaml` whose `fields` or `countries` match, plus any the scout finds for that pair; the field pack's `scout_briefs` |
| Employers | The watchlist employers and similar employers (same industry, size and city), found through `./jk probe` and web-search discovery (`./jk discover`, see `.claude/skills/find-jobs/discovery.md`) |
| Niche and public | Government, professional-body, union, university and community boards for the fields and places |

Also run `./jk sources --suggested`: job sites other users found useful
(`packs/suggested_sources.yaml`) that fit the user's industries and target
countries, each with its terms note and the exact config entry. They are
suggestions only. Give each to the scout for its lane to verify, like pack
boards.

Merge small pairs (two fields in one country can share a scout). Never more
than `run.parallel` scouts and never more than 10. Show the list:

```
Proposed scouts (3 at once, about the cost of 3 short sessions):
  1. GB x finance       boards for management accounting roles in London and Reading
  2. Employers          probe 12 named and similar finance teams in London
  3. Public and bodies  civil service, NHS finance, ACCA and ICAEW boards
```

Ask with AskUserQuestion: run as proposed (recommended), edit the list, or
skip scouting and use pack boards only. Apply edits in chat.

## 2. Spawn

Start every scout in one message so they run in parallel, with
`subagent_type: scout`. Each prompt holds:

- the brief (one line) and the scout's lane (region and field, employers, or
  niche)
- the track titles and 2 to 4 search keywords, the places, remote countries,
  `targets.employment_types`, `targets.max_years_required`
- `needs_sponsorship` countries, so a scout can note boards that mostly list
  roles closed to them
- the boards already in `config.sources` and in the packs it covers, so it
  verifies those and does not re-report them as new
- the exact config shapes (below) and a limit: at most 12 sources, report
  under 400 words

Scouts never see the CV, facts or anything personal beyond titles, places and
the work-rights flag.

## 3. Show results and let the user pick

Merge the reports into one table, best first:

```
#  Source                     Live matches  Access   Config entry                               Note
1  greenhouse:example-co      4             ATS      boards: {company: Example Co, ats: greenhouse, slug: example-co}
2  Adzuna GB                  37            API      apis.adzuna: true                          needs a free key
3  jobs.ac.uk finance feed    6             RSS      rss: {name: jobs.ac.uk finance, url: ...}
4  Civil Service Jobs         11            browser  agent_boards: {name: ..., url: ...}        no feed; an agent searches it
```

Add the suggested sites the scouts verified, marked `suggested`. Then ask
which to keep (AskUserQuestion with multiSelect for up to 4 groups, or chat
for a longer list). Write only the ones the user picks; a suggestion nobody
picked stays out of the config. Point out any terms restriction a scout reported;
such boards go under `sources.manual` only.

## 4. Save and test

- ATS boards: `boards: [{company, ats, slug}]` (Workday: `workday: [{company,
  url}]`). Prefer `./jk probe <name> --add` for watchlist employers.
- APIs: `apis: {mycareersfuture, adzuna, reed, nhsjobs}` true (mycareersfuture and
  nhsjobs need no key); keys go in
  `workspace/secrets.env` by the user's own hand (`sources.keys`).
- RSS: `rss: [{name, url, company}]` (`company` only for one employer's own feed).
- Boards an agent searches each standard or deep sweep: `agent_boards:
  [{name, url, notes, browser}]` (`browser: true` when it needs a sign-in).
- Boards whose terms forbid automated reading, and boards the user only
  wants as links: `manual: [{name, url}]`. Never put a board the user wants
  searched in `manual`: nothing searches it there.
- Search-result files from scouts (`workspace/discover/urls-scout-*.txt`):
  `./jk discover --urls-file <file>` checks every ATS link in them against the
  user's filters and watches the boards with matching jobs.
- Industries already chosen in targets pick boards from `packs/ats_boards.csv`.

Run the test sweep:

```
./jk sweep --depth quick --explain
./jk sweep --only <new source keys> --explain     # to test just the new ones
```

Show per-source counts and errors, then a few kept and a few dropped jobs
with the reason. If a source errors, drop it or fix the entry.

## 5. Second round

Coverage is thin when fewer than about 10 relevant live jobs came back across
all sources for a normal 30-day window, or when a whole target place or track
has none. Then offer a second round aimed only at the gaps ("no Reading
roles", "nothing for the audit track"), with new briefs. Stop after the
second round unless the user asks for more; some fields simply have few
postings online, and the manual list covers the rest.

## LinkedIn

Default `sources.linkedin.mode: links`: Claude builds search links (see
`.claude/skills/find-jobs/linkedin.md`) and the user opens them, then pastes
jobs they like. Offer `off` for people who do not use LinkedIn. In `links`
and `off` modes nothing on linkedin.com is automated: `./jk` treats every
LinkedIn application URL as the user's to submit (never claimed by a run,
blocked by the gate), whatever `portals.yaml` says.

`browser` mode: show this warning before accepting it, word for word:

> LinkedIn's User Agreement does not allow automated access to its site. In
> browser mode Claude runs LinkedIn searches in your signed-in browser for
> you, and fills and submits LinkedIn Easy Apply forms there during /apply
> runs. LinkedIn may detect this and restrict or suspend your account. You
> take that risk. Links mode gets most of the benefit without it.

Ask with AskUserQuestion: "Keep links mode (recommended)" or "Use browser
mode, I accept the risk". Save `browser` only after the second option is
chosen. Then fill `sources.linkedin.keywords` from the track titles and
`geo_ids` from each region pack's `linkedin_geo_id` (blank ids mean that
country uses the location parameter).
