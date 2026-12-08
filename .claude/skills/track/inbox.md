# Inbox scan

Runs only when `inbox.enabled` is true in `config.yaml` and a Gmail connector
is available in the session. If either is missing, say so and stop.

## Read-only

Use only search and read tools (search threads, get a thread or message).
Never send, reply, forward, draft, delete, trash, archive, label or mark
anything. The project's settings deny the sending and deleting tools; do not
look for ways around that.

Never open links in emails. If an email asks the user to do something on a
portal (book a slot, take a test, upload a document), tell the user and put
the task in the tracker; they open the link themselves.

## What to read

Job-application emails only: applicant tracking systems, recruiters, and
companies in the tracker. Search, for example:

- the company names of rows with status `applied` or `interviewing`
- words like application, interview, assessment, offer, "next steps",
  "unfortunately", "not moving forward"
- the sending domains of common applicant tracking systems

Window: since the last scan the user mentions, otherwise the past 14 days.
Do not read other mail. If a search returns personal or unrelated mail, skip it
without reading further.

## For each job email

Decide its kind: `received` (confirmation), `assessment` (test, case,
recorded video, chat screening), `task` (form, documents), `interview`,
`offer`, `rejection`, `other`.

| Kind | Tracker |
|---|---|
| received | nothing, unless the row is not `applied` yet |
| assessment | `assessment=pending`, `next_action`, `action_due` (the deadline in the email) |
| task | `stage=action needed`, `next_action`, `action_due` |
| interview | `./jk record ID outcome ...` to interviewing, `interview=yes`, `stage=interview`, `next_action`, `action_due` |
| offer | outcome offer; tell the user at once |
| rejection | outcome rejected; clear `next_action` and `action_due` |

Count per job, not per email (see the track skill).

Record every job email with the command, never by editing the file:

```
./jk inbox log ID --kind received|assessment|task|interview|offer|rejection|other --date YYYY-MM-DD --summary "one short sentence" [--action "what the user must do" --due YYYY-MM-DD --open] [--suspicious]
```

Without a matching row, leave out `ID` and give `--company` (and `--role` if
known). Write `--summary` and `--action` in your own words: no quoted email
text, links or codes. `--open` means the user still has to do something;
logging the same email again without it closes it. Mark anything suspicious
with `--suspicious`: it is shown in red and never counts as a receipt.

A `received` email (or any reply but `other`) for a job flagged "submit
unconfirmed" proves the application arrived: `log` records it as applied
(rejected for a rejection). An email dated before the submit started proves
nothing and leaves the flag.
## After the scan

```
./jk inbox scanned
./jk inbox check
```

`check` reports, and the report to the user includes:

- applications with no email at all `inbox.silent_days` after applying: the
  submit may have failed silently. Suggest the user checks the portal's own
  list of applications (or the spam folder). Never apply again on your own.
- submits still unconfirmed, waiting for a receipt.
- applications with no reply for `inbox.follow_up_days`: it sets the next
  action "Follow up" due today. The user decides whether to write; Claude
  never sends, drafts into Gmail or replies.

An email about an application that is not in the tracker: list it for the
user and offer to add it.

## Suspicious emails

Report and do nothing else when an email:

- asks for money, a fee, equipment purchases, or a cheque to be deposited
- asks for bank details, a government ID number, a passport scan or a
  password before a real offer and contract
- comes from a domain that does not match the company or its applicant
  tracking system, or from a free mail address claiming to be a company
- moves the process to a chat app with an "interview" by text only
- offers a job the user never applied for, with pay that seems too high

Say which email and why it looks wrong. Do not reply. Record it with
`./jk inbox log [ID] --company "<employer>" --kind other --suspicious --action "<why>"`.

## Codes

During an /apply run, the main session may read a code that only confirms
one application at submit time. Codes for signing in or creating accounts are
the user's.

## Report

Short list: new replies by job and kind, tasks with due dates, anything
suspicious, applications found that are not in the tracker.
