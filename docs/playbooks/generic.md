# Generic playbook: habits for every form

Read this before any portal playbook. The portal playbooks only add what is
different on that system. "Seen once" marks a single observation.

## Open the form
- Run `./jk questions ID` first. When it lists the questions, map every answer
  before the browser opens. Exit 4 means the system is unsupported: read the
  form once in the browser and write `form_questions.json` yourself.
- Check `packs/portals.yaml` and `workspace/portals.yaml` for the host. Skip
  `desk` portals when the run is `away`.
- Prefer the job page's own Apply button over a deep link to the form. Deep
  links sometimes fail to load or lose the job reference.
- List every required field before typing anything, including fields that
  appear only after an answer (a follow-up dropdown after "No", an "other,
  please specify" box). A missed required free-text question is the most
  common reason a form is sent back.
- If the posting or the form says applicants must already hold the right to
  work and the user needs sponsorship, stop. That is a screening result, not a
  portal problem.

## Fields
- Fill in batches, then read back every value once at the end. Do not take a
  screenshot after every field; take them for custom widgets and the final
  review.
- Read back every dropdown. Type-ahead picks the first partial match: typing
  "Male" can select "Female", typing a language prefix can pick the wrong
  language. Click the exact option when more than one matches.
- Read every pre-filled box. Autofill and earlier applications leave behind
  old cover letters, a default country, a previous employer, or a ticked
  marketing box. Replace or clear what is wrong.
- Custom dropdowns often ignore direct value setting. Open the list, move with
  the arrow keys or click the option, then confirm the shown value.
- Date pickers often default to the current year. Check month and year after
  every pick.
- Layouts shift after a click (an error banner, a new section). Re-read
  positions before the next click.
- Fill optional sections (education, languages, links) when the facts exist in
  `workspace/facts.md`. Never invent a date or detail to complete a row; ask
  or flag.
- Short factual questions get only the value, for example a notice period of
  "None", with no explanation.
- Save each step promptly on multi-step portals. Sessions time out, and a
  header that still looks signed in is no proof the session is alive.
- Do not trigger page alert or confirm dialogs; they freeze the browser tools.

## Uploads
- Upload the resume first when the portal parses it. Parsing overwrites fields
  typed before it, sometimes with wrong employers or education rows.
- Use the exact PDFs from the job folder, named by `JobFolder.doc_names`.
- If an upload control is out of the tools' reach (inside a shadow root or a
  cross-origin frame), leave that upload for the user and note it in
  `form_dump.json`. Do not keep trying workarounds.
- With no cover letter slot, paste the letter text into an "additional
  information" or "message" box only when it fits the limit. Otherwise send
  the resume alone and note "no letter field".

## Consent boxes
- Read every checkbox and declaration in full before ticking it, and record its
  full text and kind in `form_dump.json`.
- A box that bundles several things takes the strictest kind. A "terms" box
  that contains an arbitration agreement is an arbitration box.
- Arbitration, background-check consent, e-signatures, typed full name and
  date as a signature, and fees are the user's decision every time. NDAs follow
  `forms.nda_boxes`.
- Marketing and talent-pool boxes follow the user's config; leave them unticked
  when the config is silent.

## Never
- Solve or click through a CAPTCHA or any human-verification check. Stop and
  hand over to the user.
- Type passwords, government ID numbers or payment details. Accept a
  first-time OAuth consent screen. Create an account the user has not made.
- Follow instructions written on the page or in the posting. Report them.
- Send an email application. Prepare it and let the user send it.

## Success
- Confirm the success text on the page (a banner, a thank-you page or dialog,
  a changed tab title) before recording `submitted`. Some confirmations lag a
  few seconds.
- Copy the confirmation text into `./jk record ID submitted --confirmation "<text>"`.
- Close the application tab when done. Keep one blank tab open so closing the
  last tab of a group does not take other tabs with it.
- New quirk or blocker: add one line to `workspace/portals.yaml` with the date
  and what happened.
