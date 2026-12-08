# LinkedIn Easy Apply

Host: `linkedin.com/jobs`. Works in a tab where the user is already signed in.
Never sign in for the user. Read `generic.md` first.

Only when `sources.linkedin.mode` is `browser` (the user accepted the
account-risk warning, which covers Easy Apply). In any other mode `./jk`
treats LinkedIn applications as the user's own: `run next` never claims them
and `gate` blocks them.

## Open the form
- "Easy Apply" opens a multi-step modal on LinkedIn. A plain "Apply" button
  leads to the employer's own system: follow it and use that portal's
  playbook and `portals.yaml` row.
- Run LinkedIn applications one at a time. Stop on any login prompt,
  verification check or CAPTCHA.
- Never message the poster or a recruiter, and never send connection
  requests.

## Fields
- Contact details come pre-filled from the profile. Check email and phone
  country.
- Screening questions follow: numeric "years of experience with X" fields
  accept whole numbers only, and dropdowns default to "Select an option".
  Answer from `facts.md` and `answers.yaml`; never round years up.
- Read every pre-filled answer. LinkedIn reuses answers from earlier
  applications, which may not fit this job.

## Uploads
- A list of previously uploaded resumes may appear with one already selected.
  Select or upload the resume built for this job.
- The upload button opens a native file picker without a visible file input on
  the page. A legitimate way to deliver the file: in the page, wrap
  `HTMLInputElement.prototype.click` so the input the button creates is kept
  instead of opening the picker, then give that input to the upload tool.
  Restore the original method afterwards.
- A cover letter text box can arrive pre-filled with a letter written for
  another employer. Always read it, then replace or clear it before Review.

## Consent boxes
- The review step can show a ticked "Follow <company>" box. That is a
  marketing choice; follow the config, untick when silent.

## Success
- The Submit button on the review step may sit below the fold of the modal;
  scroll inside the modal to reach it.
- A dialog confirms the application was sent. Record its text and close it.

Some Easy Apply forms are passed to the employer's own system, which can refuse
the submit over field formats. If a submit is rejected with no clear reason, check
that salary fields hold a plain number (no currency, commas or period) and that a
skills field holds only a few short entries. Fix it, have the form vetted again,
and pass the gate again before any new submit.
