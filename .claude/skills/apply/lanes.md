# Lanes: what each agent gets and returns

Each agent starts fresh and knows only its prompt and its own instructions in
`.claude/agents/`. Keep prompts short: give the job id, the folder path and
anything the agent cannot read from files. Never paste documents into a prompt.

Every report ends with one status line. The main session reads that line and
any `NEEDS-ANSWER`, `NEEDS-TEXT`, `ASK-BOX`, `PORTAL` or `FLAG` lines above it,
nothing else.

## researcher (step 3)

Prompt:

```
Job ID: J0042
Folder: workspace/applications/pending/UK/J0042_Acme_Analyst
Task: live check. Score it too if score.json is missing.
```

Report: `J0042 | live|closed|unknown | score 72 apply|caveats|skip | note`

- `closed`: `./jk record J0042 closed --reason "<what the page said>"`.
- `unknown` (the page needs a browser): carry on; the form-filler will see.
- verdict `skip`: `./jk record J0042 skipped --code <reason_code> --reason "<why>"`.

## doc-writer (step 5)

Prompt:

```
Job ID: J0042
Folder: workspace/applications/pending/UK/J0042_Acme_Analyst
Task: full documents. Follow the tailor skill.
Free-text questions: see form_questions.json (or: none known yet).
```

For a later `NEEDS-TEXT`, send to the same doc-writer if it is still
available, otherwise start a new one:

```
Job ID: J0042  Folder: ...
Task: answers only. Add these questions to answers_draft.md:
## Q: <exact question>  Limit: <n> characters
```

For a rewrite after a failed review:

```
Task: rewrite. Fix everything in the latest failing entries of reviews.json. Rebuild and re-check.
```

Report: `J0042 | DOCS ok|FAIL | verdict apply|caveats|skip | resume Np letter Np | answers N (K need input) | note`

- `verdict skip`: `./jk record J0042 skipped --code <code> --reason "<why>"`.
- `DOCS FAIL` (page limit or check still failing after its own rounds): flag with the note.

## doc-reviewer (step 6)

Always a new agent, never the doc-writer, never a reviewer from an earlier round.

```
Job ID: J0042
Folder: workspace/applications/pending/UK/J0042_Acme_Analyst
Task: review documents and answers. Round 1 of 2.
```

Report: `J0042 | DOCS PASS|FIX (a b c d e) | ANSWERS STRONG|WEAK|none | claims clean|N unsourced`

- Both pass: go to the form step.
- FIX or WEAK in round 1: send the doc-writer the rewrite prompt, then a new reviewer for round 2.
- Still failing in round 2: `./jk record J0042 flagged --code other --reason "review: <short>"`.
  Unsourced claims the user could confirm become `NEEDS-ANSWER` questions at the desk.

## form-filler (step 7)

```
Job ID: J0042
Folder: workspace/applications/pending/UK/J0042_Acme_Analyst
Apply URL: <from jd.md front matter>
Desk: desk|away
Playbook: docs/playbooks/<name>.md (from workspace/portals.yaml or packs/portals.yaml; generic if none)
Session: about N minutes (only when the claim shows session_minutes)
```

Report: zero or more question lines, then
`J0042 | FILLED|FLAG|BLOCKED | tab <id> | fields N, required empty N | precheck pass|fail | note`

- `FILLED`, no question lines: start the vetter.
- `FILLED` with `NEEDS-ANSWER`, `NEEDS-TEXT` or `ASK-BOX` lines: handle them as in
  SKILL.md section 3, send answers to the same form-filler with SendMessage,
  then start the vetter.
- `FLAG` or `BLOCKED`: record the flag with its code, add a `PORTAL` entry if
  given, close the tab unless the user is at the desk and can help now.

## form-vetter (step 8)

A new agent every round.

```
Job ID: J0042
Folder: workspace/applications/pending/UK/J0042_Acme_Analyst
Tab: <id from the form-filler>
Task: vet the filled form. Round 1 of 2.
```

Report: `J0042 | FORM PASS|FIX | issues N | note`

- `PASS`: run `./jk gate J0042` (submit mode `never`: `./jk record J0042 ready` instead).
- `FIX`: send the form-filler `Fix the issues in the latest form review in reviews.json, update form_dump.json, run precheck.`
  Then a new vetter.

## Status lines from the main session's own steps

- `./jk screen` exit 4: the reason names the question. At the desk ask it, save
  the answer, run `screen` again. Away: flag. `same_text` (the ad repeats
  another employer's ad): if the user says it is the same posting,
  `record ID skipped --code duplicate`; if not, `./jk tracker set ID
  distinct_from=<the other id>`. `similar` (a reworded or re-levelled title
  of a job already applied to) is answered the same way. Only the user
  answers either; away, flag the job.
- `./jk questions` exit 4: nothing to do; the form-filler writes
  `form_questions.json` when it reads the form.
- `./jk build` exit 2: a config or spec problem. Read the message once; if the
  fix is in config, ask the user; otherwise send it to the doc-writer.

## Usage limit

When an agent's report or a tool says a usage limit is reached and when it
resets, start no new work, then:

1. `./jk run pause --until <reset time>` notes every lane: status, portal,
   filled form, and any submit whose result is unknown. Exit 1 means the
   run already waited once, or the reset is too far away: do not wait,
   leave the tabs, `./jk run end` and report.
2. Wait once for the time it prints: one background `sleep <seconds>`,
   nothing else meanwhile. If the session itself stopped, continue from
   here when it comes back.
3. `./jk run resume`. A job that was `submitting` is now flagged "submit
   unconfirmed". Never click its Submit again; its receipt email or the
   user settles it.
4. Re-check the signed-in tabs it lists (`tabs_context_mcp`): still signed
   in, form values still there. A portal session that ran out means a new
   sign-in (desk) and a fresh fill, or a flag (away).
5. Carry on from the step each job reached (`./jk run status`).

## Form agents' report lines

- `PRECHECK-DISAGREE: <label> | <why>` (form-filler): precheck rejects an
  answer the filler believes is right. Check the label on the page. If the
  answer is right and the checker is wrong, tell the user and treat it as a
  bug in `./jk precheck` (fix the checker, never the dump). If the answer is
  wrong, send the fix to the form-filler.
- `UNREADABLE: <fields>` (form-vetter): fields it could not read back. Read
  only those yourself on the tab (`find` or a narrow `get_page_text`). If all
  match the dump, start a fresh vetter; if any still cannot be read, the form
  is not vetted (desk: ask; away: flag).
