---
name: setup
description: Set up Job Apply Turbo for a new user, or change part of their setup, through an adaptive interview. Reads their CV and documents, proposes answers, asks, follows up, saves every answer to the workspace, scouts job sources with parallel agents, and ends with a test sweep and a practice application. Resumable. Use when the user runs /setup or /setup <stage>, says "set me up", "change my targets", "update my profile", or when ./jk setup-check fails.
---

# Setup

The goal: a person who has never used this project finishes a one-time setup
in about 40 minutes, then only searches and applies. That means about 40
required questions in about 20 interactions: Claude reads the CV and the
region and field packs, proposes, and the user confirms in batches. Setup
ends only when `./jk setup-check` exits 0.

Detail for each stage lives next to this file:

| File | Stages |
|---|---|
| `start.md` | start: data notice, install, browser, permission rules |
| `profile.md` | documents, tracks, stories, skills |
| `targets.md` | targets, eligibility |
| `stages-money-and-forms.md` | forms, essays, salary |
| `sources-and-runs.md` | history, portals, sources, run, proof |
| `scouting.md` | the scout team inside the sources stage |

Read the file for a stage when you reach it, not before.

## Where you are

```
./jk setup-questions --pending        # what is left, by stage
./jk setup-questions --stage targets  # one stage, answered ones marked [x]
./jk setup-check
```

`setup-check` exits 0 when setup is complete, or 1 with a list of what is
missing.

- No `workspace/`: start at `start`.
- `/setup` with no argument: resume at the first stage that still has open
  questions. Say in one line what is already done.
- `/setup <stage>`: re-run that stage. Show the current saved answers first,
  ask what to change, and keep everything else.

Question ids, the save target and the `ask_if` conditions come from
`packs/setup/questions.yaml`, plus `setup_questions` in the region packs of
target countries and the field packs in `targets.fields`. The command already
filters to the questions that apply; never ask one it does not list.

## The loop, for every batch

Questions carry a `batch` (shown as `{name}` in `./jk setup-questions`). All
open questions of one batch are one interaction: one message or one
AskUserQuestion call, never a list asked one by one. Optional questions in a
batch are shown in it with their default ("I will also use: minimum score 60,
up to 2 roles per employer; change any?") and need no separate answer.

1. **Read what is known.** `./jk setup-questions --stage <id> --json`, then the
   workspace files the stage saves to, and `./jk cv-text` output for the
   uploads. Never ask for something a file already answers; confirm it instead.
2. **Propose.** Every question starts with your best answer drawn from their
   documents, earlier answers, and the region and field packs ("Your CV shows
   four years at two employers, so I would skip postings asking for more than
   5 years. Right?"). Show the whole batch as one numbered list of proposals
   and ask for corrections. A blank question is only for things no document
   can know (declarations, demographics, dealbreakers), and even then give
   examples.
3. **Ask.** Use AskUserQuestion for choices: up to 4 questions per call, 2 to 4
   options each, recommended option first and marked "(recommended)". The tool
   always lets them type something else. Use plain chat for long answers
   (stories, work history corrections, essays). Declarations and diversity
   questions get no recommended option and no pre-selected answer.
4. **Follow up.** Use the question's `follow_up`, and add your own when an
   answer is vague, surprising or contradicts a document ("You said no shift
   work, but your last two jobs were rostered. Nights only, or all shifts?").
   Stop when the answer is specific enough to act on without the user.
5. **Confirm and save.** Read the answer back in one or two lines, write it
   where `save` says (below), then run `./jk setup-answer <id>`. If it exits 2,
   config.yaml no longer validates: fix your edit, then run it again.
6. **Next.** When the command prints "stage <id> complete", run
   `./jk setup-check --stage <id>` and fix any file problem it lists before
   moving on.

"None", "nothing" or "no" is an answer, not a skip: save it where `save`
says (an empty list, "No" in answers.yaml) and run
`./jk setup-answer <id> --value none`. Only when the user declines to answer
at all, record `./jk setup-answer <id> --skip "<their reason>"` and move on.
Do not argue. If they stop halfway, everything saved so far stays; `/setup`
resumes.

## Saving answers

| `save` | Where and how |
|---|---|
| `config:<path>` | Edit `workspace/config.yaml` with the Edit tool so comments survive. Quote country codes ("GB", "NO") and the word "off". Several paths are separated by commas. |
| `facts` | `workspace/facts.md`, one line per fact under the right heading, tagged `[resume]`, `[letter]` or `[form]`, dated `(YYYY-MM-DD)`. Never-claim items under "Never claim". |
| `resume` | `workspace/resume.yaml` in the contract shape (docs/contracts.md). Ids unique. Then `./jk resume-check`. |
| `stories` | `workspace/stories.md`, one block per story in the template's format. |
| `answers:questions.<id>` | `workspace/answers.yaml` `questions:` entry with `id`, `patterns` (phrases a form might use), `answer`, `approved: <date>`. |
| `answers:essays.<type>` | `answers.yaml` `essays:` entry with `id`, `type`, `answer`, `approved: <date>`, only after the user approved the final text. |
| `rules` | `workspace/rules.md`, one rule per topic under Writing, Targeting or Forms and submitting. Replace, do not add a second rule on the same topic. |
| `portals` | `workspace/portals.yaml` in the shape of `packs/portals.yaml`. |
| `watchlist` | `./jk probe NAME --add` after the user picks the right board. |
| `secrets` | Never written by you. The user edits `workspace/secrets.env` themselves. |
| `setup` | Nothing to write; the step itself is the answer. |

Use `--value` only for short answers saved nowhere else that a later `ask_if`
needs (`./jk setup-answer history.import --value none`).

## Honesty rules for the interview

These come from the project's rules nothing can loosen (CLAUDE.md) and apply
to every stage:

- Every fact written comes from their documents or from them in this chat.
  Never round up, merge two jobs, upgrade a title or guess a date or number.
  When a document and the user disagree, ask which is right.
- A CV line without an outcome gets "what changed because of this?" before it
  becomes a story. If nothing measurable changed, write what did change in
  words; never invent a figure.
- Never ask the user to type passwords, government ID numbers, bank or card
  details, or API keys into chat. Keys go into `workspace/secrets.env` by
  their own hand.
- Legal declarations (non-compete, relatives, government role, convictions,
  disciplinary) and demographic answers are never defaulted or assumed.
  Record each only after the user answered it; `setup-answer
  forms.declarations` refuses until answers.yaml holds all five. Until a
  demographic answer exists, every diversity field on a form goes to them.
  Ask once, neutrally, accept the answer, never push.
- "Have you used our product?" is answered from the products they listed
  (`forms.products`), truthfully, never a blanket yes.
- Drafted essays are drafts until the user approves the wording. Run
  `./jk check-writing <file> --kind answers` (or the /writing-check skill) on
  every draft before showing it.
- Confidential material: if the user says something is under NDA or internal,
  add it to `guard.confidential` at once and do not repeat it in files.

## Agents

- Scouts: see `scouting.md`. At most `run.parallel` at once, never more than 10,
  all started in one message so they run in parallel.
- A researcher agent may research salary figures (`stages-money-and-forms.md`).
- Subagents cannot ask the user anything. Every question goes through you.
- Keep agent reports short; read their conclusions, not page dumps.

## Finishing

1. `./jk setup-check`. Fix everything it lists, or ask the user.
2. Summarise in a short table: tracks and titles, places, submit mode,
   parallel agents, sources chosen, what was skipped and why.
3. **Go deeper now or later.** List the open optional questions in one short
   message, grouped (more stories, more essays and behavioural answers,
   referees, products you use, portals, priorities, watchlist). Ask "now,
   or later?" with AskUserQuestion. Later is fine: `/setup <stage>` picks any
   of them up, and essays and behavioural answers are drafted the first time
   a form or interview needs them (then approved and saved to answers.yaml).
4. Tell them what to type next: /find-jobs to search, /apply to apply, /setup
   <stage> to change anything later, and that corrections they give at any
   time are saved to the right file (CLAUDE.md, "Capturing corrections").

## Stage order

start, documents, tracks, stories, skills, targets, eligibility, forms,
essays, salary, history, portals, sources, run, proof.

The field is confirmed in the documents stage, right after the CV is read,
so field questions (a nurse's registration, a developer's stack) come up in
the stage they belong to and never reopen a finished one. Targets come after
the profile on purpose: titles and years are proposed from the CV. The
parallel-agents setting is asked at the start of the sources stage, before
the scouts are started. If the user wants to start with targets, that is
fine; come back to the skipped stages before `proof`.

The 20 interactions, for a typical user: welcome; uploads; profile (identity,
field, document format, education, languages, years); facts; tracks; stories;
skills; where and what; filters; availability; declarations and consents;
two essays; pay; history and Gmail; parallel agents; scouting; job alerts;
run settings; first sweep; practice application.
