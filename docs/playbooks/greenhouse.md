# Greenhouse

Hosts: `job-boards.greenhouse.io`, `job-boards.eu.greenhouse.io`,
`boards.greenhouse.io`, and company pages that embed the form. Guest apply, no
account. Read `generic.md` first.

## Open the form
- `./jk questions ID` reads the public questions API and lists every question
  with options and required flags.
- When a company careers page redirects away from the form, shows only an Apply
  button, or loads the form in an iframe, open the embed URL directly:
  `https://job-boards.greenhouse.io/embed/job_app?for=<board>&token=<job id>`.
  The job id is the `gh_jid` parameter or the number at the end of the job URL.

## Fields
- Dropdowns are react-select widgets. Setting the value directly often does not
  register. Click the control, type part of the option, wait for the list, and
  click the exact option. Then read the shown value.
- Type-ahead mis-picks are common ("Male" also lists "Female"). Always click
  the exact match when several appear.
- Multi-selects can already hold a chip. Read existing chips before adding.
- The form can ask for more than the questions API lists: phone country code,
  city, an education block, country of residence. Scan the page as well.
- Education dropdowns (school, degree, discipline, month) load slowly; wait a
  couple of seconds after typing. If the exact discipline is missing, pick the
  closest true option and note it.
- Some demographic dropdowns appear only after an earlier answer (a race
  question after an ethnicity answer).
- Visa-type dropdowns may lack a "none" option; "Other" with a short true
  explanation is usual.
- Required Yes/No dropdowns can hide consent statements (certify truthful,
  privacy policy, data transfer). Treat them as consent boxes.

## Uploads
- Resume and cover letter inputs accept PDF. Some forms require extra files
  such as a transcript; use only files the user placed in `uploads/`.
- Seen once: the first Submit failed with an upload error. Re-attach the resume
  and submit again.
- Some embedded forms have no cover letter field.

## Consent boxes
- Data-privacy and point-of-data-transfer acknowledgements: privacy kind.
- Some US forms ask the applicant to confirm receipt of an arbitration
  agreement. That is an arbitration box: the user decides.
- WhatsApp or SMS opt-ins are marketing; follow the config.

## Security code
- Some boards email an 8-character code on the first Submit. Click the first
  box and type all 8 characters. Get the code from the user, or read it from
  their inbox only if they have connected it and allowed this.

## Success
- A confirmation page ("Thank you for applying" or similar) replaces the form.
  It can take a few seconds to appear.
