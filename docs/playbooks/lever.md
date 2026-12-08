# Lever

Hosts: `jobs.lever.co` and `jobs.eu.lever.co`. Guest apply, no account. Read
`generic.md` first.

## Open the form
- The form is at `https://jobs.lever.co/<company>/<posting id>/apply`.
- `./jk questions ID` lists custom questions when the posting exposes them;
  otherwise read the page once.

## Fields
- Location must be chosen from the dropdown suggestion. Typed text alone fails
  validation.
- Custom questions appear as cards below the standard fields. Read each one.
- US voluntary self-identification sections are optional. Seen once: setting
  the disability status made a typed name and date required, which is a
  signature. Leave that optional section blank unless the user has chosen to
  answer it and approved the signature.

## Uploads
- One resume upload; parsing may prefill name, email and phone. Check them.
- With no letter upload, paste the letter into "Additional information" if it
  fits.

## Consent boxes
- Usually a privacy notice link and sometimes a talent-pool opt-in. Follow the
  config for the opt-in.

## CAPTCHA
- An hCaptcha can stay invisible until Submit is pressed. If a challenge
  appears, stop, flag the job "CAPTCHA" and mark the company's portal `desk` in
  `workspace/portals.yaml`. Many submissions go through without one.

## Success
- The page changes to an "Application submitted" or thank-you message.
