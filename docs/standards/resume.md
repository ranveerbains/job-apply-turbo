# Resume standard

The resume is built from `workspace/resume.yaml` and `workspace/facts.md`.
Tailoring means choosing, ordering and rewording true material for one job.
It never means adding a claim.

## Facts
- Every employer, title, date, number, tool and qualification must appear in
  `facts.md` or the user's uploads. `./jk resume-check` flags anything that does
  not.
- A reworded bullet (`spec.json` `rewrite`) keeps the same facts. It may cut
  detail; it may not raise a number, widen a scope or turn "helped" into "led".
- If the job needs a fact you do not have (a team size, a date, a licence
  number), ask the user or flag the job. Never estimate.

## Headline and summary
- The headline says what the person does, in their field's own words, for the
  kind of role they want. A short line beats a stack of buzzwords.
- Keep tool names and languages out of the headline; they belong in the skills
  section and the bullets.
- The summary is two to four short sentences or lines: who they are for this
  role, the strongest proof, and the role they are seeking. No adjectives about
  character ("passionate", "results-driven") without a fact beside them.

## Skills
- Name the actual tool, method or licence ("Excel pivot tables", "IV
  cannulation", "Xero"), not a vague label ("data skills", "AI").
- Every listed skill must be backed by a bullet or a fact the user can discuss.
  A useful test: could the user answer three follow-up questions about it (what
  they did with it, what went wrong, what they would change)? If not, leave it
  off.
- Use the job ad's exact term only where a bullet proves it. Where the user
  used a similar tool, write the true one (for example "Mixpanel" when the ad
  says "Amplitude") and let the bullet carry the overlap.
- Prefer fewer, plainer skills to a long list. A wall of keywords reads as
  padding to a human reader, and major applicant tracking systems mostly
  highlight matches for a recruiter rather than reject automatically.

## Bullets
- One idea per bullet: what the person did, with what, and the result. Lead
  with the verb. Past tense for past roles, present for the current one.
- Put a number in when `facts.md` has one. Do not invent a number to make a
  bullet look stronger.
- Order bullets so the most relevant to this job come first. Order sections by
  the track's `section_order`; most relevant experience usually leads.
- Use plain verbs: wrote, built, ran, used, cut, taught. Avoid "spearheaded",
  "leveraged", "orchestrated" unless that is literally what happened.

## Length and trimming
- Respect the page limit in config and the region's convention
  (`packs/regions/<cc>.yaml`). Early-career resumes are usually one page; some
  countries and fields expect two or more.
- `trim_order` lists what to hide first when over the limit: least relevant
  bullets, then old or minor roles, then optional sections. Never shrink fonts
  or margins below readable sizes to fit.

## Country and field conventions
- Follow the region pack for photo, date of birth, address, paper size and
  spelling. Leave out personal details the region does not expect.
- Field packs (`packs/fields/`) add what that profession expects, such as
  registration numbers for regulated roles or a publications section.

## Format
- Export a text-based PDF unless the portal asks for another format. `./jk
  build` checks that the text extracts cleanly.
- Use standard section headings (Experience, Education, Skills). Avoid text in
  images, multi-column layouts that scramble when parsed, and headers or
  footers that hold key facts.
- File names come from `JobFolder.doc_names`: the person's name and the document
  type, so a recruiter can tell files apart.

## Before export
- Run `./jk check-writing <resume pdf> --kind resume` (it reads the headline,
  summary and skills with everything else).
  Bullets get the judgement checks in `ai-writing-patterns.md`.
- Record in `changes.md` which facts each new or reworded line came from, and
  which job ad line each skill answers.
- A reviewer audits the claims and scores the documents (see
  `answer-vetting.md`, Document review) before any form is filled.
