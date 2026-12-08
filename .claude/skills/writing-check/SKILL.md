---
name: writing-check
description: Check application text (resume headline and summary, cover letter, statement, free-text form answers, any message the user will send themselves) for signs of machine writing, never-claim terms and confidential details, then rewrite until it passes. Two parts, both required - the ./jk check-writing script and a judgement pass. Use before any document is final, before any answer goes into a form, and when the user asks whether text "sounds AI" or wants it to sound more like them.
---

# Writing check

Everything that goes out under the user's name passes this check. Two parts,
both must pass.

## 1. The script

```
./jk check-writing <file>... --kind resume|letter|answers
```

- Files can be PDFs, DOCX, Markdown or text. For text the user pasted, save it
  to a temporary file first.
- Exit 0 passes. Exit 1 lists the hits:
  - **hard** hits fail the text at once: em dashes, hidden characters
    (zero-width spaces and similar), chatbot leftovers, placeholders, set AI
    phrasings, `guard.never_claim` and `guard.confidential` terms.
  - **soft** hits fail above the limit in `packs/writing_rules.yaml`
    (`soft_limit`, lower for short texts). Fix every soft hit you reasonably can, even when the text
    passes.
- For a resume, the script output matters for the headline, summary and
  skills; bullets are judged in the next step.

## 2. The judgement pass

Read `docs/standards/ai-writing-patterns.md` once per session, then go through
the text line by line with the checklist in `judgement.md` in this folder.
The core test: every sentence must give the reader something they do not
already have. The reader of an application already has the resume.

Then compare with how the user writes: `workspace/writing_samples/`
(`approved_*` files first) and the Writing section of `workspace/rules.md`.
Where the draft is stiffer or more polished than they are, make it plainer.

## 3. Rewrite and re-run

Fix the text at its source (for documents, `spec.json`, then `./jk build`;
for answers, `answers_draft.md`), re-run the script, and redo the judgement
pass on the changed lines. At most 3 rounds. If something still fails, keep
the best version and list what remains.

Don't over-correct. Plain commas, colons and parentheses are fine. Text that
avoids every dash and chops everything into short sentences reads as machine
writing too. Leave watched words alone inside quotations and proper names.

## Record

In the job folder's `changes.md` (or tell the user, when they asked directly):

`Writing check: PASS (script hard=0 soft=N; judgement ok; rounds R)`

or `Writing check: FAIL (<remaining hits>)`.

## When the user asks directly

Run both parts on their text, show the hits grouped as "must fix" and "worth
fixing", and offer a rewrite in their voice. Their own words stay theirs:
change only what the checks flag.
