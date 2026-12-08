# Cover letter standard

A cover letter is a short writing sample and a tiebreaker. Research on whether
letters change hiring outcomes is thin; what clearly hurts is generic text,
repeating the resume, typos and the wrong recipient. Aim for specific,
checkable detail in the person's own voice.

## Shape
- One page, about 250 to 400 words. Shorter is fine when the proof is strong.
- Salutation: a named person if the ad or a quick search gives one, otherwise
  "Dear Hiring Team,". Never "To Whom It May Concern".
- Opening: the exact role title and location, then one to three sentences on
  who the person is for this role. Use a concrete hook from the person's own
  work, not a compliment to the employer.
- Body: one short paragraph per proof, two or three proofs in all, ordered by
  what the job needs most. Each paragraph opens with what the person delivers or
  can deliver, then gives the short evidence. A one- or two-sentence paragraph
  is fine.
- Close: one forward-looking line (what they would like to discuss, when they
  can start), then a plain sign-off such as "Kind regards," and the name.
  The user's preferred close, if any, lives in `rules.md`.

## Add what the resume cannot
- The reader already has the resume. A paragraph that restates bullets in
  sentence form wastes the space.
- Give the context the resume leaves out: the problem, the decision the person
  made and why, the trade-off, what changed, and why that matters to this team.
- Keep mechanics short. How a system or procedure works belongs on the resume
  or in the interview; the letter says what it achieved and what the person
  owned.

## Why this employer
- Optional, and at most two or three sentences. Use one narrow, verified
  observation (a product decision, a service, a patient group, a client type)
  followed by the person's own reason or evidence.
- Never recite the employer's launches, awards or news, quote their values back
  to them, or write "your careers page says".
- Swap test: if another employer's name could replace this one and the sentence
  still works, it is generic. Cut it or make it specific.

## Tone
- Confident and matter-of-fact. Active voice, first person, plain verbs.
- No hedging ("I believe I could", "I hope to"), no apologies, no gushing
  ("thrilled", "honoured", "dream job").
- Gaps: leave them out of the letter by default. Some users prefer to name one
  gap in a single flat clause with a plan; that preference goes in `rules.md`.
- Spelling follows the employer's country (region pack), not the writer's.

## Never
- Invent or upgrade a fact. Every claim traces to `facts.md` or the uploads.
- Copy phrases from the job ad. Use the ad's terms only where the evidence
  matches.
- Use stock lines: "I am writing to express my interest", "proven track
  record", "I am confident my skills align", "valuable asset".
- Leave placeholders or chatbot text in the file.

## Limits and formats
- When a portal has a character limit (an "additional information" box), cut
  whole proofs instead of squeezing every sentence.
- Export a text-based PDF unless the portal asks otherwise. Keep the same
  header as the resume so the two read as a set.
- If the form has no letter field, paste the letter into a message box only
  when it fits; otherwise send the resume alone and note it.

## Checks
- `./jk check-writing FILE --kind letter` must pass.
- Then the judgement pass in `ai-writing-patterns.md`, including the read-aloud
  test against the user's own writing samples in `workspace/writing_samples/`.
- Record the facts used in `changes.md`.
