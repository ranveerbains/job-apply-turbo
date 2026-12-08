# Stages: forms, essays, salary

## forms

Education, languages and years of experience were confirmed in the documents
stage. These answers fill the same questions on hundreds of forms, so a wrong
one repeats everywhere.

### One interaction: declarations and consents (`forms.declarations`)

One AskUserQuestion call with up to four questions:

1. **Declarations**, multiSelect, no option pre-selected or recommended.
   The tool allows four options per question, so split it into two
   multiSelect questions in the same call:
   - "Do any of these apply to you?" Non-compete or other restrictive
     covenant / Relatives or a conflict of interest at employers you may
     apply to / Government official or employee, now or before, or a close
     relative who is / None of these
   - "And these?" A criminal conviction a form would require you to declare
     / Disciplinary action, legal proceedings or company directorships /
     None of these
2. **Privacy and accuracy boxes** (`forms.legal_boxes`): recommend
   `tick_required_standard`. Nearly every form has a required privacy box,
   and with `ask` each one holds the application until they answer.
   Arbitration, waivers, background-check consent, e-signatures and fees are
   never ticked for them, whatever they choose here.
3. **NDAs** (`forms.nda_boxes`): ask once whether to agree to plain NDA and
   confidentiality boxes from now on or be asked each time. Recommend neither;
   it is their legal promise.
4. **Diversity questions** (`forms.demographics`): "prefer not to say" to
   all, or their own answers. Both options neutral, neither recommended.

AI screening consent (default: ask each time) is shown as a default in the
same message.

Recording declarations: never assume. Write each of the five to answers.yaml
`questions` (`non_compete`, `relatives`, `government`, `convictions`,
`disciplinary`) only from what they picked. Ticked means yes: ask the detail
(for convictions never draft details; record that each such question goes to
them). Unticked means no only when they ticked "None of these" for that
question, or confirmed the read-back ("So: non-compete yes, the other four
no?"). Not sure about a non-compete: record "check contract", and each such
form question is flagged. `./jk setup-answer forms.declarations` refuses until
all five are in answers.yaml. Compulsory military service is usually not
government employment; when a form bundles them, read its wording and ask.

Diversity answers: if they choose `provide`, ask category by category
(`forms.demographic_answers`), accept "prefer not to say" for any one, and
record sub-types and what to tick when several options are allowed. Option
names differ by country, so a category may hold a list of the wordings they
accept (`race: [Asian, Indian]`); record only wordings they gave. Never
push or comment. Nothing is defaulted: until they answer, every diversity
field on a form goes to them.

### Optional, later ("go deeper")

Offered at the end of setup, or asked the first time a form needs them:
military service and veteran status ("veteran" on US forms has a legal
meaning), marketing boxes (default: not ticked), the "how did you hear"
fallback (default "Company website"; the truth is the board where the job was
found), anything a background check would show that needs explaining,
adjustments for the recruitment process, referees (ask them first; tag
details `[form]`), products they really use ("have you used our product?" is
yes only for those), optional form sections (default: fill), value-only or
sentence answers. "Have you worked or applied here before" is answered from
the tracker and facts.md. Other offers and deadlines change over time, so they
are never stored as a fixed answer.

## essays

Two essays are required now: `why_company` and `why_you`. Show both drafts
in one message, with the voice summary above them, and take edits. Every other
essay and the behavioural answers are optional: offered at the end ("go
deeper") or drafted the first time a form or interview asks, then shown for
approval and saved to answers.yaml like these. Never save an essay they have
not approved word for word.

1. Voice. Read `workspace/writing_samples` (or, if there are none, how they
   write in this chat) and describe their style in three plain points
   (sentence length, formality, how they open). Ask for words or phrases they
   never use. Save to rules.md under Writing. Tone: confident and
   matter-of-fact, never self-deprecating, never inflated.
2. For each essay, draft 120 to 200 words from stories.md and facts.md
   only, in their voice:
   - why_company: a reusable frame. What they look for in an employer and how
     each company is researched (its product, users, way of working). No
     recited company facts, launches or funding news.
   - why_role, why_you: lead with what they deliver, then the proof.
   - behavioural: conflict, mistake, pressure, teamwork. Ask how they actually
     handled each; use their method, in their words.
   - experience, project, ai_use, career_goals when they apply. ai_use only
     from what they really do with AI tools.
3. Check every draft: `./jk check-writing <draft file> --kind answers`, or the
   /writing-check skill. Fix and re-check before showing it.
4. Show the draft, take edits, show again. Save with `approved: <date>` only
   when they say it is right.

Write drafts to a scratch file outside `workspace/` only if they hold nothing
personal; otherwise draft in `workspace/answers_drafts.md` and delete it when
done.

## salary

One interaction (`salary.pay`): for each target country the expected figure
and the floor, in the region pack's `currency` and `salary_period`, and the
band rule; "ask me" when a whole band is under the floor is shown as the
default. One figure per country is enough; most people stop there.

Offer research before they answer: "Would you like me to research what this
role pays at your level in <city>, with sources?" If yes, follow
`.claude/skills/track/salary-research.md` with a researcher agent: at least
three dated sources, base separate from total pay, a low, middle and high for
their level, and a proposal they accept or change. Never present research as
a certainty.

Then:
- Posted band rule (`salary.band_rule`): `midpoint` (default: the band's
  middle when that is above their figure, else their figure), `figure`
  (always their own figure, even under a higher band) or `top`. Explain the
  trade-off: under the band leaves money behind, far above can screen them
  out. A band that tops out under their figure but over the floor always gets
  its top.
- Rounding: if they want a band's middle rounded up (to the nearest 1,000 a
  year, or 100 a month), save `round_to` under that market.
- Band entirely under the floor: `salary.below_band` (apply asking the top,
  ask them, or skip).
- Base or total pay when a field does not say (rules.md).
- Current salary: optional. Never estimated or invented. If they have none or
  prefer not to share, `current: null`, and forms get "prefer not to say" or
  are flagged. Some places restrict employers from asking.
- Field extras: sales base and on-target earnings, Australian superannuation,
  Dutch holiday allowance, Indian current and expected CTC. These appear as
  pack questions when they apply.

Finer figures (`salary.rows`, optional, offered after the main figures): "Does
your figure change with the kind of role or the kind of employer, for
example a different resume track, or start-ups against large firms or the
public sector?" If no, record `--value no` and move on. If yes:
- Company types: short ids, each with a `means` sentence a stranger could
  apply from a job posting (size, ownership, sector), and optionally
  `companies:` the user names outright. A named company always takes that
  type; anything else is classified per job, with the evidence recorded.
- Rows under the market: `{track: <tracks id>, company_type: <id>,
  expected: N, floor: N}`, with either key or both. The most specific row
  that fits a job wins; the first listed wins a tie; no row fits, the
  market's own figure is used. Offer the same research for each row.
- `salary.no_row`: when a market has rows and none fits a job, use the
  market's figure (`use_expected`, default) or stop and research one
  (`ask`).
- Run `./jk setup-check --stage salary`: it rejects a row naming an unknown
  track or company type, or repeating another row.

Save each country as:

```
"GB": {currency: GBP, period: year, expected: 46000, floor: 40000, current: null}
```

With rows (optional):

```
salary:
  company_types:
    public: {means: "Government bodies and publicly funded services", companies: []}
  markets:
    "GB":
      currency: GBP
      period: year
      expected: 46000
      floor: 40000
      current: null
      rows:
        - {company_type: public, expected: 43000, floor: 39000}
```
