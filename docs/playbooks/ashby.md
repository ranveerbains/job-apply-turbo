# Ashby

Host: `jobs.ashbyhq.com`, or company pages with `?ashby_jid=<id>`. Guest apply,
no account. Read `generic.md` first.

## Open the form
- `./jk questions ID` lists the questions from the public posting API.
- The form is on the job's Application tab:
  `https://jobs.ashbyhq.com/<board>/<job id>/application`.
- Seen once: plain job and application URLs returned 404 while this form-only
  URL worked:
  `https://jobs.ashbyhq.com/<board>/<job id>/application?embed=js&displayMode=application-form-only`.
- Read the whole form. Required free-text questions ("describe your current
  situation") sit between ordinary fields and are easy to miss.

## Fields
- Yes/No questions are buttons, not radios. Use a real click on the button; a
  scripted click may not register. Confirm the selected state.
- Location fields are autocomplete. Type part of the place, wait, and click the
  suggestion. Typed text alone fails validation.
- Degree and field of study are usually free text.
- A "still a student" box clears the end date; that is expected.
- Layout can shift after a click (radio options move after a Yes). Re-read
  before the next click.
- Some employers state an application cap per period on the form. Respect it
  and record it in `workspace/portals.yaml` or `config.yaml`.

## Uploads
- Resume upload is standard. Many forms have no cover letter field; send the
  resume alone and note it.

## Consent boxes
- Candidate data or recruiting consent checkboxes need a real click.
- An optional diversity survey may follow; answer from config or decline.

## Success
- A green success banner or thank-you message appears.
- Seen once: the first Submit click after ticking a consent box did nothing.
  Scroll the button into view, click again, and confirm the success text.
