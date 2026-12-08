# Workable

Host: `apply.workable.com/<account>/`. Guest apply, no account. Read
`generic.md` first.

## Open the form
- Job URLs look like `https://apply.workable.com/<account>/j/<shortcode>/`.
  The form is on the Application tab (`.../apply/`).
- Workable returns HTTP 429 when one network hits it repeatedly, both on the
  public API and on the pages. Space out requests. After a 429, wait hours
  before retrying, and run Workable jobs one at a time.

## Fields
- Standard personal fields, then employer questions. Some questions are
  required file or text answers placed at the end.
- Phone fields carry a country selector; check it.

## Uploads
- Resume upload. Seen once: an optional cover letter text area instead of a
  letter upload; paste the letter text there.

## Consent boxes
- A data-processing or privacy acknowledgement is common; read it in full.

## Success
- A thank-you message replaces the form.
