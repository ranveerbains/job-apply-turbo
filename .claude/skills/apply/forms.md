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
  `forms.demographic_answers` only.
- **"How did you hear about us"**: `forms.source_answer`, or the closest
  generic option (company website, job board, other). Never a named site the
  user did not use.
- **Marketing and talent-pool consent**: tick only if `forms.marketing_consent`
  is true. If the box is required to apply, tick it and note it.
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

Use `salary.markets` for the job's country (currency and period as the form
asks; convert period only by plain arithmetic, and say so in notes).

- No posted band: enter `expected`.
- Posted band containing `expected`: enter `expected`, or the band midpoint if
  that is higher. Never the bottom of a band.
- Band entirely above `expected`: enter the band midpoint.
- Band top below `floor`: follow `salary.below_band`: `apply_at_top` enters the
  band top; `ask` is a `NEEDS-ANSWER`; `skip` is `FLAG: salary`.
- A dropdown of ranges: the range containing the figure above.
- Current salary: `current` if set; if not set and the field is required,
  `NEEDS-ANSWER`.
- No market for the country: `NEEDS-ANSWER` (save to `config:salary.markets`).

## Checkboxes

Every checkbox goes into `form_dump.json` with its full label and one `kind`.

| kind | Rule |
|---|---|
| `privacy`, `accuracy` | Tick when required and `forms.legal_boxes` is `tick_required_standard`. Otherwise `ASK-BOX`. |
| `marketing` | As in "Marketing" above. |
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
