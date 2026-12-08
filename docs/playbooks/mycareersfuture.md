# MyCareersFuture (Singapore)

Host: `mycareersfuture.gov.sg`. The Singapore government job board. Applying
needs a Singpass login, which only the user can do. Status `desk`. Read
`generic.md` first.

## Open the form
- Search uses the public API (`api.mycareersfuture.gov.sg/v2/jobs`); `./jk
  sweep` handles it. Applying happens on the website.
- The user logs in with Singpass. The session ends after about 20 minutes of
  inactivity. Do not leave a filled form waiting on a question: settle
  borderline answers before filling, then submit promptly.
- Flows vary. Some have several steps with a cover letter slot and an expected
  salary field. Others have two steps, upload resume and review, with no
  letter or salary field.

## Fields
- The page shows a "skills match" percentage between the posting and the
  profile. The skills editor opens from the "Change" button under Skills
  (on step 1, or on the review page in the two-step flow; there it also shows
  education and work experience).
- Tick only skills the user can back with evidence in `facts.md`. A low match
  is not a reason to claim skills. If the match stays low after ticking every
  defensible skill, tell the user before submitting and list the skills you
  left unticked.
- Profile skills can also be edited from the profile page: search, click the
  "Skills containing ..." row, wait, then add the chip.

## Uploads
- The site rejects an upload whose filename already exists in the user's
  account. Use a unique filename per job, for example the company name in the
  resume filename.

## Consent boxes
- Read the declaration on the review step in full.

## Success
- "Next: Review application", then "Submit". A confirmation page follows;
  record its text. Applying through the board is complete on its own; do not
  also email the employer.
