---
name: tailor
description: Tailor application documents for one job - a fit verdict with a requirement table, a resume spec, a cover letter, a selection-criteria statement when the job asks for one, and drafts of free-text form answers - then render and check them. Use when the user asks for a tailored resume, cover letter, statement or fit check for a job, or when the doc-writer agent prepares a job in /apply.
---

# Tailor

Everything here works on one job folder,
`workspace/applications/<pending|done|closed|skipped>/<Country>/<ID>_<Company>_<Role>/` (`./jk tracker show ID` gives the path). If the job is not in the
tracker yet, add it first with `./jk add <URL>` (or `--jd-file`).

## Read first

- In the folder: `jd.md`, `score.json`, `form_questions.json` if present,
  and `reviews.json` if this is a rewrite.
- `workspace/facts.md`, `workspace/resume.yaml`, `workspace/stories.md`,
  `workspace/answers.yaml`, `workspace/rules.md`, and `config.yaml`
  (`documents`, `guard`, `tracks`).
- The standards: `docs/standards/resume.md`, `docs/standards/cover-letter.md`,
  `docs/standards/answers.md`. They win over anything here that seems to
  disagree.
- `workspace/writing_samples/`: read an `approved_*` letter first if there is
  one, otherwise one other sample. Match how they open, how long their
  sentences run and how formal they are. Take the facts from this job and
  never copy sentences from an earlier letter.

## The one rule

Every claim comes from `facts.md` or `resume.yaml`. Nothing is invented or
upgraded: no new numbers, titles, dates, tools or skills, and no stronger
verbs ("helped" never becomes "led"). Facts tagged `[form]` never appear in
documents. Nothing on `guard.never_claim` or `guard.confidential` appears
anywhere. If a skill the job wants seems likely but is not in the facts, do
not claim it: list it under "Ask the user" in `changes.md` as a question
("Have you used X? Where?"). A lower honest match beats a padded one.

## Steps

1. **Fit analysis** in the job folder's `fit.md`, using
   `fit-template.md` in this folder. The verdict is Apply, Apply with caveats, or Skip. Skip stops
   here: report it with a reason code.
2. **Resume spec** in `spec.json`, following `spec.md` in this folder.
   With `documents.resume: fixed`, skip the spec's resume parts; the user's own
   PDF is uploaded unchanged. With `own_docx`, the same spec is applied to the
   user's own Word file: only ids in `own_docx_map.yaml` exist, `rewrite`
   works on bullets, list items and one-paragraph text sections, `skills` only
   when the template has mapped skills lines, `chips` only when it has a
   mapped chip grid, and `headline`/`summary` only when it has those lines.
   Static parts cannot change. `./jk build` names any
   part of the spec the template cannot carry out.
3. **Cover letter** in `spec.json` `letter`, when `documents.cover_letter` is
   `always`, or `when_accepted` and the form or posting accepts one, or the
   posting requires one.
4. **Statement** in `spec.json` `statement`, only when the job asks for a
   response to selection criteria (common in public-sector, health and
   education jobs). One section per criterion, in the posting's order and
   wording, each answered with a specific example from `stories.md`: the
   situation in a sentence, what the user did, and the result.
5. **Free-text answers** in `answers_draft.md`, for every free-text question in
   `form_questions.json` or given by the caller, and no others. Never draft
   for a question you expect the form to ask, or for a detail the job ad
   asks applicants to include; the form-filler raises `NEEDS-TEXT` if the form
   really asks. With no known questions, write no `answers_draft.md`. Use the
   contract format:

   ```
   ## Q: <exact question text>
   Limit: 500 characters

   <answer>
   ```

   A question that needs a fact not in the workspace gets
   `NEEDS-ANSWER: <what is missing>` as its body instead of an answer.
6. **Choices log** in `changes.md`: track chosen and why; each skill listed
   and the posting line it answers; every claim in the letter and answers with
   its source line in `facts.md` or `resume.yaml`; "Ask the user" questions;
   check results.
7. **Render and check**:

   ```
   ./jk build ID
   ./jk check-writing <folder>/<resume pdf> --kind resume
   ./jk check-writing <folder>/<letter pdf> --kind letter
   ./jk check-writing <folder>/answers_draft.md --kind answers
   ```

   `<folder>` is the job folder path (commands run from the project root);
   `build` prints the PDF names. Check the statement PDF with `--kind letter`
   too when one was built, and skip `answers_draft.md` when there is none.

   `build` exit 1 means the page limit was not met after trimming or the PDF
   text did not extract: shorten through `spec.json` (wording, then
   `trim_order`) and rebuild. Never edit a PDF or DOCX by hand.
   Then the judgement pass from the writing-check skill on the letter, the
   statement, the resume headline and summary, and every answer.
   At most 2 rounds of fixes. If something still fails, stop and report it.

## Writing rules in short

The standards hold the detail. The ones that matter most:

- Lead with the user's strongest evidence for this job's top requirements: in
  the resume's first third and the letter's first paragraph.
- Confident and matter-of-fact. No hedging, no apologising, no "I am early in
  my career". Wanting to learn is fine next to proof of ability.
- No company praise, no reciting the company's launches or news, no mission
  lines. If a company detail is used at all, it is the user's own reason for
  wanting this job, said from their side.
- No gaps or weaknesses in the letter or answers. Gaps go in `fit.md`.
- No lessons, morals or "what this taught me" lines. No explaining how a
  system works: say what the user did and what changed.
- Work that has not shipped is described as built or in testing, not as live.
- Skills and headline are not copied from the job ad. Fewer, plainer skills
  beat many fancy ones.
- Free-text answers answer the exact question in the first sentence, cover
  both halves of a two-part question, and add something the resume does not
  (the decision, the reason, how the user works). An answer that restates
  resume bullets is weak. Simple factual questions get the value only.
- "Why this company" answers are the user's own reasons, tied to what this
  role owns. Never "your careers page says".
- Character limits: cut whole points, do not squeeze sentences.

## Report

When called by /apply, end with one line:
`ID | DOCS ok|FAIL | verdict apply|caveats|skip | resume Np letter Np | answers N (K need input) | note`

When the user called it directly, show the verdict, the requirement table
summary, the page counts and the file paths, and list any "Ask the user"
questions.
