# Recruitee

Hosts: `<company>.recruitee.com` or a company domain. Guest apply. Not yet
tested end to end: treat every point below as an expectation to check, and
record what you find in `workspace/portals.yaml`. Read `generic.md` first.

## Open the form
- The public board API is `https://<company>.recruitee.com/api/offers/`.
- Job pages are `https://<company>.recruitee.com/o/<offer-slug>`; the
  application form is usually reached with the page's Apply button.
- Some networks fail TLS to recruitee.com from command-line tools. The browser
  is unaffected.

## Fields
- Expect name, email, phone, resume, an optional cover letter and employer
  questions, some of them required.

## Uploads
- Resume upload expected; a cover letter may be an upload or a text box.

## Consent boxes
- Expect a privacy acceptance and possibly a talent-pool opt-in. Follow the
  config for the opt-in.

## Success
- Expect a thank-you message on the page. Record its text.
