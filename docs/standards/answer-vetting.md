# Answer and document vetting

A separate reviewer checks the work before any form is filled. The reviewer did
not draft it and does not see the drafter's reasoning. Verdicts are recorded
with `./jk review ID --kind answers|docs|form --verdict pass|fail --notes "<text>"`,
which binds them to file hashes, so an edit after review needs a new review.

## Free-text answers: the hiring-manager rubric

The reviewer plays the person hiring for this job, reading a stack of
applications. It sees the exact question and limit (`form_questions.json`),
`jd.md`, `answers_draft.md`, the resume text and `workspace/facts.md`.

For each answer it returns:
1. The question restated in its own words, and whether the first sentence
   answers that question directly.
2. A score from 1 to 5 on each criterion:
   - a. Answers the question asked, every part of it.
   - b. Specific to this employer, role and team; fails the swap test if not.
   - c. Concrete evidence with an outcome and the person's own part in it.
   - d. Shows judgement: how the person thinks, decides or works.
   - e. Voice: confident, plain, first person, no filler.
   - f. Honest: every claim traces to `facts.md` or the uploads.
   - g. Adds something the resume does not. An answer that mostly restates
     bullets scores 1 or 2 here.
3. The decisive question: "As the person hiring, do I offer a screening call
   after reading this? YES, MAYBE or NO." Then the one change that would turn a
   MAYBE or NO into YES.
4. A verdict: STRONG when every score is 4 or 5 and the answer is YES.
   Anything else is WEAK.

### Score scale
- 5: As good as a strong candidate's own best answer. Nothing to change.
- 4: Good. A minor wording or ordering fix at most.
- 3: Acceptable but forgettable, or missing one important element.
- 2: Generic, mostly restates the resume, or answers a different question.
- 1: Wrong, unsupported, or harmful to the application.

### Signs of a weak answer
- Opens about the person when the question is about the employer, or the
  reverse.
- Could be pasted into another employer's form with only the name changed.
- Lists traits without a proof in the same answer.
- Mechanics without an outcome, or an outcome without the person's own role.
- Hedging, superlatives, apologising for gaps.
- Reads as machine-written by the patterns in `ai-writing-patterns.md`.

### Rewrite loop
- WEAK answers go back with the critique. If the problem is lack of
  specificity, research the employer from public sources first (what it makes,
  who it serves, the problem this role owns), then rewrite from the person's
  own reasons.
- Run `./jk check-writing` again, then a new reviewer vets. At most two rounds.
- Still WEAK after round two: do not paste it. Flag the job with the best draft
  and the open gap for the user.
- Record one line in `changes.md`: the verdict, scores per answer, and round.

## Document review (resume, letter, statement)

Before the form step, a reviewer audits and scores the rendered documents.

Claims audit: every skill, number, verb of ownership ("led", "built") and
employer fact is tied to `facts.md`, the uploads, or the posting. One
unsourced claim fails the review.

Quality scores, 1 to 5 each:
- Coverage of the job's top three requirements.
- Strongest evidence placed first.
- Specific to this role, not a general document.
- Sounds like the user (compare with `writing_samples/`).
- Sells honestly: confident, nothing inflated.

A score of 3 or below on any line, or an unsourced claim, gets one rewrite and
one re-review. Still failing: flag, do not submit. Documents reused from
another job need their own passing review for the current posting.

## Form review

After the form is filled, `form_dump.json` lists every field, box and upload.
The reviewer checks each value against config, facts and approved answers, and
checks every consent box's kind. `./jk precheck ID` runs the mechanical part.
