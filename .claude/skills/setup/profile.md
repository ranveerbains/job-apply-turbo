# Stages: documents, tracks, stories, skills

## documents

Three interactions: uploads, the profile batch, the facts batch.

### Reading the uploads

1. Ask them to drop files into `workspace/uploads` (and their own writing into
   `workspace/writing_samples`). Give the full path. Accept PDF, DOCX, MD, TXT.
2. For each file: `./jk cv-text <file>`. Exit 4 means no text (a scanned
   PDF): ask for a DOCX or text version, or for them to paste it.
3. If there is no CV at all, build one with them in chat: jobs, dates,
   education, then what they did in each job. This takes longer; say so.

### The profile batch: one confirmation

Right after reading the uploads, show one numbered list of proposals and ask
for corrections in a single reply:

```
1. You: Aoife Byrne, aoife@example.com, +353 ..., Dublin, Ireland
   Links: LinkedIn (loads). No GitHub: not needed for marketing.
2. Field: marketing (your CV mentions campaigns, CRM, content)
3. Documents: A4, Irish spelling, CV up to 2 pages, letter 1 page,
   cover letter whenever a form accepts one
4. Education: BA Business, Example University, 2019 to 2022, 2.1, complete
5. Languages: English (native), Irish (basic)
6. Years of relevant experience on forms: 3 (two jobs since 2022)
```

- Field: match the CV against `detect` in each `packs/fields/*.yaml`. Saving
  `targets.fields` here turns on that field's questions in the stages ahead
  (they appear in `./jk setup-questions` at once). Also save the field pack's
  `industries` to `sources.industries`.
- Document format: paper and spelling from the region pack of the country in
  their address (or the main target country if they already said), page
  limits from its `cv_conventions` and the field pack's `documents`. If the
  target country turns out different in the targets stage, re-propose.
- Links: GitHub only for technical fields (software, data, engineering,
  research, design if they share code). Open each link with WebFetch; a link
  that fails stays blank. LinkedIn often blocks fetching; ask them.
- Education: propose grade conversion only if a grade is shown.
- Years: say which jobs you counted and how part-time work and study counted.

### The facts batch

Before writing anything, show what you found, grouped and sourced, with the
field pack's document questions (registration, admission, portfolio) in the
same message:

```
Work history (from cv.pdf and linkedin.pdf)
  1. Assistant Accountant, Example Ltd, Mar 2024 to now
  2. Accounts Assistant, Sample & Co, Sep 2022 to Feb 2024
     (linkedin.pdf says Aug 2022: which is right?)
Education
  ...
Numbers found
  "cut month-end close from 8 to 5 days" (cv.pdf): where does this come from?
```

Ask about every conflict, every gap of more than six months (only to know how
to describe it; a gap is never a problem to hide), every "in progress"
qualification, and every number. Then write `facts.md`:

- One fact per line, tagged and dated:
  `- [resume] Assistant Accountant, Example Ltd, Mar 2024 to now (2026-01-10)`
- `[resume]` may go anywhere; `[letter]` letters and answers only (true, but
  too detailed for a resume); `[form]` form fields only, never in documents
  (registration numbers, referee contacts, grades they do not want on the CV).
- Qualifications in progress: write the exact status, and add the finished
  title to "Never claim".

### Building resume.yaml (no question; part of the facts step)

Follow the contract shape in docs/contracts.md and
docs/standards/resume.md. Keep their own wording for bullets, fixing only
spelling. Ids short and unique (`acme`, `acme_1`). Leave `tracks:` for the
tracks stage. Then:

```
./jk resume-check
```

Every flagged number, employer or date must be found in an upload or
confirmed by the user and added to facts.md. Re-run until it exits 0.

## tracks

Ask the resume format first (`tracks.mode`), on its own, with three choices:
"the workflow's template, rewritten for each job" (`tailored`), "my own Word
design, tailored for each job" (`own_docx`) or "my own PDF, sent unchanged"
(`fixed`). Run `./jk own-template status` before asking: if it finds no PDF
converter, say that `own_docx` needs Microsoft Word or LibreOffice (free)
installed first. For `fixed`, ask which PDF and save its path relative to the
workspace (`uploads/cv.pdf`) in `documents.fixed_resume`; a Word file needs
exporting to PDF first. For `tailored`, offer a preview of the template once
`resume.yaml` passes: `./jk build --base --track <id>`. If they dislike it,
they can still switch.

For `own_docx`, save the .docx path in `documents.own_docx`
(`tracks.own_file`), then:

1. `./jk own-template map --write-resume`. It proposes `own_docx_map.yaml`
   and writes `resume.yaml` sections holding the template's own text under
   the map's ids (the old file goes to `state/backups/`). If it refuses the
   layout, tell the user each reason in plain words and offer `tailored` or
   `fixed`; never work around a refusal.
2. Check the map against `./jk own-template outline` with the user: is the
   headline the right line, is each section, entry and bullet where they
   expect? Fix ids and paragraph numbers in `own_docx_map.yaml` (format in
   docs/contracts.md). A grid of short skill tags (one per table cell, in
   the header or under its own heading) is proposed as `chips`; check the
   cells are in the order the user reads them. `resume.yaml` `chips` is the
   pool of approved chips (the template's own first): add others only from
   the user's words or `facts.md`, and per-track sets under `tracks.<id>.chips`
   (one per cell). A table you cannot map as lines or chips becomes `static`. After any map edit, re-run `map --write-resume --force` only if
   you want ids regenerated; otherwise update `resume.yaml` to the same ids.
   Fill each entry's `org`, `start` and `end` in `resume.yaml` from its line.
3. `./jk resume-check`, then `./jk own-template check`. Fix every FAIL
   (writing problems in the untouched text count: they would fail every
   build). Show the preview PDF in `reports/own_docx_preview/` and say what
   cannot be tailored (static parts, paragraphs the WARN lines name).
4. When the user approves the preview, `./jk own-template approve` (it asks
   them for permission). A later change to the .docx or the map needs a new
   check and approval before the next build.

Then one interaction: tracks, search titles and headlines together. A track is
one version of the resume aimed at one family of roles, and its titles are
what the search uses. Propose from the CV:

```
Track 1: management  "Management accounting"
  titles: Management Accountant, Finance Analyst, FP&A Analyst
Track 2: audit       "Audit"
  titles: Audit Associate, Internal Auditor
```

One track is fine. More than three usually means the search is unfocused; say
so, but accept their choice. Search titles include the names other countries
use for the same job (Registered Nurse and Staff Nurse), never seniority
words ("junior", "graduate"); seniority is judged from the description. Save
to `config.tracks` as `{id, name, titles: [...], exclude_titles: []}`.

For `tailored` and `own_docx`, show in the same message each track's draft headline and two
or three sentence summary (`resume.yaml` `tracks.<id>`, with `section_order`
and `bullet_order`), only from facts.md.

## stories

One interaction, often with a short follow-up. The story bank feeds letters,
essays and interview prep. Three are required; more can be added later
("go deeper"). Ask about three CV lines in one message, using the field
pack's angle (campaign results for marketing, targets for sales, a launch for
product, a decision an analysis changed for data; those pack questions are
in the same batch). For each:

1. Start from a CV line: "You wrote 'redesigned the onboarding process'. What
   was wrong with it before? What did you change? What changed because of it?
   How do you know?"
2. Accept a result in words when there is no number ("new starters stopped
   asking the same questions in week one"). Never suggest a figure.
3. Ask what the story shows (skills or themes) and where it may be used.
4. Write the block in `stories.md`:

```
## onboarding
- Where: Example Ltd (2024)
- Situation: new starters took three weeks to post their first journal
- What I did: wrote a checklist and paired each starter with a buddy
- Result: first journal posted in week one for the last four starters
- Shows: process improvement, training
```

Leadership counts in any setting (team lead, training new starters, volunteer
coordinator, captain, military rank). Record the scope as they describe it;
never invent a headcount. Stories that are true but private (a mistake, an
incident) go into rules.md as "interview only, never in documents".

## skills

One interaction: the skills table, the field pack's skill question (stack,
qualifications, systems) and the two blocked lists (`skills.guard`).

- Propose a level (basic, intermediate, advanced) and years for every skill
  in the CV, computed from the dates of the jobs where it appears. Ask them to
  correct. These levels are what forms get when they ask "rate your X", so
  modest and consistent beats generous. Write one line per skill group in
  facts.md under "Skills (with level and years)".
- Ask about tools they use every day that the CV leaves out (spreadsheets,
  AI assistants, scheduling systems). Only add those they confirm.
- Never claim: propose items close to their background that they do not hold,
  such as the finished version of an in-progress qualification, a tool they
  only watched others use, or "led" where they "supported". Save to
  `guard.never_claim` and the "Never claim" heading in facts.md.
- Confidential: client names, internal project or product code names,
  figures under NDA, unreleased work. Save to `guard.confidential`.
- "None" is a fine answer to either list; save an empty list and record it
  with `--value none`.
- Certifications (optional, later): whether each appears everywhere or only
  on related roles, noted in rules.md.
