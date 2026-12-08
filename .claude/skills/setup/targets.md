# Stages: targets, eligibility

The field was confirmed in the documents stage and the search titles in the
tracks stage, so neither is asked again here.

## targets: two interactions

### Where and what (`targets.where`)

- Locations: two-letter country codes, places best first, and for each
  whether remote is fine. Remote: which countries a remote employer may be
  based in. In the same answer: would they move, and where to. Saving the
  countries turns on each region pack's questions, boards and conventions. If
  the main country differs from the one the document format assumed, re-propose
  paper and spelling.
- Employment types: propose from their history. Ask about fixed-term,
  renewable, agency or graduate roles only if their history suggests them.

### Filters (`targets.filters`)

One message with the proposals and the defaults:

```
1. Skip titles with: Senior, Lead, Head, Director
2. Skip postings asking for more than 4 years (you have 3)
3. Never apply to: Example Ltd (your current employer)
4. Turn down on sight: ?  e.g. permanent night shifts, required video
   application, commission-only pay, unpaid trial work, on-call rotas,
   a sector you will not work in. "None" is fine.
5. Kinds of employer searched (from your field): consumer (shops, food and
   travel brands), media (publishers, agencies), saas (companies selling
   software online). Add or remove.
I will also use these defaults; change any:
   fit score of 60 or more, postings without stated years are applied to,
   up to 2 roles per employer in six months.
```

- Seniority and years: count their years of relevant work from facts.md and
  show the sum. "3-5 years" counts as 3, "preferred" years do not count.
- Excluded employers: always propose their current employer.
- Industries are tags that pick company job boards from `packs/ats_boards.csv`.
  Always give a plain example for each one you propose (fintech: banking apps
  and payment companies; healthcare: hospitals, clinics and health-tech;
  enterprise: software sold to big organisations; logistics: freight,
  delivery and warehousing). Never show the bare list alone.
- The fit score, in plain words: every job is scored 0 to 100 on how well
  they match what it asks. About 80 or more: they meet nearly everything.
  About 60: they meet the main requirements with a gap or two. Under 40: a
  stretch. Jobs under their minimum are not queued. Lower means more
  applications with weaker fit.
- Company cap: some employers limit applications or see many as unfocused;
  the apply skill picks the best fits within the cap.

Optional, offered later ("go deeper"): titles that look similar but are not
for them, what wins when two jobs fit equally (rules.md under Targeting), and
employers to watch: for each, run `./jk probe "<name>"`, show the boards
found, and add the right one with `--add` (exit 4 means no public board; offer
`sources.manual`).

## eligibility: one interaction (`eligibility.availability`)

### Work rights

For each target country, ask their status; never assume citizenship from an
address or a name:

```
"IE": {authorised: true, needs_sponsorship: false, status: "Irish citizen"}
"US": {authorised: false, needs_sponsorship: true, status: "would need a work visa"}
```

- Write "citizen" in `status` for citizens: permit, stamp and share-code
  questions from region packs then do not come up for that country.
- Do not research visa routes country by country. Where they are not
  authorised, record `needs_sponsorship: true`. The sweep then skips postings
  whose text matches the region pack's `eligibility_phrases`.
- If they hold a visa, record its type and end date in `status`; the region
  pack's permit question is in the same batch.

### Availability

In the same message: notice period and earliest start; office days a week,
travel, and shifts (`eligibility.work_pattern`), proposed from their current
job. Separate what they accept (weekend rotas, time-zone overlap evenings)
from dealbreakers (permanent nights); write the detail to rules.md under
Forms and submitting. Healthcare: ask the shift patterns and contract hours
(`eligibility.health_shifts`) here too.

Security clearance (public sector and engineering, optional): record what
they hold or could get, never assume eligibility from nationality.
