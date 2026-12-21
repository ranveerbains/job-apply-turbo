# Writing spec.json

`spec.json` tells `./jk build` what to render. The format is in
`docs/contracts.md`; every key except `track` is optional and falls back to
the track in `resume.yaml`.

## Resume parts

- `track`: the `config.tracks` id whose titles fit this job best.
- `headline`: one line, plain words, what the user is for this job. Not a
  copy of the job title unless it is their real title.
- `summary`: two or three short paragraphs. The first leads with the
  strongest proof for this job's top requirement. No adjectives about
  character ("passionate", "results-driven").
- `section_order`: the sections that carry the most relevant evidence first,
  within the conventions of the region (`packs/regions/<cc>.yaml`
  `cv_conventions`) and field.
- `bullet_order`: per entry, the bullets that prove the job's must-haves first.
- `hide`: entries or bullets that add nothing for this job and cost space. With an own_docx template,
  `summary` and `summary:heading` hide the summary and its heading (name both).
- `rewrite`: `{bullet_id: "new wording"}`. Same facts, same numbers, same
  strength of verb. Use the job's words only where the bullet already proves
  the thing. Never add a number, tool or outcome that the original bullet and
  `facts.md` do not have.
- `skills`: groups and items, each one backed by a bullet or a `facts.md`
  line, and each answering something in the posting. Record the item to
  posting-line pairs in `changes.md`. Leave a skill off rather than stretch.
- `chips` (own Word template with a mapped chip grid only): exactly one short
  text per cell, in cell order, each no longer than the longest chip now in
  a cell that wide (`./jk build` names any that is too long). Take them from `resume.yaml` `chips` (the user's approved pool)
  or the track's `chips` first; a chip from a `facts.md` line needs that line
  named in `changes.md`. Swap only chips the posting gives a reason for, keep
  one per area (no near-duplicates), never a phrase copied from the ad that
  the user's material does not back. Left out, the track's chips (or the
  template's own) stay.
- `trim_order`: ids to hide one at a time if the resume is over
  `documents.max_pages.resume`. Least relevant first: optional sections, then
  older or unrelated entries, then weaker bullets. Never the entries or
  sections `rules.md` says to keep, never the contact header, and never
  anything the user marked as fixed (for example references).

## Letter

```json
"letter": {"company": "", "role": "<exact role title>", "city": "",
           "greeting": "Dear Hiring Team,", "paragraphs": ["..."], "closing": "Kind regards,"}
```

Shape, from `docs/standards/cover-letter.md`:

1. Opening: the exact role and place, then one to three sentences on who the
   user is for this job, from their own work.
2. One short paragraph per proof, strongest first. Each opens with what the
   user did or delivered, then the short evidence. One or two sentences is fine.
3. Optional: one line that ties the proofs together, in the user's voice.
4. A plain close: when they can start or talk, and an offer to go through the
   work in more detail. No "Thank you for considering", no "I would welcome
   the chance".

150 to 300 words, one page. Spelling from `documents.spelling`. If
`rules.md` holds the user's own closing line or opening, use it.

## Statement

```json
"statement": {"title": "Response to selection criteria",
              "sections": [{"criterion": "<exact wording>", "response": "..."}]}
```

Each response: a specific example (situation, what the user did, the result),
then one sentence linking it to the criterion. Respect any word limit the
posting gives per criterion.

## Before building

- Every id in `bullet_order`, `hide`, `rewrite` and `trim_order` exists in
  `resume.yaml`.
- No `[form]`-tagged fact appears.
- `changes.md` lists the source of every claim that is not a plain copy of a
  resume bullet.
