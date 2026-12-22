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

`lookback_days` (optional, 1 to 365) gives one track a longer search window
than the sweep's usual one, for roles that stay open for months (graduate
trader programmes, for example). The sweep fetches back that far, and only
jobs on that track are kept from the extra days:

```yaml
  - id: trading
    name: Trading
    titles: [Graduate Trader, Junior Trader]
    lookback_days: 90
```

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
| `company_cap` | `{roles: 2, days: 180, overrides: {}}` | At most this many applications per employer in this many days. `overrides` sets another cap for one employer, alone (`{"Example Co": 1}`) or with its own window (`{"Example Co": {roles: 1, days: 365}}`) |
| `employer_groups` | `[]` | Limits shared by several employers: `{name, brands: [Brand A, Brand B], roles: 3, days: 365, one_active: false}` allows 3 applications across all the brands in 365 days (`days` defaults to `company_cap.days`). `one_active: true` holds new applications while one is still in process (applied, interviewing or offer). Needs `roles`, `one_active` or both. Setup asks once; limits a portal states are added during /apply |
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
| `agent_boards` | Job sites a researcher agent searches at every `standard` and `deep` sweep: `{name, url, notes, browser}`. `notes` holds search pages or quirks (for example category URLs, or "listed dates are reposts"). `browser: true` for a site that needs a sign-in or builds its pages with scripts; Claude then searches it in your browser when it is connected. Add only sites whose terms do not forbid automated reading |
| `manual` | Boards you browse yourself: `{name, url}`. Never fetched. Each sweep lists them as links and reminds you they are not searched; move a site to `agent_boards` to have it searched |
| `portfolio_pages` | Public job pages of investors (venture firms, accelerators) listing jobs at the companies they back: `{name, url}`, `https` only. Standard and deep sweeps read each page once (only if its robots.txt allows it), take the employers' names and look up their own boards; boards with matching jobs join the watchlist. Add only pages whose terms you have read and that do not forbid automated reading |

Suggested sites: `packs/suggested_sources.yaml` lists job sites other users found useful
(bank and exchange Workday sites, crypto boards and feeds, investor job pages), each tagged by industry and country with a note on its terms. Setup shows the ones
that fit you and adds only those you pick; `./jk sources --suggested` lists them at any time.
Nothing in that file is searched until it is in your config.

Large-employer systems: Eightfold career sites on `eightfold.ai` are read from their published
sitemap (robots.txt is checked on every run). Oracle Recruiting Cloud, SAP SuccessFactors, iCIMS and
Jibe are not read by a script: Oracle's and iCIMS's terms forbid automated access, SuccessFactors
career hosts disallow it in robots.txt, the employer-domain sites of all of them fall under each
employer's own terms, and their listing APIs are internal. Put such boards in `manual`, or in `agent_boards` with `browser: true` so
`/find-jobs` searches them through the browser,, and `./jk reroute` looks for a guest-apply copy of
each job found there.

Employers you add with `./jk probe "<name>" --add` go to
`state/watchlist.csv` and are swept with the rest.

### documents

| Key | Default | Meaning |
|---|---|---|
| `resume` | `tailored` | `tailored`: the built-in template, reordered and reworded from true facts for each job. `own_docx`: your own Word design, tailored the same way with its layout kept (needs Microsoft Word or LibreOffice for the PDF). `fixed`: your own PDF, sent unchanged |
| `fixed_resume` | `null` | Path inside the workspace for `fixed`, for example `uploads/my-cv.pdf` |
| `own_docx` | `null` | Path inside the workspace for `own_docx`, for example `uploads/my-cv.docx`. Set up with `./jk own-template map`, `check` and `approve` (see below) |
| `paper` | `A4` | `A4` or `Letter` |
| `spelling` | `en-GB` | Spelling used in documents |
| `max_pages` | `{resume: 2, letter: 1, statement: 3}` | Page limits. The build trims the least relevant items to fit and fails if it cannot |
| `cover_letter` | `when_accepted` | `always`, `when_accepted` (when the form has a place for one) or `when_required` |
| `file_prefix` | `""` | Start of the file names. Blank uses your name |
| `font_path` | `null` | A `.ttf` font, only if your name has characters the built-in fonts cannot show |
| `folder_layout` | `by_status_country` | `by_status_country`: job folders sit in `applications/<pending\|done\|closed\|skipped>/<Country>/` and move as their status changes. `flat`: all in `applications/`. After changing it, run `./jk tracker arrange` |

#### Your own Word design (`own_docx`)

Setup maps your .docx once into `own_docx_map.yaml`: which paragraph is the
headline, the summary, each section heading, entry, bullet, list item and
skills line, under the ids in `resume.yaml`. For each job the same
`spec.json` as the built-in template is applied to a copy of your file:
reworded bullets, reordered bullets and sections, hidden items and
`trim_order` cuts to fit the page limit. Only the changed words are
replaced, inside the run that held them, so fonts and bold lead-ins stay;
every other paragraph and every other part of the file is left byte for
byte. Each result is checked against the map so nothing visible is dropped
or duplicated, and every word in it, the untouched parts included, goes
through the writing, never-claim and confidential checks.

Refused, with the reason, so you can fix the file or pick `tailored` or
`fixed`: text boxes holding text, newspaper-style columns, tracked changes,
embedded documents, sections side by side in table columns (sidebar
designs), two entries side by side in one table row, and mapped text inside
content controls or nested tables. A table where each row is one entry (for
example dates in one column, the job in the other) is fine. Text the map
marks `static` (a grid of skill chips, a table of awards) is kept exactly as
it is: it moves and hides with its section but cannot be reworded.

Wording in your file that must change on every build (a past role still in
the present tense, a word your facts rule out) goes in `resume.yaml`
`template_fixes` as `{find, replace}` pairs. They apply to every mapped
paragraph, entry lines included, whatever the job's spec says, and a fix
whose text is no longer in the template stops the build until it is updated.

The cover letter is made from the same file: your header block (everything
above the chip grid, summary or first section, with the job's headline),
page setup, fonts, styles, headers and footers are kept, a "Cover Letter"
heading takes the style and case of your first section heading, and the
letter text takes the style of your summary paragraph. When that cannot be
done (no header with your name above the first section, no summary or text
paragraph, the template not approved, no converter), the build uses the
built-in letter layout and says why in a warning.

The PDF is made by Microsoft Word (macOS, Windows) or LibreOffice (any
system), found automatically; `./jk doctor` and `./jk own-template status`
say which. `JOBKIT_DOCX_CONVERTER=word`, `libreoffice` or the path of a
`soffice` program picks one. With neither installed, install LibreOffice
(free) or choose `tailored` or `fixed`.

### forms

| Key | Default | Meaning |
|---|---|---|
| `demographics` | `decline` | `decline` picks "prefer not to say" everywhere. `provide` uses `demographic_answers` only. Setup always asks you this, with no option pre-selected, and saves only your own answer |
| `demographic_answers` | `{}` | Your answers by category, used only with `provide`. A category may hold a list of wordings you accept, because option names differ by country (`race: [Asian, Indian]`): a form answer must match one of them |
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
  band_rule: midpoint
  no_row: use_expected
  company_types: {}
  markets:
    "GB": {currency: GBP, period: year, expected: 46000, floor: 40000, current: null}
```

| Key | Default | Meaning |
|---|---|---|
| `markets` | `{}` | One entry per country: `currency`, `period` (`year`, `month`, `week`, `day` or `hour`, as pay is usually quoted there), `expected` (what you ask for), `floor` (the lowest you would accept), `current` (optional; `null` means forms get "prefer not to say" or the question comes to you). Optional: `round_to` and `rows`, below |
| `band_rule` | `midpoint` | When a posting shows a band. `midpoint`: the band's middle when it is above your figure, else your figure. `figure`: always your own figure, even under a higher band. `top`: the band's top. A band that tops out under your figure but over your floor gets its top. Never the bottom of a band |
| `below_band` | `ask` | When the whole band is under your floor: `apply_at_top`, `ask` or `skip` |
| `no_row` | `use_expected` | When a market has rows and none fits the job: `use_expected` (the market's own figure) or `ask` (research a figure and wait for your approval) |
| `company_types` | `{}` | Optional kinds of employer, for rows: `{id: {means: "one plain sentence", companies: ["Named Co"]}}` |

A market can start with one figure and stay that way. If your figure changes
with the kind of role or employer, add rows:

```yaml
salary:
  company_types:
    startup: {means: "Private companies under 200 people", companies: []}
    public: {means: "Government bodies and publicly funded services", companies: ["Northgate Council"]}
  markets:
    "GB":
      currency: GBP
      period: year
      expected: 46000
      floor: 40000
      round_to: 1000            # round a band's middle up to this step
      rows:
        - {track: analyst, expected: 44000}
        - {company_type: startup, expected: 50000, floor: 44000}
        - {track: analyst, company_type: public, expected: 42000, floor: 38000}
```

- A row has a `track` (an id from `tracks`, or a list), a `company_type` (an
  id from `company_types`, or a list), or both, and its own `expected` and
  optional `floor` (else the market's). Currency and period are the
  market's.
- The most specific row that fits a job wins (track and company type beat
  either alone); on a tie the first listed wins; if none fits, `no_row`
  decides. Two rows for the same track and company type are an error.
- A job's track is the one in its `spec.json` (else `score.json`). Its
  company type is the type that lists the company under `companies`, else
  the one an agent recorded in `jd.md` with the evidence
  (`./jk salary ID --company-type T --why TEXT`). If a row could depend on a
  type that is not recorded, the form waits for you.
- `./jk salary ID` prints the figure for a job and where it came from. The
  form-filler enters exactly that, and the form check works it out again and
  fails any other figure unless you approved it for that job. It also fails
  any salary figure for a country with no market.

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
| `enabled` | `false` | Lets `/track` read job emails through a Gmail connector, read-only, and shows the replies on the dashboard |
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
