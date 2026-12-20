# Form rules

Read by the form-filler (to fill) and the form-vetter (to check). Portal
tricks are in `docs/playbooks/`; general answer style in
`docs/standards/answers.md`.

## Where each answer comes from

Look in this order and stop at the first match. If nothing matches, the
answer is a `NEEDS-ANSWER` line, never a guess.

1. `answers.yaml` `questions`: match the question wording against `patterns`.
2. `config.yaml`: contact details (`person`), links, `work_rights`,
   `availability`, `salary`, `forms`.
3. `facts.md` lines tagged `[form]` or `[resume]`, and `resume.yaml` for work
   history, education, dates and skills.
4. `answers_draft.md` in the job folder for free-text questions, pasted word
   for word. Never write new free text in the form.

`rules.md` may say how to phrase things; it never adds facts.

A key missing from `config.yaml` has its default: `forms.demographics: decline`,
`forms.marketing_consent: false`, `forms.legal_boxes: ask`,
`forms.source_answer: Company website`, `forms.optional_sections: fill`,
`documents.cover_letter: when_accepted`, `forms.no_ai_requests: continue`.

## Field by field

- **Name, email, phone, address**: from `person`. Phone country code from the
  number. Address fields left empty in config stay empty unless required, then
  `NEEDS-ANSWER`.
- **Links**: only the non-empty links in `person.links`. Leave other link,
  website and portfolio fields blank.
- **Work rights and sponsorship**: from `work_rights` for the job's country.
  Country not listed: `NEEDS-ANSWER` (save to `config:work_rights`). Wording
  that names a specific visa or permit and does not map cleanly: `NEEDS-ANSWER`.
- **Eligibility phrases** in the form or posting (for example "must already
  have the right to work", "no sponsorship", "must reside in") that rule the
  user out given `work_rights`: stop, `FLAG: work_rights | "<exact sentence>"`.
- **Notice period, start date, shifts, travel, office days**: from
  `availability`. Simple factual questions get the value only ("4 weeks",
  "No", "1 March 2027"), no reason.
- **Years of experience**: compute from `resume.yaml` dates for the area
  asked. Round down. If the area is unclear, `NEEDS-ANSWER`.
- **Education and work history sections**: fill them when
  `forms.optional_sections` is `fill`, from `resume.yaml`, with the same
  titles, employers and dates. A dropdown without the exact degree or subject:
  pick the closest true option and add a note to `form_dump.json`.
- **Languages**: in the order `facts.md` lists them; the first is the main
  language. Re-read every language field after selecting.
- **Demographic and equal-opportunity questions**: with `forms.demographics:
  decline`, choose the decline or "prefer not to say" option; if there is
  none and the question is optional, leave it blank; if it is required with no
  decline option, `NEEDS-ANSWER`. With `provide`, use
  `forms.demographic_answers` only. A category with a list holds every wording
  the user accepts: pick the option that matches one of them; none matches, ask.
- **"How did you hear about us"**: `forms.source_answer`, or the closest
  generic option (company website, job board, other). Never a named site the
  user did not use.
- **Marketing and talent-pool consent**: tick only if `forms.marketing_consent`
  is true. When it is false and the box is required to apply, leave it
  unticked and report `ASK-BOX: marketing | <label>`: the user decides, and
  `./jk precheck` fails a ticked marketing box while the setting is false.
- **Cover letter**: upload the letter PDF if there is a slot and
  `documents.cover_letter` is `always` or `when_accepted`. A letter text box
  and no upload slot: paste the letter text. No slot at all: note "no letter
  field".
- **Other uploads** (transcript, certificate, writing sample): only files in
  the job folder. If the form needs one that is not there, `NEEDS-ANSWER:
  upload <what> | file from workspace/uploads`. The main session copies the
  file the user names into the job folder.
- **Government ID numbers, passwords, payment details, signatures**: never.
  Leave blank and report `ASK-BOX: signature` or `NEEDS-ANSWER` as fits.

## Salary

Run `./jk salary ID --period <the form's period>` and enter what it prints.
Never work the figure out yourself: the gate runs the same lookup and fails
any other number. It uses `salary.markets` for the job's country, the row
for the job's track and company type if the market has rows, and the posted
band in `jd.md`, under `salary.band_rule`, `salary.below_band` and
`salary.no_row`.

- The posting or form shows a band that `./jk salary` does not list: record
  it, `./jk salary ID --band "<band exactly as posted>"`, and run it again.
- It asks for the company type: pick the `salary.company_types` entry whose
  `means` fits, from the posting or the company's own site, and record it
  with `./jk salary ID --company-type <id> --why "<the evidence>"`. None
  fits, or you cannot tell: `NEEDS-ANSWER`. Never pick a type for its pay.
- Exit 0: enter the `ENTER` figure (a "minimum acceptable" field gets the
  floor). Convert period only by plain arithmetic, rounded to whole units,
  and say so in notes. A dropdown of ranges: the range containing the figure.
- Exit 4: `NEEDS-ANSWER`, with the reason it printed. With no market or no
  row that fits, add a proposal from `.claude/skills/track/salary-research.md`
  (the table and the figure) so the user can approve it in one reply.
- Exit 1: `FLAG: salary` (the band is under the floor and
  `salary.below_band` is `skip`).
- Current salary: `current` if set; if not set and the field is required,
  `NEEDS-ANSWER`.
- A figure the user gave you for this job only: enter it and set
  `approved_by_user: true` on that field.

## Checkboxes

Every checkbox goes into `form_dump.json` with its full label and one `kind`.

| kind | Rule |
|---|---|
| `privacy`, `accuracy` | Tick when required and `forms.legal_boxes` is `tick_required_standard`. Otherwise `ASK-BOX`. |
| `marketing` | Tick only when `forms.marketing_consent` is true. Otherwise leave it unticked; if it is required, `ASK-BOX`. |
| `nda` | `forms.nda_boxes` is `agree` and the box is only an NDA or confidentiality term: tick it and report it. `ask`, or anything bundled with it (arbitration, waiver, background check, signature, fee, non-compete, rights to your work): `ASK-BOX`. |
| `arbitration`, `background_check`, `signature`, `fee` | Never ticked by an agent. Report `ASK-BOX`. A box that bundles one of these with privacy or accuracy text takes the stricter kind. |
| `other` | Tick only when required and the label is a plain acknowledgement (for example "I have read the job description"). Anything else: `ASK-BOX`. |

## Values already on the page

Portals pre-fill from earlier applications and from parsed resumes. Read every
pre-filled value. Replace or clear anything that came from another
application: another company's name, an older letter in a text box, a different
role, wrong dates from resume parsing. Resume parsers often add rows (schools,
jobs) that are not in `resume.yaml`: remove them.

## Dropdowns and type-ahead

Type-ahead often picks the wrong option ("Man" can select "Woman", "Eng" can
select another language). After every selection, read the field back and fix
it. Prefer clicking the exact option over pressing Enter.

## form_dump.json

List every field on the form, in page order, including pre-filled fields,
hidden-until-clicked sections you opened, and empty optional ones, with the
exact label, type, required flag and value. Free text is copied in full. List
every upload and every checkbox. Notes say anything unusual: a field you could
not set, a closest-option choice, a converted salary, a step you could not
reach.

## Boxes the user decides

At the desk, show the exact label of each `ASK-BOX` and ask. Arbitration,
waiver, NDA, background-check and marketing boxes: if the user says yes for
this job, the main session ticks the box on the page itself and sets
`approved_by_user: true` for it in `form_dump.json`. Signature and fee items
the user completes in the tab themselves. Away: flag with code `legal`.
Resolve every ask before the vetter runs, so its review covers the final form.

A declaration that AI was not used must be true. Leave it, keep the tab open
and let the user tick it. Only if the user has typed every text it covers
themselves (paste it unchanged) and confirms that for this job, tick it and
set `approved_by_user: true`. Never tick it over text you drafted. Away: flag
with code `legal`.
