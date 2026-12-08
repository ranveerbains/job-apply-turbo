# SmartRecruiters

Host: `jobs.smartrecruiters.com` (one-click apply pages). No account needed.
Read `generic.md` first.

## Open the form
- The job page has "I'm interested" or "Apply". The form opens on the same
  host without a login.
- The flow can have a second step of preliminary questions (salary,
  sponsorship, location hub, years of experience, specific skills, EEO).

## Fields
- Form fields live inside shadow DOM, so element references from page reading
  often fail. Click the field by its position on a fresh screenshot, then type.
  Read the value back from a screenshot.
- City, job title, company and school are autocompletes. Type, wait about two
  seconds, and click the suggestion just below the field.
- The month picker defaults to the current year. Use the previous-year arrow
  for older dates and check the result.
- Seen once: the browser tab group dropped mid-fill. Keep a blank tab open.

## Uploads
- Upload the resume first. Parsing prefills and overwrites fields typed
  earlier.
- The resume drop zone sits inside a shadow root, so the upload tool cannot
  target it directly. A legitimate way to deliver the file: add a temporary
  `input[type=file]` to the normal page, upload the PDF into it with the upload
  tool, then move that File into the drop zone's own input with a
  `DataTransfer` and fire a `change` event. Remove the temporary input after.
  If this does not attach the file, leave the upload for the user.
- There is no cover letter slot. Paste the letter into "Message to the Hiring
  Team" when it fits.

## Consent boxes
- The final step has a required privacy-notice declaration. Read it in full;
  record its kind (privacy, or stricter if it bundles more).

## Success
- A confirmation screen thanks the applicant for applying.
