# Signs of AI writing

What makes text read as machine-written, and how to fix it. The patterns are
adapted, in our own words, from Wikipedia's "Signs of AI writing" and from
blader/humanizer (see `THIRD_PARTY_NOTICES.md`). Rules that a regex can catch
live in `packs/writing_rules.yaml`; the rest need judgement.

No single word proves anything. Readers react to clusters of tells and, above
all, to generic text that nobody could check. The cure is specific detail that
only this person could supply.

## Core test
Every sentence must give the reader something new. In an application the
reader already has the resume, so a sentence that repeats it adds nothing.

## Strongest tells (one is enough to rewrite)
1. Not X but Y. "Not just X, but Y", "it's not X, it's Y", or the same contrast
   split over two sentences. State the point directly.
2. One-line closers. A last sentence that restates the paragraph, a dramatic
   fragment, a line naming what the example showed. Cut it or end on a fact.
3. Sayings that sound deep. "The real question is", "at its core", "what
   really matters". Replace with the specific claim.
4. Staged run-ups. "Here's the thing", "let's dive in". Start with the point.
5. Arguing with no one. "I'm not saying", "to be clear", "you might think".
   Keep a defence only for an objection the reader actually holds.

## Rhythm
6. Forced triads. Three items only when there really are three. Otherwise use
   two, or develop the strongest one.
7. Uniform sentences. Recent models hold most sentences between about 8 and 20
   words. Mix short sentences with longer ones.
8. Repeated openings. Several sentences starting with the same words. In
   letters, sentences starting with "I" are normal.
9. Dashes as the universal joint. Use commas, colons, full stops and
   parentheses. Do not over-correct into nothing but full stops; that is a tell
   too.
10. Stacked qualifiers. "Could potentially", "might arguably". Keep one only
    when the doubt is real.
11. Missing subjects and passive voice. Say who did it; in an application, the
    subject is usually "I".

## Inflation
12. Overused words: delve, tapestry, testament, pivotal, underscore, showcase,
    intricate, vibrant, robust, crucial, leverage, foster, enhance, landscape,
    additionally. Use the plain word or the fact.
13. Inflated significance: "stands as", "plays a pivotal role", "marks a
    shift", "in today's fast-paced world".
14. Trailing -ing phrases: "..., highlighting the importance of teamwork".
    Keep the fact; drop the commentary.
15. Avoiding "is" and "has": "serves as", "boasts", "functions as".
16. Promotional and sales words: "world-class", "renowned", "groundbreaking".
17. Vague or borrowed authority: "experts say", "studies show". Name the source
    or cut it.
18. Synonym cycling: calling one thing "the system", "the platform", "the
    engine" in turn. Pick one name and keep it.

## Leftovers and formatting
19. Chatbot residue: "I hope this helps", "Certainly!", "Here is a revised
    version".
20. Placeholders: "[Company]", "[Your Name]".
21. Knowledge-limit disclaimers: "as of my last update", "based on available
    information".
22. Decoration: bold in plain text, emoji, arrows, headings in short answers.
23. Curly and straight quotes mixed in one text.
24. Writing about the document ("this letter will explain") instead of the
    subject.
25. Hidden characters: zero-width spaces, bidirectional marks, soft hyphens,
    byte-order marks, tag characters. They also break form fields. Removing them
    is a clean-up of invisible characters only; it changes nothing about how
    the text was written.

## Application-specific checks
- Stock cover letter lines: "I am writing to express my interest", "proven
  track record", "I am confident my skills align", "valuable asset".
- Employer praise or a values-page paraphrase in place of a reason.
- A lesson or moral at the end of a story ("this taught me that...").
- A thesis sentence opening each paragraph instead of the fact itself.
- Stiff verbs: utilise, endeavour, facilitate. Write use, try, help.

## Judgement pass
1. Read it aloud. Would the person say this sentence to a hiring manager?
   Compare with their own writing samples; if the draft is more polished than
   they write, make it plainer.
2. Swap test: could another employer's name go in without other changes?
3. Picture test: can a reader picture or verify each sentence?
4. Check every claim against `facts.md`.

## When not to act
- Leave a flagged phrase inside a quotation, a proper name, or a sentence that
  discusses the phrase itself.
- A single weak tell in otherwise specific text can stay. Act on clusters.
- Do not add errors on purpose to look human. Shorter and slightly uneven is
  the right direction; deliberate mistakes are not.
