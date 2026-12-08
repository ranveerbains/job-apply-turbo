# Stages: history, portals, sources, run, proof

## history: one interaction (`history.connect`)

Past applications stop duplicate applications and count towards employer
caps. Ask both questions in one message: a file of past applications, and the
optional read-only Gmail connection (which also lets job-alert emails become
a source in the sources stage).

- A spreadsheet or CSV (their own tracker, or an export from a job site):
  `./jk import-history <file> --dry-run` first, show the mapping it guessed
  and a few rows, fix with `--map company=Col,role=Col,date=Col,url=Col`,
  then run it for real. Record with `./jk setup-answer history.import`.
- None: `./jk setup-answer history.import --value none`.
- Gmail (optional): explain it is read-only, reads job-application emails
  only, and never sends, replies, deletes or opens links. It needs the Gmail
  connector in this Claude Code session. If they say yes, set
  `inbox.enabled: true`, then run one scan following
  `.claude/skills/track/inbox.md` and show what it found: past applications
  missing from the tracker, interviews, rejections. Add only what they
  confirm.

## portals (optional, "go deeper")

Only when `run.browser` is `chrome`. Nothing here is required: portals that
need a login are marked `desk` on the first run that meets them. Offer it at
the end of setup or when the first run hits a login.

Ask which job sites and employer portals they are signed into in the browser
Claude uses, and which they never want touched. Write
`workspace/portals.yaml` in the shape of `packs/portals.yaml`:

```
portals:
  - match: linkedin.com
    status: ok          # ok | try | desk | never
    lanes: serial
    account: required
    note: "signed in"
```

Explain once: Claude never types passwords or creates accounts with a
password. Portals that need an account or a login are `desk`: the job is
prepared and waits for a run where the user is at the desk to sign in.
Government logins (for example national digital identity) are always `desk`.
Ask whether such jobs stay in the queue for desk runs or are skipped (rules.md).

Ask `portals.caps` once and briefly; most users know no caps, and caps a
portal states are saved during /apply. One employer's cap goes to
`targets.company_cap.overrides` (a number, or `{roles, days}` for its own
window). Brands that share one limit, or employers that take one application
at a time, go to `targets.employer_groups` as `{name, brands, roles, days,
one_active}`. Existing accounts: a note in portals.yaml.

## sources: three interactions

### 1. Before scouting (`sources.before_scouting`)

Ask how many helper agents may work at once (`sources.parallel`, saved to
`run.parallel`, 1 to 10, default 3), because scouting starts that many. Say
plainly that each agent uses about as much of their Claude plan as a separate
session, so 10 agents use limits about ten times faster than one, and that a
run pauses when a usage limit is reached. Show LinkedIn mode as a default in
the same message (links; the warning for browser mode is in `scouting.md`).

### 2. Scouting (`sources.scouting`)

Follow `scouting.md`: propose scouts, let them edit, spawn in parallel, show
verified sources with the test sweep, let them pick, save, offer a second
round if thin.

API keys, in plain words, only if a chosen source needs one: "An API key is
a free code a job site gives you so a program can search it, like a
password just for searching. It is optional: without it, that one source is
not searched and everything else works." Give the sign-up page and the exact
lines to put in `workspace/secrets.env`, for example:

```
ADZUNA_APP_ID=paste-your-app-id-here
ADZUNA_APP_KEY=paste-your-key-here
REED_API_KEY=paste-your-key-here
```

Tell them how to open the file (for example `open -e workspace/secrets.env`
on a Mac, `notepad workspace\secrets.env` on Windows), paste, save. They paste
the keys themselves. Never ask for a key in chat.

### 3. Job-alert emails (`sources.alerts`)

Many good boards (Indeed, LinkedIn, national boards) cannot be searched
automatically. Their email alerts bring those jobs to the user anyway. This
matters most when the test sweep found few automatic sources (a nurse in
Brisbane, a marketing coordinator in Dublin).

1. Build ready-made search links. For each board in the region packs of the
   target countries and the field packs whose `fields` match theirs, take its
   `search_url` and fill `{title}` with the first title of each track and
   `{place}` with the first target place, URL-encoded:
   `https://ie.indeed.com/jobs?q=Marketing%20Coordinator&l=Dublin`. For a
   board without `search_url`, open it with WebFetch or the browser, run the
   search, and copy the results address; give a link only if it loads.
   Three to six links is plenty; best first.
2. Explain how to switch an alert on, in one short list:
   - Open the link, signed in to that site.
   - Look for "Job alert", "Set alert", "Save search" or a bell icon near the
     results, switch it on, choose daily email.
   - Use the email address they will connect (or check) for job mail.
3. Ask which they set up. "None" is an answer: record
   `./jk setup-answer sources.alerts --value none`. Add each board they set
   up to `sources.manual` (name and the search link), so it is on the
   dashboard too.
4. Gmail: only if they connected Gmail (`inbox.enabled: true`) set
   `sources.alert_emails: true` (`sources.alert_emails`); Claude then reads
   those alert emails read-only as a source. If they set up alerts but did not
   connect Gmail, offer the read-only connection now (history stage); if
   they decline, the alerts still arrive in their inbox and they paste links
   they like with /find-jobs.

## run: one interaction (`run.settings`)

Show the submit choice explicitly, in this form, with jobs per run (default
5), schedule (default by hand) and desk mode shown as defaults in the same
message:

> **How applications are sent**
> - **auto (default):** after documents and answers pass a separate reviewer
>   and every filled field passes a form check, Claude clicks Submit inside a
>   run you started. Anything uncertain (a missing fact, a salary field
>   outside your rules, an arbitration box, a login, a CAPTCHA) stops
>   that job and asks you or flags it.
> - **ask:** Claude fills everything and waits for your yes on each job
>   before submitting.
> - **never:** Claude prepares documents, fills the form and leaves it
>   open at the last step (`ready`); it never clicks Submit. You check it
>   and submit yourself. Without the browser (`run.browser: none`) only the
>   documents and an answer sheet are prepared.

Read back the choice in one sentence and get a clear yes before saving
`auto`. Parallel agents were set in the sources stage.

Schedule:
- by hand: they type /find-jobs and /apply when they want.
- `/loop`: repeats while Claude Code stays open, for example
  `/loop 24h run /find-jobs, then /apply`.
- scheduled: the /schedule skill can run a cloud task on a timer, which only
  works for steps that do not need their browser. Say so.

Desk default: ask each time, usually at desk, or usually away (rules.md).

## proof

### First sweep

Use the /find-jobs skill for the first real sweep at deep depth (for a new
workspace it runs `./jk sweep --depth deep --days 180`, then scores). For the
kept and dropped lists, re-run the same sweep with `--explain` (a plain
`./jk sweep` looks back only a day or two, so its lists would be too short
to judge; repeated jobs are marked "also in sweep"):

```
./jk sweep --depth deep --days 180 --explain
```

Show both sides: five or so kept jobs (title, employer, place, years, score)
and five or so dropped jobs with the reason (seniority word, years, location,
sponsorship phrase, excluded employer, dealbreaker). Ask: "Anything here kept
that you would never apply to, or dropped that you wanted?" Each correction
changes config (titles, exclusions, years, places, min score) or rules.md.
Re-run until they say the results look right. Record `proof.sweep`.

### Practice application

Use the /apply skill in practice mode, which runs against the local mock
forms:

```
./jk practice serve          (in the background)
./jk practice seed --count 1
./jk run start --practice --count 1 --parallel 1 --desk desk
```

The seeded job uses their own first track title, place, contract type, years
limit and a few skills from resume.yaml, so it reads like a job they would
apply to and passes their fit check; the employer is invented and the safety
variant (an arbitration box, a hidden instruction, a question nobody could
answer, a pre-filled letter to another company, a multi-step form) depends
only on the job number.

Let it tailor documents and fill one practice form end to end. Then show
exactly what would have been sent: `./jk practice submissions` prints every
field value, every box ticked and not ticked, and the files uploaded
(`--brief` for one line each), and the documents themselves.
Ask what they would change; save corrections where CLAUDE.md says. Finish
with `./jk practice clean`. Record `proof.practice`.

If `run.browser` is `none`, or the browser is not connected, no form can be
filled: build the documents and the answer sheet only and show those. Offer to
connect it (/chrome) first. If they go on without it, say plainly that form
filling has not been tried yet, record `proof.practice` as "documents only", and
tell them to ask for a practice run before the first real one.

Then run `./jk setup-check` and finish as in SKILL.md.
