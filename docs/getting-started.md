# Getting started

This guide takes you from nothing to your first applications. You do not need
to be a developer. You type requests to Claude in plain words; Claude runs
the commands.

## 1. Before you start

You need:

- Claude Code installed, and a paid Claude plan.
- Google Chrome with the Claude in Chrome extension installed and signed in
  to the same Claude account. This is what fills application forms. Without
  it, Job Apply Turbo still finds jobs and prepares documents, and you submit by hand.
- Python 3.12 or newer. On macOS and Linux, type `python3 --version` in a
  terminal to check. On Windows, `python --version`. The Python that comes with
  macOS is too old; get a current one from python.org.

Have these ready, as files if you can:

- Your CV (PDF, DOCX, Markdown or plain text). A scanned PDF has no text to
  read, so bring a Word or text version if that is all you have.
- Optional: your LinkedIn profile saved as PDF, a recent cover letter or
  anything else you wrote yourself. These are what make your letters and answers
  sound like you, so add them if you possibly can.
- Optional: a spreadsheet or CSV of jobs you have already applied to, so
  nothing is applied to twice.
- An idea of the pay you want in each country you are targeting. Claude can
  research this with you if you are unsure.

## 2. Get the project and start Claude Code

```
git clone https://github.com/ranveerbains/job-apply-turbo.git
cd job-apply-turbo
claude --chrome
```

`claude --chrome` starts Claude Code with the browser extension connected. If
Claude Code is already running, type `/chrome` instead. Check that it shows as
connected.

## 3. Run /setup

Type `/setup`. Claude shows a short notice about how your data is handled
(see [safety-and-privacy.md](safety-and-privacy.md)) and asks whether to
continue. It then installs the Python packages into a `.venv` folder, creates
your `workspace/` folder and checks everything with `./jk doctor`.

Setup takes about 40 minutes and about 20 short exchanges. For almost every
question Claude proposes an answer from your documents and asks you to
confirm or correct it, several at a time: you mostly reply "yes" or "change
number 3 to ...". Choices come as buttons; longer answers you type in chat.
You can stop at any time and type `/setup` later to carry on.

| Stage | What happens | What you do |
|---|---|---|
| start | Data notice, install, browser check, optional permission rules | Read, confirm (1 exchange) |
| documents | You drop your CV into `workspace/uploads`. Claude reads it and proposes your details, your field, paper size, spelling, page limits, education, languages and years of experience in one list; then lists your work history and every number it found, with the source | Correct anything wrong (3 exchanges) |
| tracks | Proposes one to three resume versions ("tracks"), each with the job titles to search and a headline | Edit (1) |
| stories | Asks about three things you are proudest of: what you did, what changed | Tell the real story; results in words are fine (1, often with a follow-up) |
| skills | Proposes a level and years for each skill, and lists of things never to claim and anything confidential | Correct; "none" is a fine answer (1) |
| targets | Places, remote, moving, contract types; then seniority, years limit, dealbreakers, employers to avoid and kinds of employer, with defaults | Choose (2) |
| eligibility | Work rights per country, notice, start date, office days, travel, shifts | Answer (1) |
| forms | Declarations (tick any that apply, or "none of these"), privacy boxes, diversity questions | Answer; nothing here is ever assumed for you (1) |
| essays | Drafts "why this company" and "why you" in your voice | Edit until right; only approved text is saved (1) |
| salary | Expected figure and floor per country, optional research with sources, optional finer figures by role or employer | Decide (1) |
| history | Imports past applications; optional read-only Gmail connection | Give the file or say none (1) |
| sources | How many helper agents at once; scout agents find and check job boards; then ready-made searches to switch on job-alert emails | Pick sources, set up alerts (3) |
| run | Submit mode, with defaults for jobs per run and schedule | Choose (1) |
| proof | A first real sweep with kept and dropped examples, then a practice application on local forms | Say what looks wrong (2) |

At the end Claude lists the optional extras (more stories, more essays,
referees, portals you are signed into, employers to watch) and asks whether
to do them now or later. Later is fine: essays and interview answers are also
drafted the first time a form or interview needs them, and you approve them
then.

### The submit choice

In the run stage Claude shows the three submit modes and asks you to choose:

- **auto** (default): after the documents and answers pass a separate
  reviewer and every filled field passes a form check, Claude clicks Submit
  inside a run you started. Anything uncertain stops that job.
- **ask**: Claude fills everything and waits for your yes on each job.
- **never**: Claude prepares documents and answers and never submits; you
  apply.

You can change this later. See
[safety-and-privacy.md](safety-and-privacy.md#how-submitting-works).

### Agents at once

Asked in the sources stage, before the scout agents start. You choose 1 to
10, default 3. Each agent uses about as much of your Claude
plan as a separate session, so more agents finish faster but reach your
usage limits sooner.

### Permissions

Claude Code asks before it edits files, fetches pages or uses the browser.
It also asks before `./jk run start`, because your yes there is the
permission to submit, before any `--user-approved` submit, and before
`./jk add` or `./jk questions` with a link.
This is optional. The easiest way to get fewer prompts: when Claude asks to
edit a workspace file or read a web page, choose "Yes, and don't ask again".
Or add rules all at once: type `/permissions`, choose "Add a new rule" on
the Allow tab, paste one of these lines exactly, and save it to this
project:

```
Edit(./workspace/**)
Write(./workspace/**)
WebFetch
```

They allow editing and creating files inside `workspace/` only, and reading
public web pages. Setup shows the browser rules too, only for unattended
runs. Setup never changes your settings itself. Submitting stays controlled by your submit
mode and the gate whatever you allow here.

### API keys

An API key is a free code a job site gives you so a program can search it,
like a password just for searching. Keys are optional: without one, that
source is skipped and everything else works. Adzuna and Reed need one. Setup
tells you where to sign up and the key names. You put them in
`workspace/secrets.env` yourself, for example:

```
ADZUNA_APP_ID=your-id
ADZUNA_APP_KEY=your-key
REED_API_KEY=your-key
```

Never paste a key into the chat. The project's settings block Claude's
file-reading tool from opening this file; the scripts read it when they call
the API.

### Job-alert emails

Many good job sites cannot be searched by a program. In the sources stage
Claude gives you ready-made searches on them for your job titles and city
(for example Indeed and LinkedIn) and shows you how to switch on each site's
email alert. If you connect Gmail (read-only), Claude reads those alert emails
as a source; if not, the alerts still come to you and you can paste jobs you
like.

### When setup is done

Setup ends when `./jk setup-check` passes. Claude shows a summary: tracks and
titles, places, submit mode, agents at once, sources chosen, and anything
skipped.

## 4. Find jobs

Type `/find-jobs`, or say "run a deep sweep" for the first one. Claude runs
the scripted sweep, has researcher agents score the best candidates, and adds
the good ones to the tracker. The report splits new jobs into those that can
be applied to without you and those that need you (a sign-in or a question).

To see the backlog in order, ask "show the queue".

## 5. Apply

Type `/apply`. Claude asks three things at once:

1. How many applications this run.
2. How many agents at once.
3. Are you at your desk or away.

Your answer starts the run and is the permission to submit during it (for up
to 24 hours). At the desk, Claude collects questions from all lanes and asks
them together, and you can sign in to portals when asked. Away, anything that
needs you is flagged and the run moves on.

At the end you get a short report: submitted (with links), waiting for you
(tab left open), flagged (with the exact question or blocker), and what is
left in the queue.

## 6. Keep going

- Daily: `/find-jobs` then `/apply`. To repeat while Claude Code stays open,
  use `/loop`, for example `/loop 24h run /find-jobs, then /apply`.
- When an employer replies: tell Claude ("Acme rejected me", "I have an
  interview at Acme on Thursday"). The `/track` skill updates the tracker.
- To see progress: "show the dashboard".
- To change anything: `/setup <stage>`, for example `/setup salary`, or just
  say it ("never apply to agency roles"). Corrections are saved to the right
  file at once, and Claude says where.

## Try it without your own data

`examples/personas/` holds three invented people (a developer, a nurse and an
accountant) with finished setups. To look around with one of them, ask Claude
to set up a demo workspace from a persona. The practice forms in
`examples/practice_form/` let you run the whole apply flow against local
forms that send nothing anywhere.

## Windows

Use `jk.cmd` where this guide says `./jk`. Claude does this for you when it
runs the commands.
