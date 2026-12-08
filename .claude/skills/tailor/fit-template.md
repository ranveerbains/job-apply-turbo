# Template for a job's analysis.md

Write the full fit analysis into the job folder's `analysis.md`, not a
summary. It is for the user and for the reviewers; nothing here goes into the
letter unless it is a sourced fact.

```markdown
# <Company>, <Role> (<place>)

Verdict: Apply | Apply with caveats | Skip  (reason code if Skip)
Track: <track id>
Match: <before>% from the base resume, <after>% after tailoring (rough judgement, not a measurement)

## Eligibility
- Employment type: <type>, fits targets: yes/no
- Years: stated minimum <n or not stated>; duties read <level>; rule applied: <...>
- Work rights for <country>: <from config>; posting says: "<exact sentence or none>"
- Licences, registrations, degree, clearance, language: <required> / <user has, with fact>
- Company cap and earlier applications here: <from screen>

## Requirements
| Requirement | Must or nice | Status | Evidence |
|---|---|---|---|
| <posting line, short> | must | Covered | <fact line or resume bullet id> |
| ... | nice | Partially | <what is there and what is not> |
| ... | must | Gap | <none> |

## Gaps and cautions
<Each gap and how much it matters. Never copied into the letter or answers.>

## Logistics
<Place, work mode, shifts, travel, contract length, salary band if posted, start date.>

## Company notes (for the user only)
<What they do, size or stage, anything relevant to the role. Each with its source URL.>

## Likely interview questions
1. <question> -> story: <stories.md id or "none yet">
2. ...
(at least five, mapped to stories where one fits)

## Ask the user
<Skills or facts that would help but are not in the workspace, as yes/no questions.>
```

## Verdict rules

- Use `score.json` as the starting point. Change the verdict only with a reason
  written in the analysis.
- Skip when a hard stop from `.claude/skills/find-jobs/scoring.md` applies:
  employment type, place, required licence or degree, work rights, a
  dealbreaker, years over the limit, or duties that read senior.
- Apply with caveats when one must-have is Partially met or the level is a
  stretch. The caveat is stated in the analysis, never in the letter.
- When unsure between Apply and Apply with caveats, choose caveats. When
  unsure about Skip, say why in one line and let the reviewer see it.
