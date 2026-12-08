# iCIMS

Hosts: `<tenant>.icims.com`. Usually an account per employer. Status `desk`.
Read `generic.md` first.

## Open the form
- Open the job page and click Apply. Seen once: a deep link with `mode=apply`
  answered "Unable to authenticate".
- A job URL ending in `/login`, or a profile step with password fields, means
  account registration. The user creates the account and passes any hCaptcha.
  A per-job email verification step is also the user's.
- Some employers allow sign-in with an existing identity provider. A
  first-time consent screen is the user's to accept.

## Fields
- The form sits inside a same-origin iframe. Page reading tools may not see
  its fields. Reading and setting values through the frame's document from a
  page script works: set the select value, then dispatch a `change` event.
  Read every value back.
- The flow has several steps (profile, EEO, candidate questions, job-specific
  questions). Buttons on early steps may say "Submit" but only advance. Only
  the last step's Submit sends the application.
- Returning to a dashboard that offers "Continue Application" means a step is
  unfinished.
- Seen once: the final Submit had to be clicked by screen position.

## Uploads
- Upload the resume before filling the address; parsing may overwrite it.
- If the upload control inside the iframe is out of the upload tool's reach,
  leave the upload for the user.
- Cover letter slots are often missing.

## Consent boxes
- EEO and privacy statements per employer; read each in full.

## Success
- A banner such as "Your application was submitted successfully".
