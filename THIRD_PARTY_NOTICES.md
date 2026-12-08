# Third-party notices

The project's own licence (see `LICENSE`) covers the code and text written for
this project. It does not cover the third-party material listed below, which
stays under its own licence. Where we adapted that material, the adapted parts
are marked here, and they carry the original licence's terms as well.

## blader/humanizer

- Source: https://github.com/blader/humanizer (version 4.0.0, commit
  a32f24407364c74c812b43c15926d638bee1e072)
- Licence: MIT
- What we adapted: the catalogue of writing patterns that mark text as
  machine-written (contrasts of the "not X but Y" kind, one-line closers,
  sayings that sound deep, staged run-ups, arguing with no one, forced triads,
  inflated vocabulary, hidden characters and others) and the advice on when not
  to act on a pattern. We did not copy the original text. The descriptions in
  `docs/standards/ai-writing-patterns.md` and the messages and regular
  expressions in `packs/writing_rules.yaml` are our own wording and code built
  on those ideas.

Licence text, reproduced as the licence requires:

```
MIT License

Copyright (c) 2025 Siqi Chen

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
```

## Wikipedia: "Signs of AI writing"

- Title: Wikipedia:Signs of AI writing
- Link: https://en.wikipedia.org/wiki/Wikipedia:Signs_of_AI_writing
- Authors: Wikipedia contributors (see the page history at the link above)
- Licence: Creative Commons Attribution-ShareAlike 4.0 International
  (CC BY-SA 4.0), https://creativecommons.org/licenses/by-sa/4.0/
- What we adapted: the grouping of AI-writing signs (inflated significance,
  superficial "-ing" phrases, overused vocabulary, avoiding plain "is" and
  "has", negative parallelisms, the rule of three, vague attribution, formula
  conclusions, chatbot residue, knowledge-limit disclaimers, promotional tone,
  synonym cycling, formatting tells) and the cautions that one sign is weak
  evidence, that several together are stronger, and that over-correcting is a
  sign of its own. Short lists of the flagged words and phrases appear inside
  the regular expressions in `packs/writing_rules.yaml`. All explanatory text is
  written in our own words; no passages were copied.
- Changes: we selected the signs that apply to resumes, cover letters and form
  answers, merged them with the humanizer patterns, turned some into regular
  expressions, and added checks specific to job applications.
- Share-alike: to the extent that `docs/standards/ai-writing-patterns.md` and
  `packs/writing_rules.yaml` are adaptations of the Wikipedia page, those
  adapted portions are also made available under CC BY-SA 4.0. The rest of the
  project is not affected.

## Research summaries

The writing standards in `docs/standards/` also draw on published career
advice and studies about cover letters and applicant tracking systems. Those
sources are summarised in our own words; no text from them is reproduced.
