# Workday

Hosts: `<tenant>.wd<N>.myworkdayjobs.com` and `myworkdaysite.com`. Each
employer has its own account. Status `desk`: the user signs in. Read
`generic.md` first.

## Open the form
- The user creates the account and signs in on the apply page itself. Never
  type a password. If the user already has an account at that employer, let
  them sign in; do not create a second one.
- A header that looks signed in is not enough. Seen several times: the job page
  showed the user as signed in, but "Apply Manually" landed on Create Account.
- Workday may offer Autofill with Resume, Apply Manually, or Use My Last
  Application. Apply Manually gives the most control; with Autofill, check
  every parsed row.
- Sessions drop after about 25 minutes of filling, sometimes with a "Page
  Error" on Save while the header still looks signed in. Fill in one pass and
  save each step. If the session drops, the user signs in again; saved steps
  remain.

## Fields
- Custom dropdowns ignore direct value setting and sometimes ignore clicks on
  an option. Open the list, move one option at a time with the arrow keys,
  confirm the highlight, then press Enter. If the click tool selects the wrong
  option, dispatch mouse down, mouse up and click on the `[role=option]`
  element itself. Do one dropdown at a time and read it back.
- Language lists: click the option; pressing Enter after typing can pick the
  wrong language.
- Dates: click the far left of the date field (the month part) and type
  MMYYYY.
- Degree and field of study are long scroll lists. Search, then click.
- Work experience: editing rows after saving can drop entries. If rows are
  wrong, delete them all and re-add them in one pass.
- Seen once: a duplicate-language error came from a hidden profile entry.
  Submit without the duplicate and note it.
- Salary can be a required dropdown of bands. Pick the band the user's config
  allows; flag the job if none fits.
- Fill optional sections (experience, education, languages, websites) from
  `facts.md`.

## Uploads
- Resume upload on the My Experience step. A cover letter upload, when present,
  is usually under "Attachments" on the same step.

## Consent boxes
- Voluntary Disclosures carries a required terms box. Read it in full: it often
  bundles certify-true, at-will employment, a background or liability release,
  or an arbitration agreement with an opt-out window. Any of those makes it the
  user's decision.
- US self-identification of disability forms may need a typed name and date.
  That is a signature: the user's decision.

## Success
- After the Review page, Submit shows an "Application Submitted" dialog. Seen
  once: the URL ended in `/jobTasks/completed/application`.
