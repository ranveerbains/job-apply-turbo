# LinkedIn

LinkedIn has no open job feed. `sources.linkedin.mode` decides what happens:
`off`, `links` (the user opens ready-made searches) or `browser` (Claude runs
the searches in the user's signed-in browser). LinkedIn's terms limit
automated use, so browser mode works at a human pace, only on search pages,
and never sends messages, connection requests or applications outside /apply.

## Search links

Base: `https://www.linkedin.com/jobs/search/?keywords=<kw>&geoId=<id>`

| Parameter | Use |
|---|---|
| `keywords` | one plain role keyword from `sources.linkedin.keywords` or the track titles, URL-encoded |
| `geoId` | from `sources.linkedin.geo_ids`, or `linkedin_geo_id` in `packs/regions/<cc>.yaml`. The free-text `location` parameter is unreliable; use `geoId` |
| `f_TPR` | posted within: `r86400` (1 day), `r604800` (7 days), `r2592000` (30 days); seconds since the last sweep, rounded up |
| `f_JT` | employment type from `targets.employment_types`: `F` full time, `P` part time, `C` contract, `T` temporary, `I` internship; join with `%2C` |
| `f_E` | experience level: `1` internship, `2` entry, `3` associate, `4` mid-senior, `5` director, `6` executive |
| `f_AL` | `true` for Easy Apply only |
| `f_WT` | `2` remote, `3` hybrid, `1` on-site (only if the user limits work mode) |
| `sortBy` | `DD` newest first |
| `start` | paging: 0, 25, 50 ... |

A place with no known geoId: say so in the coverage gaps, and use the
`location` parameter for that place only.

## Three passes per keyword and place

1. **All jobs, newest first**: `f_JT`, `f_TPR`, `sortBy=DD`.
2. **Non-senior levels**: add `f_E=2%2C3%2C4`. Never filter to entry level
   only: many early-career jobs are tagged mid-senior. Drop titles that read
   senior, lead, head or director from the results afterwards, and judge the
   rest by their descriptions.
3. **Easy Apply**: add `f_AL=true`. These can be applied to inside LinkedIn.

## Browser mode (main session only)

- Open the search in a new tab. Check the filter chips on the page show what
  the URL asked for (LinkedIn sometimes drops a filter). If a chip is missing,
  set it on the page and note it.
- Page through results with `start` until the results stop matching or run
  out. Do not stop at page one.
- Read the list compactly: `find` or `get_page_text` on the results list.
  For each card keep title, company, place, posted age and whether it is
  Easy Apply. Long page reads can be cut off; read in parts.
- Skip cards already in the tracker (`./jk add` will tell you) and cards
  clearly out of scope by title.
- Many cards at once: clicking card by card is slow and often misfires.
  Instead write the kept cards as `Company | Role | Place` lines to
  `workspace/discover/leads-linkedin-<date>.txt` and run
  `./jk discover --leads-file <that file> --via linkedin`. It finds each
  employer's own board and adds matching jobs through the sweep filters. Open
  only the cards discover could not place (Easy Apply, or no board found).
- When reading the page with a script, return plain text only. Output that
  holds URLs with query strings can be blocked by the browser tool.
- For each kept card, open the job and find its apply route:
  - **Easy Apply**: add with the LinkedIn job URL (`./jk add <url>`; if that
    returns 4, `get_page_text` and `--jd-file`). /apply submits it only in
    `browser` mode; in `links` or `off` mode it stays the user's to submit
    (/tailor can still prepare documents for it).
  - **External apply button**: follow it once, and add the employer's own
    posting URL, not the LinkedIn one.
  - **No usable route** (no Easy Apply, no external link): add it with
    `--jd-file`, then `./jk tracker status ID parked --code portal --reason
    "LinkedIn only, not on employer site as of <date>"`. Search the employer's
    careers site and ATS (`./jk probe "<Company>"`) for the same role. Found:
    set the apply URL and move it to `backlog`. Not found: it stays parked and
    is searched again next sweep.
- Close each tab when done.

## Links mode

Build the pass-1 and pass-3 links for each keyword and place and give them to
the user as a short list. Ask them to paste back job links they want. Add each
with `./jk add`.

## Report

Per keyword and place: passes run, results seen, jobs added. List every
keyword and place pair not covered and why (no geoId, page failed, not signed
in).
