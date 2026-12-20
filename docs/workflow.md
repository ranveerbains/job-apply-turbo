# Workflow

What happens when you search and when you apply, step by step. The commands
named here are run by Claude; you do not need to type them. Exact formats are
in [contracts.md](contracts.md).

## Who does what

- **The main session** is the Claude Code conversation you type into. During
  `/apply` it is an orchestrator: it runs `./jk` commands, starts agents,
  reads their one-line reports, asks you questions and clicks Submit. It
  never fills forms and never reads whole pages or documents.
- **Agents** do one task each in a fresh context and report back in one line
  (see the agents table in the [README](../README.md#the-agents)).
- **`./jk`** is the command line. It is the only thing that writes
  `tracker.xlsx` and the files under `workspace/state/`, and it makes every
  decision that must be exact: duplicates, caps, page limits, writing rules,
  form checks and the submit gate.

## Finding jobs

### Depths

| Depth | What runs | Look-back window |
|---|---|---|
| `quick` | The scripted sweep of company boards and search APIs (feeds are skipped), job-alert emails if you turned them on, then scoring of the top candidates | At most 3 days |
| `standard` | Quick, plus feeds, web-search discovery of employer boards (about 8 searches), agents searching job boards for your fields and places, and a recheck of older backlog rows | Days since the last successful sweep of each source; 180 days the first time |
| `deep` | Standard, plus a wider discovery pass (about 20 searches), agents finding new employers and their boards, and LinkedIn passes | At least 30 days; 180 days the first time |

### Steps

1. **Sweep** (`./jk sweep`). Fetches every source in parallel: company boards
   picked by your industries, boards you added, your watchlist, enabled search
   APIs and feeds. A failing source is recorded and never stops the sweep; a
   board that returns "not found" three sweeps in a row is retired.
2. **Remove duplicates** within the sweep and against the tracker: the same
   source id, the same link, or the same company with the same title. "The
   same title" ignores word order, plurals, common abbreviations, reference
   codes and place decorations ("Analyst, Payroll (Leeds)" is "Payroll
   Analyst"). A plausibly similar title (a level only one side names, a team
   or qualifier added, one title in two named places) is flagged for a closer
   look, never dropped; screen and the gate ask about it when you applied to
   the other one, until you say they are different jobs.
3. **Filter** on your settings: excluded titles, seniority words, years asked
   for, places and remote countries, employment types, excluded employers,
   and sponsorship wording when you need sponsorship in that country.
   `./jk sweep --explain` shows examples of kept and dropped jobs with the
   reason for each.
4. **Prescore** each remaining job, a quick sort key from 0 to 100: the
   title against your track titles and past job titles, skills from your
   resume found in the description, how high the place sits in your list,
   and how recently it was posted.
5. **Score.** Researcher agents read the full description of each shortlisted
   job, compare it with your resume and facts, and write a score from 0 to
   100 with a verdict (apply, apply with caveats, skip), the requirements you
   meet, the gaps, and the stated years. They judge duties as well as years:
   a posting that wants someone who already runs their own team or caseload
   is senior even if it says 2 years.
6. **Add.** Jobs at or above `targets.min_score` become tracker rows with a
   folder each under `workspace/applications/pending/<Country>/`. Folders move to
   `done/`, `closed/` or `skipped/` as the job moves on.
7. **Discovery** (standard and deep). A researcher searches the web for your
   titles and places on applicant tracking systems (Greenhouse, Lever, Ashby,
   Workable, SmartRecruiters, Recruitee, Teamtailor, Pinpoint, Workday) and on
   employers' careers pages. `./jk discover` checks the links, calling only
   those systems' own addresses, runs the boards through the same filters,
   and adds boards with a matching job to your watchlist so later sweeps
   read them for free.
8. **Job-alert emails** (any depth, if you turned them on). Alerts from boards
   no script may read (LinkedIn, Indeed, national boards) are read through a
   Gmail connector, read-only and without opening their links. Each listing's
   company and role are looked up on the employer's own board or site.
9. **Boards, LinkedIn, recheck** (standard and deep). Agents search the
   boards from your region and field packs; LinkedIn follows your chosen
   mode; postings that have closed are marked closed.

A link you paste is added with `./jk add` and scored the same way.

The queue puts jobs whose stated years fit your limit first, then jobs that
state none, then the rest. Inside each group, jobs closing within 7 days come
first (the closing date is read from the source or the ad's own words), then
the best scores. A job whose closing date has passed leaves the queue. An ad
that repeats another employer's ad word for word (an agency or a sister brand
reposting it) is flagged "same text as" the other job, for you to decide.

## Applying

### Starting a run

`/apply` asks how many applications, how many agents at once, and whether you
are at your desk. Then `./jk run start` records the run. Your answer is the
permission to submit during this run, which lasts up to 24 hours. Without an
active run, the gate blocks every submit.

### One lane

A lane is one job moving through these steps. Up to your chosen number of
agents run at once, and no two lanes ever share an employer or a login portal
(`./jk run next` makes sure of that).

| # | Step | Who |
|---|---|---|
| 1 | Claim the next job from the ranked queue | `./jk run next` |
| 2 | Screen: duplicate, same text as another employer's ad, employer and group caps, years, eligibility, place, closing date, score, portal | `./jk screen` |
| 3 | Check the posting is live; score it if it has no score | researcher |
| 4 | List the form's questions without a browser (Greenhouse, Ashby and Lever) | `./jk questions` |
| 5 | Fit analysis, resume spec, letter, statement if asked, free-text answers; build and writing check | doc-writer, following /tailor |
| 6 | Claims audit, quality scores, answer vet; verdicts recorded | doc-reviewer, a fresh one each round |
| 7 | Fill the form in its own tab, write `form_dump.json`, run the precheck | form-filler |
| 8 | Compare the live page and the dump with your files; verdict recorded | form-vetter, a fresh one each round |
| 9 | May this job be submitted? | `./jk gate` |
| 10 | Submit once, record the confirmation, close the tab | main session |

Steps 3 to 6 need no browser, so they can run ahead for several jobs while
forms are being filled.

```mermaid
sequenceDiagram
    autonumber
    participant M as Main session
    participant J as jk scripts
    participant R as Researcher
    participant W as Writer
    participant D as Reviewer
    participant F as Filler
    participant V as Vetter
    M->>J: run next (claim one job)
    M->>J: screen the job
    M->>R: live check, score if missing
    R-->>M: live or closed, verdict
    M->>W: write the documents
    W->>J: build and check-writing
    W-->>M: DOCS ok or FAIL
    M->>D: review documents and answers
    D->>J: record docs and answers verdicts
    D-->>M: PASS or FIX
    Note over M,W: FIX goes back to the writer, at most 2 rounds
    M->>F: fill the form in a new tab
    F->>J: precheck the filled form
    F-->>M: FILLED, plus any questions
    Note over M: At the desk you answer questions here
    M->>V: vet every field against your files
    V->>J: record the form verdict
    V-->>M: PASS or FIX
    M->>J: gate
    alt gate allows
        M->>J: record submit-start
        M->>M: click Submit once in that tab
        M->>J: record submitted with the confirmation
    else gate asks
        M-->>M: ask you, or leave the job ready
    else gate blocks
        M->>J: record flagged with the reason
    end
```

Writer is the doc-writer agent, Reviewer the doc-reviewer, Filler the
form-filler and Vetter the form-vetter. The same diagram is in
[diagrams/apply-lane.mmd](diagrams/apply-lane.mmd).

### Rounds and limits

- A failed document review goes back to the doc-writer with the reviewer's
  notes. A new reviewer checks the rewrite. After 2 rounds the job is
  flagged.
- A failed form vet goes back to the same form-filler, which still holds the
  tab. A new vetter checks again. After 2 rounds the job is flagged.
- The doc-writer fixes build and writing failures itself, at most 2 rounds.

### Questions an agent cannot answer

Agents cannot ask you anything. When a form needs something that is not in
your files, the agent leaves the field empty and reports one of:

- `NEEDS-ANSWER`: a fact or form answer that is missing.
- `NEEDS-TEXT`: a free-text question with no draft. The doc-writer drafts it,
  a new reviewer vets it, then the form-filler pastes it.
- `ASK-BOX`: an arbitration, waiver, background-check, signature or fee box,
  or an NDA your settings do not cover. Never ticked by an agent.
- `PORTAL`: a sign-in wall, CAPTCHA, account form or other blocker, saved to
  `workspace/portals.yaml` so it is planned for next time.

At the desk, the main session collects the open questions from every lane and
asks them together, saves each answer to the right file so it is never asked
again, and sends it to the waiting agent. For an arbitration, waiver, NDA or
background-check box you approve, the main session ticks it itself and
records your approval; signatures and fees you complete in the tab yourself.
Away, the job is flagged with the exact question and the run moves on.

### The gate and the click

`./jk gate` answers:

- **allow** (exit 0): submit.
- **ask** (exit 4): your yes is needed, for example in `ask` mode, for a
  required box only you can decide, or for a required consent box when
  `forms.legal_boxes` is `ask`. At the desk Claude shows why and submits only
  after you say yes. Away, the job is left `ready` with its tab open.
- **block** (exit 1): something failed. Claude fixes it if the fix is an
  earlier step (a stale review, a missing file), otherwise the job is flagged.

To submit, `./jk record submit-start` runs the gate again and marks the job
`submitting`. The main session checks the tab is the right page, finds the
final button (multi-step forms often say "Submit" on steps that only move
forward), clicks once, and reads the page for a confirmation. With a
confirmation, the job becomes `applied`, the confirmation is appended to the
job's `submission.md`, and the tab is closed. With an error or no clear
confirmation, it does not click again: the job is flagged and you are told
to check your email or the portal.

### Browser lanes

Several forms in one browser at once is not guaranteed by the Chrome
extension. The apply skill:

- gives each job its own tab and has each agent act on its tab by id;
- uses as many browser lanes as the number of agents you chose, up to 10;
- drops to 1 browser lane for the rest of the run if any action lands in the
  wrong tab or fails;
- never opens two tabs on a portal marked `serial` or `serial_by_host`.

Document work (steps 3 to 6) stays fully parallel.

### Ending a run

The run stops when its count is submitted or the queue is empty. A flagged job
is replaced by the next one. `./jk run end` releases any open claims, and
`./jk dashboard` updates the dashboard. If a usage limit or a long
conversation interrupts the run, nothing is lost: `./jk run status` shows
where every lane is.

## Job statuses

| Status | Meaning |
|---|---|
| `backlog` | Waiting to be worked on |
| `claimed` | A lane is working on it |
| `ready` | Prepared and waiting for you (a yes, a sign-in, or your own submit) |
| `submitting` | Submit was started; never retried automatically |
| `applied` | Submitted, with proof in `submission.md` |
| `interviewing`, `offer`, `rejected`, `withdrawn` | Outcomes, recorded by /track |
| `flagged` | Stopped with a reason code and the exact question or blocker |
| `parked` | Waiting for something outside the run (for example a LinkedIn-only job not yet found on the employer's site) |
| `skipped` | Not a fit, with a reason code |
| `closed` | The posting is gone |

## After applying

The `/track` skill records replies and outcomes, keeps the next action and
due date for each job, and builds the dashboard. `./jk sources` shows which
sources led to applications and interviews, which is the feedback you use to
keep or drop sources in `/find-jobs`. Corrections you give at any time are
saved to `config.yaml`, `rules.md`, `facts.md` or `answers.yaml`, so the next
search and the next form use them.
