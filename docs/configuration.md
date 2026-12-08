# Configuration

`/setup` writes all of this for you. This page is for checking or changing a
setting by hand. You can also ask Claude ("set my minimum score to 70") or
re-run one stage (`/setup targets`).

Your settings live in `workspace/`, which git ignores. After editing
`config.yaml` by hand, ask Claude to run `./jk doctor`; it reports any value
that is not allowed.

## Files in your workspace

| File | What it holds | Who writes it |
|---|---|---|
| `config.yaml` | Settings, described below | setup, you |
| `facts.md` | Every verified fact about you, one per line, tagged and dated. The only source of claims | setup, you, Claude when you correct it |
| `resume.yaml` | Your resume as structured sections, plus one version per track | setup |
| `stories.md` | Short stories of things you did and what changed, for letters, essays and interviews | setup, /track |
| `answers.yaml` | Approved answers to form questions and approved essays | setup, /apply when you answer a question |
| `rules.md` | Your preferences, one rule per topic (writing, targeting, forms) | any skill when you state a preference |
| `portals.yaml` | Your overrides for application portals | setup, /apply |
| `secrets.env` | Optional API keys | you only |
| `uploads/` | Your CV and other documents | you |
| `writing_samples/` | Things you wrote yourself, used to match your voice | you |
| `tracker.xlsx` | One row per job | `./jk` only |
| `applications/` | One folder per job: the ad, score, documents, form record, reviews, proof of submission | `./jk` and agents |
| `state/` | Run state, sweep results, source health, watchlist | `./jk` only |
| `reports/dashboard.html` | The dashboard | `./jk dashboard` |

Do not edit `tracker.xlsx` or `state/` by hand while a run is going. Ask
Claude to change a row instead (it uses `./jk tracker set`).

### Tags in facts.md

```
- [resume] Assistant Accountant, Example Ltd, Mar 2024 to now (2026-01-10)
```

- `[resume]`: may be used anywhere.
- `[letter]`: letters and answers only (true, but too detailed for a resume).
- `[form]`: form fields only, never in documents (registration numbers,
  grades you keep off the resume, referee details).

Items under the "Never claim" heading must never appear in any document or
form.

## config.yaml

Quote two-letter country codes (`"GB"`, `"NO"`) and the word `"off"`. YAML
reads a bare `NO` as false and a bare `off` as false.

### person

Your name, preferred name, pronouns, email, phone, address and links. Only the
four links here (`linkedin`, `github`, `portfolio`, `website`) are ever entered
into forms; an empty link stays empty. The form check fails any name, email,
phone or link on a form that does not match these.

### tracks

One entry per resume version, each aimed at one family of roles:

```yaml
tracks:
  - id: management
    name: Management accounting
    titles: [Management Accountant, Finance Analyst]
    exclude_titles: []
```

The titles are also the search keywords. One track is fine; more than three
usually means the search is unfocused.

### targets

| Key | Default | Meaning |
|---|---|---|
| `fields` | `[]` | Field pack ids from `packs/fields/` (for example `healthcare`, `finance`). Turns on that field's questions, boards and scout briefs |
| `exclude_titles` | `[]` | Words that rule a title out for every track |
| `seniority_exclude` | `[]` | Seniority words that rule a title out, such as `Senior`, `Head`, `Director` |
| `max_years_required` | `null` | Skip jobs asking for more years than this. A range counts by its minimum; "preferred" years do not count. `null` means no limit |
| `unstated_years` | `apply` | When a job states no years: `apply`, `review` (score with caveats, and ask before applying) or `skip` |
| `employment_types` | `[full_time]` | Any of `full_time`, `part_time`, `contract`, `internship`, `temporary` |
| `locations` | `[]` | Places, best first: `{country: "GB", places: [London], remote: false}` |
| `remote` | `{accept: false, countries: []}` | Whether remote jobs count, and which countries a remote employer may be in |
| `relocate` | `false` | Whether you would move |
| `exclude_companies` | `[]` | Employers never applied to. Setup proposes your current employer |
| `dealbreakers` | `[]` | Plain sentences judged when each job is scored, such as "permanent night shifts" or "commission-only pay" |
| `company_cap` | `{roles: 2, days: 180, overrides: {}}` | At most this many applications per employer in this many days. `overrides` sets a lower cap for one employer: `{"Example Co": 1}` |
| `min_score` | `60` | Each job gets a fit score from 0 to 100: about 80 or more means you meet nearly everything it asks, about 60 the main requirements with a gap or two, under 40 a stretch. Jobs scoring lower than this are not added. Lower sends more, weaker-fit applications; higher sends fewer, stronger ones |

### work_rights

Per country:

```yaml
work_rights:
  "GB": {authorised: true, needs_sponsorship: false, status: "British citizen"}
  "US": {authorised: false, needs_sponsorship: true, status: "would need a work visa"}
```

Used for work-rights questions on forms and checked by the form check. Where
`needs_sponsorship` is true, the sweep drops postings whose text matches the
region pack's "no sponsorship" phrases. A form for a country with no entry
here is a question for you, never a guess.

### availability

`notice_weeks`, `earliest_start`, `office_days_ok` (0 to 5), `travel_ok`,
`shifts_ok`. Simple form questions get the bare value ("4 weeks").

### sources

| Key | Meaning |
|---|---|
| `industries` | Tags that pick company boards from `packs/ats_boards.csv`, for example `consumer` (shops, food and travel brands), `saas` (companies selling software online), `fintech` (banking apps, payment companies), `healthcare` (hospitals, clinics, health-tech). Setup fills them from your field |
| `boards` | Extra company boards: `{company, ats, slug}`, where `ats` is greenhouse, lever, ashby, smartrecruiters, recruitee, workable, teamtailor or eightfold (`slug` is the career site link on `eightfold.ai`, such as `https://example.eightfold.ai/careers`) |
| `workday` | Workday career sites: `{company, url}` |
| `apis` | `mycareersfuture` (Singapore), `adzuna`, `reed` (UK), `nhsjobs` (NHS Jobs, England and Wales): `true` to use. Adzuna and Reed need keys in `secrets.env`; the other two need none |
| `rss` | Job feeds: `{name, url, company}`. `company` names the employer for an employer's own feed, whose items carry none. Read in `standard` and `deep` sweeps |
| `linkedin` | `mode`: `"off"`, `links` (default) or `browser`; `keywords`; `geo_ids` per country |
| `alert_emails` | `true` to read job-alert emails through a Gmail connector, read-only. Setup turns it on only if you connect Gmail, after showing you ready-made searches (each region pack board's `search_url`) to switch alerts on |
| `manual` | Boards you browse yourself: `{name, url}` |
| `portfolio_pages` | Public job pages of investors (venture firms, accelerators) listing jobs at the companies they back: `{name, url}`, `https` only. Standard and deep sweeps read each page once (only if its robots.txt allows it), take the employers' names and look up their own boards; boards with matching jobs join the watchlist. Add only pages whose terms you have read and that do not forbid automated reading |

Large-employer systems: Eightfold career sites on `eightfold.ai` are read from their published
sitemap (robots.txt is checked on every run). Oracle Recruiting Cloud, SAP SuccessFactors, iCIMS and
Jibe are not read by a script: Oracle's and iCIMS's terms forbid automated access, SuccessFactors
career hosts disallow it in robots.txt, the employer-domain sites of all of them fall under each
employer's own terms, and their listing APIs are internal. Put such boards in `manual` (or let
`/find-jobs` search them through the browser), and `./jk reroute` looks for a guest-apply copy of
each job found there.

Employers you add with `./jk probe "<name>" --add` go to
`state/watchlist.csv` and are swept with the rest.

### documents

| Key | Default | Meaning |
|---|---|---|
| `resume` | `tailored` | `tailored`: reordered and reworded from true facts for each job. `fixed`: your own PDF, sent unchanged |
| `fixed_resume` | `null` | Path inside the workspace for `fixed`, for example `uploads/my-cv.pdf` |
| `paper` | `A4` | `A4` or `Letter` |
| `spelling` | `en-GB` | Spelling used in documents |
| `max_pages` | `{resume: 2, letter: 1, statement: 3}` | Page limits. The build trims the least relevant items to fit and fails if it cannot |
| `cover_letter` | `when_accepted` | `always`, `when_accepted` (when the form has a place for one) or `when_required` |
| `file_prefix` | `""` | Start of the file names. Blank uses your name |
| `font_path` | `null` | A `.ttf` font, only if your name has characters the built-in fonts cannot show |

### forms

| Key | Default | Meaning |
|---|---|---|
| `demographics` | `decline` | `decline` picks "prefer not to say" everywhere. `provide` uses `demographic_answers` only. Setup always asks you this, with no option pre-selected, and saves only your own answer |
| `demographic_answers` | `{}` | Your answers by category, used only with `provide` |
| `marketing_consent` | `false` | Whether marketing and talent-pool boxes may be ticked |
| `legal_boxes` | `ask` | `ask`, or `tick_required_standard` to tick required privacy and accuracy boxes without asking. Arbitration, background-check, signature and fee boxes are never ticked for you either way |
| `nda_boxes` | `ask` | `ask`, or `agree` to accept plain NDA and confidentiality boxes without asking (you are told which). One that needs a signature, or is bundled with arbitration, a waiver, a background check, a fee, a non-compete or rights to your work, still asks |
| `source_answer` | `"Company website"` | Default for "how did you hear about us" when the real source is not an option |
| `optional_sections` | `fill` | `fill` completes optional education, work history and language sections from your resume; `skip` leaves them |
| `no_ai_requests` | `continue` | When an employer asks applicants not to use AI. `continue` writes and submits as usual and names the employer in the report; `ask` pauses for you to read and rewrite; `skip` drops the job. A box declaring that you did not use AI is left for you, whatever this says; it is ticked for you only if you wrote that text yourself and confirm it |

### salary

```yaml
salary:
  below_band: ask
  markets:
    "GB": {currency: GBP, period: year, expected: 46000, floor: 40000, current: null}
```

- `expected` is entered when no band is posted. When a posted band contains
  your figure, the form gets your figure or the band's midpoint if that is
  higher; a band entirely above your figure gets its midpoint. Never the
  bottom of a band.
- `floor` is the lowest you would accept.
- `below_band`: what to do when a posted band tops out under your floor:
  `apply_at_top`, `ask` or `skip`.
- `current`: optional. `null` means forms get "prefer not to say" or the
  question comes to you.
- A form for a country with no market here is a question for you. The form
  check fails any salary figure that has no market behind it.

### run

| Key | Default | Meaning |
|---|---|---|
| `submit` | `auto` | `auto`, `ask` or `never`. See [safety-and-privacy.md](safety-and-privacy.md#how-submitting-works) |
| `default_count` | `5` | Applications per run unless you say otherwise |
| `parallel` | `3` | Agents at once, 1 to 10 |
| `browser` | `chrome` | `chrome`, or `none` to prepare documents only |

### inbox

| Key | Default | Meaning |
|---|---|---|
| `enabled` | `false` | Lets `/track` read job emails through a Gmail connector, read-only |
| `silent_days` | `3` | An application with no email at all after this many days is listed as a possible silent failure (the form may not have gone through) |
| `follow_up_days` | `14` | An application with no reply for this many days gets the next action "Follow up". You send any follow-up yourself; Claude never sends email |

### guard

- `never_claim`: skills or claims that must never appear, such as the
  finished version of a qualification still in progress.
- `confidential`: client names, internal project names and anything else
  under NDA.

The writing check, the build and the form check all fail text containing
these terms.

## rules.md

Preferences in plain sentences, one rule per topic, under Writing, Targeting
and Forms and submitting. For example: "Simple form questions get the bare
value, no sentence." When you correct Claude or state a preference, it saves
it here (or in the file that fits better) and tells you where. Rules shape
how things are done; they never add facts and never loosen the fixed safety
rules.

## answers.yaml

```yaml
questions:
  - id: notice
    patterns: ["notice period", "how soon can you start"]
    answer: "4 weeks"
    approved: 2026-01-10
essays:
  - id: why_company
    type: why_company
    answer: "..."
    approved: 2026-01-10
```

`patterns` are phrases a form might use; a form question matching one gets
that answer. Answers you give during `/apply` are added here so the same
question is never asked twice. Essays are saved only after you approve the
wording.

## portals.yaml

Your overrides for `packs/portals.yaml`, matched by part of the apply link:

```yaml
portals:
  - match: linkedin.com
    status: never        # ok | try | desk | never
    lanes: serial        # parallel | serial_by_host | serial
    account: required    # none | optional | required
    playbook: linkedin-easy-apply
    session_minutes: 20  # optional: the form is lost after about this long
    note: "do not use"
```

- `ok`: proven to work without you. `try`: attempt it and record the result.
  `desk`: needs you present, held for desk runs. `never`: not used.
- `serial_by_host`: one application at a time on that host, for portals with
  a shared login or emailed codes. `serial`: one at a time across the run.
- `session_minutes`: for portals whose signed-in form times out. Every
  question you need to answer is asked before the form is opened, and the
  form is filled in one pass.

## secrets.env

```
ADZUNA_APP_ID=
ADZUNA_APP_KEY=
REED_API_KEY=
```

You edit this file yourself. Claude's file-reading tool is blocked from it by
the project settings.

## Where to look next

- [contracts.md](contracts.md) for the exact file formats and command list.
- `jobkit/templates/config.skeleton.yaml` for the empty starting file.
- `examples/personas/` for three finished example setups.
