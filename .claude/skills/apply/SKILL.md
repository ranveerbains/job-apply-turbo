---
name: apply
description: Work through the job backlog end to end. For each job, screen it, check the posting is live, tailor the resume and letter, review them, fill the application form in the browser, vet the form and submit it when ./jk gate allows. Runs several jobs at once with background agents and keeps going until the requested number is submitted or the queue is empty. Use when the user says "apply", "send applications", "work the backlog", "apply to <company>", or setup asks for a practice run.
---

# Apply

The main session is an orchestrator. It runs `./jk` commands, starts agents,
reads their one-line reports, asks the user questions and clicks Submit. It
never fills forms and never reads page dumps or whole documents.

Read first: `workspace/rules.md`, `workspace/config.yaml` (`run`, `forms`,
`salary`), and in this folder `lanes.md` (what each agent gets and returns)
and `browser.md` (tabs, the submit click, parallel safety).

## 1. Start the run

Ask once with a single AskUserQuestion call holding three questions:

1. How many applications? Options: `run.default_count`, two other sensible numbers.
2. How many agents at once (1 to 10)? Options: `run.parallel` first, then 1 and one more.
3. Are you at your desk or away? `desk` (I can ask you things and you can sign in to portals) or `away` (flag anything that needs you and move on).

This answer is the user's permission to submit during this run. `run.submit`
in config still applies: `auto` submits when the gate allows, `ask` asks
before each submit, `never` stops at `ready`.

Then:

```
./jk run start --count N --parallel P --desk desk|away
./jk reroute --all
./jk queue --desk desk|away --top 20
```

`reroute` looks for a sign-in-free copy of every job whose portal needs an
account (a guest-apply board of the same employer, or an ATS link in the
ad), and moves the apply link only when the employer, title and place
clearly match. Jobs it cannot move stay as they are and wait for the desk.

If `run.browser` is `none`, say that documents will be prepared and nothing
will be submitted. If the browser is needed, load the Chrome tools (see
`browser.md`). If they are not connected, tell the user to run /chrome, and
carry on preparing documents meanwhile.

If the queue is empty or shorter than N: at the desk, offer /find-jobs; away,
run `./jk sweep --depth quick` once, score and add as in /find-jobs, then
continue. Do this at most once per run.

## 2. Lanes

A lane is one job moving through the steps below. Run up to P lanes at once.
P counts agents running at the same time, never more. Start each agent in the
background and handle its report when it arrives, then start the next step or
the next job. Claim jobs with `./jk run next` (add `--n K` to claim K at
once); it never gives two lanes the same company or login portal.

| # | Step | Who | Next |
|---|---|---|---|
| 1 | `./jk run next` | main | job id, or nothing left |
| 2 | `./jk screen ID` | main | 0 go on; 1 `record ID skipped --code <code> --reason "<check>"` (code and check from the screen output); 4 ask (desk) or `record ID flagged --code <code> --reason "<question>"` (away). A portal ask: first `./jk reroute ID`, and if it switched, screen again |
| 3 | live check, score if `score.json` is missing | researcher | closed: `record ID closed`; verdict skip: `record ID skipped` |
| 4 | `./jk questions ID` | main | 0 writes `form_questions.json`; 4 the form-filler lists the questions later |
| 4b | `./jk questions ID --missing`, only when the claim shows `session_minutes` | main | 0 go on; 4 ask the `NEEDS-ANSWER` lines now (desk) and save them, or `record ID flagged --code missing_answer` (away). The form opens only when nothing is left to ask |
| 5 | analysis, documents, `answers_draft.md`, `build`, `check-writing` | doc-writer | Skip verdict: `record ID skipped`; FAIL: flag |
| 6 | claims audit, quality scores, answers vet, `review --kind docs` and `--kind answers` | doc-reviewer (fresh) | FIX: back to doc-writer, at most 2 rewrite rounds, then flag |
| 7 | fill the form in its own tab, write `form_dump.json`, `precheck` | form-filler | asks and missing answers: section 3 |
| 8 | check the form against facts, config and the live page, `review --kind form` | form-vetter (fresh) | FIX: form-filler fixes, new vetter, at most 2 rounds, then flag |
| 9 | `./jk gate ID` | main | 0 submit; 4 ask or leave `ready`; 1 fix or flag. Submit mode `never`: no gate, `record ID ready` |
| 10 | submit, record, close the tab | main | `browser.md` |

Steps 3 to 6 need no browser and can run ahead for several jobs. Steps 7 and 8
use the browser (see the browser lane limit below).

Exact agent prompts and report formats are in `lanes.md`.

## 3. Questions, asks and missing answers

Agents cannot ask the user. They end their report with lines like:

- `NEEDS-ANSWER: <exact question> | <options or format> | <save to>`: a fact or answer that is not in the workspace.
- `NEEDS-TEXT: <exact question> | limit <n>`: a free-text question with no draft.
- `ASK-BOX: <kind> | <exact label>`: an arbitration, waiver, background-check, signature or fee box, or an NDA box that `forms.nda_boxes` does not cover.
- `PORTAL: <host> | <status> | <note>`: a portal blocker or quirk.
- `CAP: <employer> | <the portal's words>`: the portal states an application limit.
- `FLAG <reason_code>` in the status line: the job cannot go on. Record it
  with `./jk record ID flagged --code <reason_code> --reason "<note>"`.

What to do:

- **At the desk**: collect the open questions of every lane and ask them
  together in one AskUserQuestion (up to four per call), not one by one. Save
  each answer before using it: facts to `facts.md` (dated, tagged), form
  answers to `answers.yaml` with a `patterns` list so the same question is
  never asked again, preferences to `rules.md`, filters to `config.yaml`.
  Then send the answer to the waiting agent with SendMessage.
- **Away**: `./jk record ID flagged --code missing_answer --reason "<exact question>"`,
  close the tab, release the claim and start the next job.
- `NEEDS-TEXT`: the doc-writer drafts it into `answers_draft.md`, a new
  doc-reviewer vets the answers, then SendMessage the same form-filler (it
  still holds the tab) to paste it.
- `ASK-BOX`: never ticked by an agent. At the desk, show the exact label and
  ask. Arbitration, waiver, NDA, background-check and marketing boxes: if the user says
  yes for this job, the main session ticks the box on the page itself and sets
  `approved_by_user: true` for it in `form_dump.json`. Signature and fee items
  the user completes in the tab themselves. Away: flag with code `legal`.
  Resolve every ask before the vetter runs, so its review covers the final form.
  A declaration that AI was not used must be true. Leave it, keep the tab open
  and let the user tick it. Only if the user has typed every text it covers
  themselves (paste it unchanged) and confirms that for this job, tick it and
  set `approved_by_user: true`. Never tick it over text you drafted. Away: flag
  with code `legal`.
- `PORTAL`: add or update the entry in `workspace/portals.yaml` (`match`,
  `status`, `account`, `playbook`, `note`). One entry per host.
- `CAP`: save it and tell the user: one employer in `targets.company_cap.overrides`
  (`{roles, days}`); a shared or "one at a time" limit in `targets.employer_groups`.
- Salary: the form-filler enters what `./jk salary ID` gives (`forms.md`).
  Exit 4 (no market, no row that fits, an unrecorded company type, a band
  under the floor) is a `NEEDS-ANSWER`. Name any company type an agent
  recorded in the report.

## 4. Submitting

Only the main session submits, only for gate 0 (or gate 4 after the user said
yes in chat), and only once per job:

1. `./jk record ID submit-start` (add `--user-approved` after a yes for gate 4).
2. Click Submit once on that job's tab, as in `browser.md`.
3. Read the confirmation. Then `./jk record ID submitted --confirmation "<text>"`.
4. Close that tab.

If anything is unclear after the click (no confirmation, an error, a new
page), do not click again. `./jk record ID flagged --reason "<what you saw>"`,
leave the tab open and tell the user. A job in `submitting` is never retried.
If Claude or the browser declines the Submit click (so the click certainly did
not happen), run `./jk record ID ready --not-clicked` (the row is `submitting`
after `submit-start`), leave the tab open and tell the user. If you are not
sure whether the click happened, `./jk record ID flagged --reason "submit
unconfirmed"` instead. Never work around a declined click.

Gate results:

- `0`: submit.
- `4`: at the desk, show the job and why the gate asks, and submit only after
  a yes. Away: `./jk record ID ready`, leave the tab open for the user.
- `1`: read the reason. Fix it if the fix is a step above (stale review,
  missing file), otherwise `./jk record ID flagged`. A review also goes stale
  when a fact, resume line, story or saved answer it saw was removed or
  changed (added ones never count): rebuild if a document used it, then review again.

With `run.submit: never`, do not run the gate (it always blocks in that
mode): once the form vetter passes, `./jk record ID ready` and leave the tab
open. When the user later says they submitted it,
`./jk record ID submitted-by-user`.

## 5. Keep going

- A lane ends with a `record` event. `submitted`, `flagged`, `skipped` and
  `closed` free the claim themselves. A `ready` job keeps its claim but no
  longer takes a lane; in `ask` and `never` modes it counts as one of the
  run's applications, in `auto` mode only submitted jobs count. Then claim
  the next job with `./jk run next`.
- `./jk run release ID` is only for a lane you abandon without recording an
  event (for example a crashed agent). It puts a `claimed` job back in the
  backlog and leaves a `ready` job alone.
- Stop when `run next` claims nothing: it says whether the count is used up
  (auto: submitted jobs; ask and never: submitted plus ready) or the queue is
  empty. A flagged, skipped or closed job is replaced by the next one.
- One blocked job never stops the run. If the browser fails three times in a
  row across lanes, stop browser work, finish documents, and tell the user.
- If the context gets long or is compacted, `./jk run status` and
  `./jk tracker list --status claimed,ready` show where every lane is.
- A usage limit (an agent or tool says the limit is reached and when it
  resets): follow "Usage limit" in `lanes.md`. Wait once; never retry a
  submit whose result is unknown.

## 6. Finish

```
./jk run end
./jk dashboard
```

Report in a few lines: submitted (company, role, link); ready and waiting for
the user (tab open); flagged with the exact question or blocker; closed and
skipped counts with reasons; jobs left in the queue, naming those closing
soon (`./jk queue --closing`). Then list any facts, answers, caps or portal
notes you saved during the run.

## Practice mode

Used by /setup, or when the user wants a dry run with no real employer:

```
./jk practice serve        (run in the background)
./jk practice seed --count 3
./jk run start --practice --count 3 --parallel 1 --desk desk
```

Run the same flow on the seeded jobs, including the submit click (the forms
are local). A practice run claims only practice jobs, so real backlog jobs are
never touched; end it with `./jk run end` before a real run. Then `./jk practice submissions` to show what arrived, and
`./jk practice clean`. Practice jobs never count against real employers.

## Run without a browser

With `run.browser: none`, run steps 1 to 6, then `./jk record ID ready` and
list the job folders with their PDFs so the user can apply by hand. `run
start` records such a run as submit mode `never`, so each ready job counts
towards the number the user asked for.
