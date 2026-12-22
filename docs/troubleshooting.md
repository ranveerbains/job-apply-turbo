# Troubleshooting

Most problems can be handed to Claude: describe what you see and ask it to
run `./jk doctor`. This page lists the common ones and what fixes them.

`./jk` exit codes, which Claude reads for you: 0 ok, 1 a check failed or the
job is blocked, 2 a usage or settings problem, 3 an environment problem
(Python or packages), 4 a person or the browser is needed.

## Install and settings

**"Python 3.12 or newer is required"** or `./jk doctor` reports an old
Python. Install Python 3.12 or newer from python.org or your system's package
manager, then ask Claude to run `./jk install` again.

**"X is not installed. Run ./jk install"** or **"installed but does not
load"**. The packages are missing or were built for another Python. Ask
Claude to run `./jk install` again.

**`./jk doctor` reports a config problem.** Usually a value that is not
allowed, or YAML reading a bare `NO` or `off` as false. Quote country codes
(`"NO"`) and `"off"`. Right after `./jk init` a config problem is expected:
the file is still empty and `/setup` fills it.

**"no workspace" or "tracker not found".** Run `/setup`; it creates the
workspace with `./jk init`, which never overwrites anything that exists.

**On Windows.** Use `jk.cmd` in place of `./jk`.

**"the tracker is open in Excel: close it first".** Close `tracker.xlsx` in
Excel or any other program, then try again. Look at the tracker in Excel
between runs, or use the dashboard.

**"timed out waiting for" a lock file.** Another `./jk` command is still
running, or one stopped halfway. Wait a minute and try again. If it keeps
happening with nothing else running, restart Claude Code.

## The browser

**Claude says the browser is not connected**, or a form-filler reports
`BLOCKED browser not connected`. Start Claude Code with `claude --chrome`, or
type `/chrome` in the session and connect the extension. Check that you are
signed in to the extension with the same Claude account and that your plan
includes Claude in Chrome. Document work carries on while the browser is
down.

**More than one browser is connected.** Claude picks one at the start of the
run and asks if it is unclear.

**Tabs from other jobs close, or text lands in the wrong form.** Keep one
blank tab open in the Chrome window; on some setups closing the last tab of a
group closes the group. When a lane reports the wrong tab, the run drops to
one browser lane for the rest of the run. Start the next run with fewer
agents if it keeps happening.

**Claude keeps asking permission for browser actions.** That is the default.
If you want unattended runs, add the browser rules that `/setup` showed you
with `/permissions`. Submitting is still controlled by your submit mode and
the gate.

**Claude or the browser declined to click Submit.** This can happen. The job
is left with its tab open and not retried. Submit it yourself, then tell
Claude ("I submitted J0042") so the tracker shows it as applied.

**A portal signs you out halfway.** Some portals end a session after 20 to 30
minutes. At the desk, answer the open questions first so the form can be
filled in one pass.

**Workable returns errors after a few applications.** Workable rate-limits
repeated requests from one network. Wait hours, not minutes.

## Searching

**"every source failed" (sweep exit 1).** Usually no internet connection, or
every source needs a key you have not added. Ask Claude to run `./jk doctor`
and `./jk sources --failing`.

**"no sources to sweep".** Your settings name no source yet. Run
`/setup sources`, or add `sources.industries`, `sources.boards`,
`sources.apis` or `sources.rss` (see [configuration.md](configuration.md)).

**"adzuna needs ADZUNA_APP_ID and ADZUNA_APP_KEY"** or **"reed needs
REED_API_KEY"**. Add the free keys to `workspace/secrets.env` yourself, or
turn that API off in config. Adzuna also needs a target location in one of
its supported countries.

**A source was "retired".** A company board returned "not found" three sweeps
in a row, usually because the employer moved to another system. Ask Claude
to probe the employer again (`./jk probe "<name>"`) and update the entry.

**Too few jobs.** Ask for a deep sweep. Ask Claude to show
`./jk sweep --explain`, which lists dropped jobs with the reason; a title
missing from your tracks, a years limit that is too tight or a missing place
are the usual causes. Run `/setup sources` for a second round of scouts aimed
at the gap. Some fields have few postings online; add the job sites you use to
`sources.agent_boards` so an agent searches them each sweep (or to
`sources.manual` if their terms forbid automated reading). The sweep output
lists every board that is not searched.

**Too many jobs that do not fit.** Add words to `targets.exclude_titles` or
`targets.seniority_exclude`, add dealbreakers, or raise `targets.min_score`.
Tell Claude what was wrong with a job and it saves the correction.

**A pasted link cannot be read.** The page needs a sign-in, is built by
scripts, or is on a site whose terms forbid automated reading (LinkedIn,
Indeed, SEEK and others). With the browser connected, Claude opens it in a
tab and reads the page; otherwise paste the job text into the chat.

**LinkedIn searches find nothing in a country.** That country has no
verified LinkedIn location id in its region pack, so the search uses a
free-text place, which LinkedIn handles poorly. The find-jobs report lists
these gaps.

## Documents

**Your CV cannot be read** (`./jk cv-text` exit 4). It is a scanned PDF with
no text. Upload a Word or text version, or paste the text.

**`./jk resume-check` flags numbers, employers or dates.** Each one must be
found in an upload or confirmed by you. Confirm or correct it, and it is
added to `facts.md`.

**The build fails.** The usual reasons: the resume is over the page limit
after every trim, a reworded line added a number, a skill has no source, or
the letter names the wrong company. The doc-writer fixes these through
`spec.json` and rebuilds; after 2 rounds the job is flagged with the reason.
Never edit the generated PDF or DOCX by hand; the next build overwrites it
and the gate would see changed files.

**Your name shows wrong characters in the PDF.** Set `documents.font_path`
to a `.ttf` font that has them.

**"no PDF converter found"** (`documents.resume: own_docx`, exit 3). Your own
Word design needs Microsoft Word or LibreOffice to become a PDF. Install
LibreOffice (free) or Word, then run `./jk doctor`; or switch to `tailored`
or `fixed`. If Word shows a dialog or asks for file access during a build,
answer it and build again.

**"your Word file cannot be tailored safely".** `./jk own-template map`
lists each reason: text boxes, newspaper columns, tracked changes, sections
side by side in table columns, or two entries in one table row. Fix those in
Word (Review > Accept all changes, move text out of text boxes) and map
again, or choose `tailored` or `fixed`.

**"changed since it was approved".** You edited your .docx or
`own_docx_map.yaml`. Run `./jk own-template check`, look at the preview, and
approve it again.

**`own-template check` fails on text you never changed.** The writing checks
read every word of your template, so a sentence-dash (" – ") or a never-claim
term in it would fail every build. Change it in your .docx and map again.

## Applying

**The gate blocks a job.** Ask Claude to show `./jk gate <ID>`; every reason
is listed. Common ones:

- "review is stale": a document or the form changed after it was reviewed,
  or a line of `facts.md`, `resume.yaml`, `stories.md` or `answers.yaml` that
  the review saw was removed or reworded (adding lines never does this). A
  fresh review fixes it; rebuild first if a document used what you took out.
- "no active run": start one with `/apply`.
- "the run's count is reached": start a new run.
- "company cap" or "duplicate": already applied there enough, or to this job.
  "group cap" or "one at a time": a limit in `targets.employer_groups`.
- "same text as ...": the ad repeats another employer's ad (an agency or a
  sister brand). Say whether it is the same job; Claude skips it or records
  that it is not.
- "precheck: ...": a filled field does not match your settings. The message
  names the field and the expected value.

**The same question keeps being asked.** Answers are matched to form
questions by the `patterns` in `answers.yaml`. Ask Claude to add the form's
wording as another pattern for that answer.

**A job is stuck in `submitting`.** Submit was started and the outcome was not
confirmed. It is never retried automatically. Check your email and the
portal. If it went through, tell Claude ("J0042 was submitted, confirmation
email received"). If the click certainly did not happen, Claude can return it
to `ready`.

**A run stopped at a usage limit, or the conversation got long.** Nothing is
lost. Ask Claude to carry on; it runs `./jk run status` to see where each lane
is.

**Jobs wait in `ready` after an away run.** These need you: a sign-in, a yes,
or a box only you can decide. Start a desk run (`/apply`, "I'm at my desk"),
or open the tabs left open and finish them yourself.

## Inbox

**"Check my email" does nothing.** `inbox.enabled` must be true in config, and
a Gmail connector must be connected in Claude Code. Without both, the track
skill says so and stops.

## Still stuck

Ask Claude to run `./jk doctor` and read the output to you, then describe what
you were doing. If you think you found a bug, see
[CONTRIBUTING.md](../CONTRIBUTING.md). Do not include anything from your
workspace in a public report.
