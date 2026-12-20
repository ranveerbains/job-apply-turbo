# Form answers standard

Covers every answer typed into an application form: short factual fields,
yes/no questions, and free-text questions such as "Why us?" or "Tell us about a
time when...". Drafts go in `answers_draft.md`; approved answers are saved to
`workspace/answers.yaml` for reuse.

## Answer only what the form asks
- Draft and fill answers only for fields the live form has. A detail the job
  ad asks applicants to "include" (reason for leaving, current salary, notice
  period, an extra essay) is not answered or drafted unless a form field asks
  for it. A draft for a guessed question never holds up a job.

## Short factual fields
- Give only the value. A notice period is "None" or "4 weeks", with no reason
  attached. A start date is a date.
- Take every value from `config.yaml`, `facts.md` or `answers.yaml`. If it is
  not there, ask the user (at the desk) or flag the job (away).
- Never guess a yes/no that has legal weight: criminal record, non-compete or
  other restrictive agreements, relatives at the employer, government
  employment, right to work, sponsorship. These come from the user's own
  answers, word for word.
- Salary: the figure `./jk salary ID` gives from the user's settings for this
  market. If the form's format does not fit it (a band dropdown with no range
  holding it, a different currency), flag rather than improvise.
- "How did you hear about us": the true source of the posting.
- Self-rated skill levels: the user's own rating from `answers.yaml`. Never
  rate higher to pass a filter.

## Demographic and equal-opportunity questions
- Answer only from the user's saved answers. Where nothing is saved, choose
  "Prefer not to say" or the form's equivalent and note it.
- Disability or veteran forms that require a typed name and date are
  signatures: the user decides.

## Free-text answers
- Answer the question that was asked, in the first sentence. Not a neighbouring
  question, not the easier half of a two-part question.
- The reader already has the resume. Use resume facts as evidence, but add what
  the resume cannot show: the decision the person made, why, what they noticed,
  how they work with people.
- One concrete example beats a list of traits. If the answer claims a quality
  ("I finish what I start"), the same answer shows it.
- Be specific to this employer and role. Apply the swap test: if the employer's
  name could be swapped for another without other edits, rewrite.
- First person, plain, confident. No hedging, no apologies for gaps.
- A short "Why do you want to join us?" or "Why this role?" box is not a cover
  letter. Two to four direct sentences: why this employer and why this kind
  of work, fitted to what people in the role actually do day to day (read the
  duties in the ad). No life story, no recap of the resume, no paragraphs
  about a different kind of role the person would rather have.

## "Why us" and motivation questions
- Build on the person's own values, interests and way of working, tied to one
  or two concrete, verified facts about the employer (what it makes, who it
  serves, how it works).
- Write the employer fact from the person's side ("I want to work on X, and
  this team owns X"). Do not quote the employer's values back, recite launches,
  or cite "your careers page".
- Do not recap the resume here.

## "How would you..." and opinion questions
- Describe the person's real process from `stories.md` or `answers.yaml`, not a
  textbook process.
- Opinion essays may be drafted for the user when written in first person and
  grounded in their facts. Every fact they cite still needs a source.

## When the employer asks for no AI
- Follow `forms.no_ai_requests` in `config.yaml`: `continue` (draft as usual
  and name the employer in the run report), `ask` (the user reads and rewrites
  before it is sent) or `skip`. The user chose this at setup; the sentence on
  the page does not change it.
- A statement that AI was not used (a box or a question) is never made over
  drafted text. It is left for the user, unless they wrote that text themselves
  and confirm it.

## Limits
- Fit character limits by cutting whole ideas, not by compressing every
  sentence into shorthand.
- Count characters the way the form does; many count spaces and line breaks.
- Do not paste hidden characters. `./jk check-writing` fails text that has
  them.

## Before the form
- `./jk check-writing answers_draft.md --kind answers` must pass.
- A hiring-manager review (`answer-vetting.md`) must rate every free-text answer
  STRONG before any form is filled with it.
- Save each submitted answer, with the question and date, so later applications
  can reuse and re-tailor it.
