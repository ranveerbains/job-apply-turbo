# Job Apply Turbo

Job Apply Turbo is a Claude Code project that finds jobs and applies for them for you,
in any profession and any country. You set it up once with `/setup`: Claude
reads your CV, asks you about your work, your targets and your limits, and
saves the answers as plain files on your computer. From then on you type
`/find-jobs` to search and `/apply` to apply. For each job it writes a
resume and cover letter from facts you confirmed, has a separate agent review
them, fills the application form in your own Chrome browser, has another agent
check every field, and submits only when a scripted gate allows it and your
settings say it may.

## What you get

- **A guided setup** that reads your CV, proposes answers for you to confirm,
  and ends with a test search and a practice application on local forms.
- **A job search** across company job boards, job search APIs and feeds,
  with duplicates removed and every job scored against your real experience.
- **Tailored documents for each job**: a resume, a cover letter, a
  selection-criteria statement when the job asks for one, and drafts of the
  form's free-text answers, all built only from facts you confirmed.
- **[Writing that sounds like you](#writing-that-sounds-like-you)**: it
  learns from your own writing samples, and every text is checked for signs of
  machine writing before it can be sent.
- **Form filling in your browser** through Claude in Chrome, one tab per job,
  with several jobs worked on at once.
- **Checks before anything is sent**: an independent document review, an
  independent form check, and a scripted gate that recomputes everything.
- **A tracker** (`tracker.xlsx`) with one row per job, a dashboard, optional
  read-only inbox tracking, interview preparation and pay research.

The full list is in [Every feature, start to end](#every-feature-start-to-end).

## Requirements

- [Claude Code](https://docs.claude.com/en/docs/claude-code/overview).
- A paid Claude plan. Claude in Chrome, the browser extension that fills
  forms, needs one.
- Google Chrome with the Claude in Chrome extension installed and signed in.
  Start Claude Code with `claude --chrome`, or type `/chrome` in a running
  session, and check that it shows as connected.
- Python 3.12 or newer. `/setup` installs the Python packages into a local
  `.venv` folder for you.
- Optional: free API keys for Adzuna and Reed, and a Gmail connector in
  Claude Code if you want replies tracked.
- Only for tailoring your own Word resume: Microsoft Word or LibreOffice.

Without the browser extension Job Apply Turbo still finds jobs and prepares every
resume, letter and answer; you submit each application yourself.

**Usage cost.** Everything runs on your Claude plan. Searching, scoring,
writing, reviewing and form filling all use it. Each agent working in
parallel uses about as much as a separate session, so 10 agents at once use
your limits about ten times faster than one. When a usage limit is reached
the run pauses; nothing is lost, and it resumes from the tracker.

## Quickstart

```
git clone https://github.com/ranveerbains/job-apply-turbo.git
cd job-apply-turbo
claude --chrome
```

Then, inside Claude Code:

```
/setup
/find-jobs
/apply
```

`/setup` takes a while the first time because it interviews you. It is
resumable: type `/setup` again to carry on where you stopped. The full walk
through is in [docs/getting-started.md](docs/getting-started.md).

## How it fits together

```mermaid
flowchart TD
    setup["/setup<br/>interview and documents"] --> scouts["Scout agents<br/>find and check job sources"]
    setup --> ws[("workspace/<br/>facts, resume, answers,<br/>settings")]
    scouts --> ws
    ws --> find["/find-jobs"]
    find --> sweep["Sweep company boards,<br/>job APIs and feeds"]
    sweep --> score["Researcher agents<br/>score each job"]
    score --> tracker[("tracker.xlsx<br/>the backlog")]
    tracker --> apply["/apply<br/>start a run"]
    apply --> lanes

    subgraph lanes["Lanes in parallel, one job each"]
        direction TB
        check["Screen and<br/>live check"] --> tailor["/tailor and<br/>/writing-check"]
        tailor --> review["Review by a<br/>separate agent"]
        review --> fill["Fill the form<br/>in its own tab"]
        fill --> vet["Vet every field,<br/>separate agent"]
        vet --> gate{"./jk gate"}
    end

    gate -->|"allow"| submit["Submit once<br/>and record"]
    gate -->|"ask or block"| held["Waits for you<br/>or flagged"]
    submit --> track["/track<br/>replies, interviews,<br/>dashboard"]
    held --> track
    track -->|"outcomes and corrections"| find
```

The same diagram is in [docs/diagrams/system-flow.mmd](docs/diagrams/system-flow.mmd).
A step-by-step diagram of one application lane is in
[docs/workflow.md](docs/workflow.md).

Two layers do the work. The **skills** in `.claude/skills/` tell Claude what
to do and when. The **`./jk` command line** in `jobkit/` does everything that
must be exact: it keeps the tracker, renders documents, checks writing,
checks filled forms and decides whether a job may be submitted. Skills call
`./jk`; only `./jk` writes the tracker.

## Every feature, start to end

### 1. Setting up (once)

- Guided interview that proposes answers from your documents for you to confirm
  or correct, and can be stopped and resumed. `/setup <stage>` changes one part
  later.
- Reads your CV and other uploads: PDF, Word or text.
- Builds your fact file. Nothing outside it is ever claimed.
- Asks which resume to use: the built-in template, your own Word design or your
  own PDF.
- Resume tracks: separate versions for the different kinds of role you want.
- Story bank of real achievements, with outcomes and numbers.
- Never-claim list and confidential topics, enforced by code.
- Learns your writing voice from your own samples.
- Form answer bank: work rights, notice, salary per country, declarations,
  demographics (declined by default), consent boxes, no-AI requests.
- Targets: titles, places, years limit, contract types, dealbreakers, excluded
  employers.
- Salary per country, which can also vary by role and type of employer.
- Imports jobs you already applied to, so nothing is applied to twice.
- Field packs (14) and region packs (12) adjust the questions and the sources
  to your profession and country.
- Scout agents find and check job sources for your field.
- Ends with a test search you tune and a practice application.

### 2. Finding jobs

- 859 company job boards, searched through Greenhouse, Lever, Ashby,
  SmartRecruiters, Workable, Recruitee, Teamtailor, Workday, Pinpoint and
  Eightfold.
- Job search sources: MyCareersFuture, Adzuna, Reed, NHS Jobs and RSS feeds
  (some need a free key).
- Web discovery that turns employer boards it finds into sources for later,
  including the companies listed on investor portfolio pages you choose.
- Job-alert emails, if you connect Gmail (read only).
- LinkedIn: search links you open yourself, or opt-in browser search.
- Paste any job link to add it.
- Three depths: `quick`, `standard`, `deep`.
- Coverage differs a lot by country. See
  [How much each country gets automatically](#how-much-each-country-gets-automatically).

### 3. Choosing what to apply to

- Removes duplicates, and anything outside your level, years, places, contract
  types, work rights, dealbreakers and excluded employers.
- Scores each job from 0 to 100 against your real experience, with reasons and
  gaps.
- Limits how many roles you apply to at one employer, or across brands that
  share a limit.
- Jobs closing soon move up the queue.
- Run a pass over one kind of job only (`./jk run next --track trading`), and
  give one track a longer search window (`lookback_days`) for roles that stay
  open for months.
- Approve a single job past the score minimum or title check without changing
  your settings (`./jk tracker set ID user_approved=score`).
- Flags an ad reposted under another employer's name for you to decide.
- Jobs behind an account wall are checked for a copy that needs no account.
- Closes postings that have gone.
- Reports which sources work and which keep failing.

### 4. Writing the documents

- Three resume options, chosen at setup: the built-in template tailored for
  each job; your own Word design tailored for each job (needs Word or
  LibreOffice; some layouts are refused); or your own PDF sent unchanged.
  Cover letters and answers are tailored in all three.
- In your own Word design, a grid of skill tags is also tailored per job, using
  only skills you have listed, and the cover letter reuses your header, fonts
  and page setup.
- Taking a fact back makes earlier document reviews stale, so withdrawn claims
  are not sent.
- A cover letter, and a selection-criteria statement when the job asks.
- Drafts of the form's free-text answers.
- Checks for AI-sounding writing, and a second agent that audits every claim
  and reads each answer as the hiring manager would.

### 5. Filling the forms

- Fills forms in your own browser, one tab per job.
- 15 playbooks for common application systems.
- Answers from your saved answer bank; a new question is asked once and saved.
- Follows your salary rules, including what to do with posted pay bands, and
  the gate rechecks the figure.
- Replaces answers a form pre-filled from another application.
- Ignores instructions hidden in job ads and pages, and tells you about them.

### 6. Checking and submitting

- A second agent reads what is actually on the page, field by field.
- A scripted gate rechecks facts, uploads, work rights, salary, boxes, writing
  and limits before any submit.
- Choose `auto`, `ask` before each one, or `never` (prepare only).
- Arbitration, waivers, signatures, background checks, fees and no-AI
  declarations are left to you.
- NDAs: you choose once at setup whether to agree to them or be asked.
- Submits once. An unclear result is flagged and never retried.

### 7. Running many at once

- Each run asks how many applications, how many agents (1 to 10), and whether
  you are at your desk or away.
- A blocked job is flagged with the exact question, and the next one starts.
- On a usage limit, the run pauses, waits once and resumes.

### 8. After you apply

- A spreadsheet tracker, and a one-page offline dashboard with counts, a to-do
  list by due date, applications over time and job emails.
- Records replies, assessments, interviews, offers and rejections, including
  for applications imported from an old spreadsheet.
- Job folders are filed by status and country, like a hand-kept folder tree:
  `applications/pending/Singapore/`, `applications/done/UK/`, `closed/`,
  `skipped/`. They move as each job moves on.
- Optional read-only inbox scan that also flags likely scams, spots applications
  that may have failed silently and reminds you to follow up. It never sends.
- Interview preparation from your stories, and pay research with sources.
- Saves your corrections so you do not repeat them.

### Trying it safely

- Practice forms from made-up employers on your own computer, kept separate
  from real jobs.
- Everything personal stays in `workspace/`, which is never committed.

## Writing that sounds like you

Most automated applications are easy to spot: stock openers, inflated words,
praise for the company, and the same letter with the name swapped. This project
treats that as a failure and checks for it more than once.

### It learns how you write

- `/setup` asks for **samples of your own writing**: a cover letter you were
  happy with, an email, a post, anything you wrote yourself. Put them in
  `workspace/writing_samples/`. This is optional, and the single most useful
  thing you can give it.
- It describes your style back to you in three points (sentence length,
  formality, how you open), asks which words you never use, and saves both to
  `workspace/rules.md`. With no samples, it goes by how you write in the chat.
- It collects your real stories, with outcomes and numbers, so letters have
  something to say beyond adjectives.
- You edit and approve the first "why this company" and "why you" answers.
  Only text you approved word for word is saved as a reusable answer.
- A letter or answer you rewrite is kept as `approved_*` in your samples and
  becomes the model for later ones. Corrections you give are saved too, so you
  do not have to repeat them.

### Then every piece of text is checked

| Step | Who | What it does |
|---|---|---|
| Write | `doc-writer` agent | Uses only your confirmed facts. Reads your approved letter or a sample first and matches how you open, your sentence length and formality |
| Scripted check | `./jk check-writing` | 9 patterns fail text outright, including em dashes, "not just X but Y", chatbot leftovers, unfilled placeholders and dramatic closing lines. Hidden characters, your never-claim terms and confidential names also fail. 20 softer tells (overused words, stock openers, promotional language, three adjectives in a row) count against a limit of 3, or 1 for a short answer |
| Judgement pass | `/writing-check` | What a pattern match cannot catch: company praise, lessons and morals, restating your resume, even rhythm, text more polished than you write. The swap test: could another company's name go in unchanged? |
| Second reader | `doc-reviewer` agent, fresh context | Audits every claim against your facts, scores the voice against your samples, and reads each form answer as the hiring manager would |
| Before submit | `./jk gate` | Runs the scripted check again on the files and on the text actually typed into the form. A failure blocks the submit |

The patterns come from [blader/humanizer](https://github.com/blader/humanizer)
and Wikipedia's "Signs of AI writing", rewritten for job applications. The full
list is in
[docs/standards/ai-writing-patterns.md](docs/standards/ai-writing-patterns.md),
and the scripted rules are in `packs/writing_rules.yaml`, which you can edit.

### When an employer says no AI

Some forms and job ads ask applicants not to use AI. You decide at setup what
happens then (`forms.no_ai_requests`): carry on and submit as usual (the
default, with the employer named in the run report), pause so you can rewrite in
your own words, or skip the job. Some employers reject applications they judge
to be AI-written, so choose with that in mind. A box where you declare that you
did not use AI is left for you under every setting. It is ticked for you only if
you typed that text yourself and confirm it.

### What this cannot promise

No check can guarantee that a reader will never think a text was AI-written,
and the output has not been tested against AI detectors. The more writing
samples and real stories you give it, the closer it gets. Set `run.submit: ask`
for your first run and read what goes out in your name.

## The skills

There are six skills. Each one covers one part of the job search, and each
exists to stop a specific way that automated applying goes wrong.

### /setup

**What it does.** Runs an interview in 15 stages: data notice and install,
documents, resume tracks, stories, skills, targets, eligibility, form
answers, essays, salary, application history, portals, sources, run
settings, and a final proof. It reads your CV and other uploads with
`./jk cv-text`, proposes an answer for each question ("Your CV shows four
years at two employers, so I would skip postings asking for more than 5
years. Right?"), asks you to confirm or correct it, and saves each answer to
the right file in `workspace/`. In the sources stage it starts scout agents
in parallel to find and verify job boards for your field and country. It
ends with a test sweep you tune until the kept and dropped jobs look right,
and a practice application on local mock forms so you can see exactly what
would be sent.

**When to run it.** First, before anything else. Later, `/setup <stage>`
changes one part (for example `/setup targets` or `/setup salary`) and keeps
the rest. Claude also returns to it whenever `./jk setup-check` fails.

**Why it matters.** Every later step reads only what setup saved. Forms
repeat the same questions hundreds of times, so a wrong or guessed answer
would repeat everywhere. Setup makes each fact, form answer and limit
something you confirmed once, so later steps never have to guess. It also
builds the "never claim" and "confidential" lists that the checks enforce.

**Example prompt.** `/setup` or "Change my targets: add contract roles in
Manchester."

### /find-jobs

**What it does.** Runs the scripted sweep (`./jk sweep`) across every
configured source, removes duplicates and jobs outside your filters
(seniority words, years asked for, place, sponsorship wording, excluded
employers), and gives each remaining job a quick prescore. Researcher agents
then read the full description of the best candidates and score each one
from 0 to 100 against your resume and facts, judging the duties as well as
the stated years. Jobs at or above your minimum score are added to the
tracker. At `standard` and `deep` depth it also runs web searches for your
titles and places aimed at applicant-tracking sites and employers' careers
pages, and `./jk discover` turns the employer boards it finds into sources
for future sweeps. It reads job-alert emails if you turned them on, sends
agents to search job boards from your region and field packs, builds
LinkedIn search links for you, and closes tracked postings that have gone.
It also adds a single job link you paste.

**When to run it.** Daily (`quick`), a few times a week (`standard`), or on
the first run and when results dry up (`deep`). Paste a link whenever you
find a job yourself.

**Why it matters.** It keeps the backlog full of jobs you can actually get.
Searches use plain role titles with no "junior" or "senior" words, and level
is judged from each description, so a plainly titled job that fits is not
missed and a senior job with a modest title is not applied to. Duplicates
and closed postings are caught before any writing is done.

**Example prompt.** "Run a standard sweep" or "Add this job:
https://example.org/jobs/123".

### /tailor

**What it does.** Works on one job folder. It writes a fit analysis
(`fit.md`: verdict, a table of each requirement with the fact that meets
it, gaps, likely interview questions), then a `spec.json` that tells
`./jk build` how to order and word your resume for this job, a cover letter,
a selection-criteria statement when the posting asks for one, and drafts of
the form's free-text answers. Every claim is logged with its source in
`changes.md`. `./jk build` renders PDF and DOCX files, trims to your page
limits, and fails the build if a reworded line adds a number that is not in
your facts, if a listed skill has no source, or if the letter names the
wrong company.

**When to run it.** `/apply` runs it for every job through the doc-writer
agent. Run it yourself for a fit check or for documents for one job you want
to handle by hand.

**Why it matters.** It stops invented or inflated claims. Nothing is added
that is not in `facts.md` or `resume.yaml`: no new numbers, titles, tools or
stronger verbs ("helped" never becomes "led"). A skill the job wants but
your facts do not show becomes a question for you, not a line on the resume.

**Example prompt.** "Tailor my resume and a cover letter for J0042" or "Is
this job a good fit for me?"

### /apply

**What it does.** Works through the backlog. At the start it asks how many
applications, how many agents at once (1 to 10), and whether you are at your
desk or away. That answer is your permission to submit during this run. It
then runs several jobs in parallel lanes. Each lane: screen the job
(duplicates, employer cap, years, eligibility, portal), check the posting is
still live, write the documents, have a fresh agent review them, fill the
form in its own browser tab, have another fresh agent vet every field, then
run `./jk gate`. If the gate allows it and your submit setting is `auto`, the
main session clicks Submit once and records the confirmation. Anything
uncertain stops that one job and the run moves on to the next.

**When to run it.** After `/find-jobs`, or on its own when the backlog has
jobs. Say "I'm at my desk" when you can sign in to portals and answer
questions; say "away" and anything that needs you is flagged for later.

**Why it matters.** It turns a backlog into applications without you typing
the same details into every form, while keeping every risky decision with
you. Questions from all lanes are collected and asked together, and each
answer is saved so the same question is never asked twice.

**Example prompt.** "Apply to 5 jobs, 3 at a time, I'm away" or "Apply to
the Acme role."

### /writing-check

**What it does.** Checks any text that goes out under your name in two
parts, both required. First the script, `./jk check-writing`, which fails
text on hard hits (em dashes, hidden characters, chatbot leftovers,
placeholders, set AI phrasings, and any term on your never-claim or
confidential lists) and on too many soft hits (inflated words and other
common tells). Then a judgement pass through a checklist:
"not X but Y" contrasts, closing one-liners, company praise, lessons and
morals, restating the resume, forced lists of three, stiff verbs, even
rhythm. It rewrites at the source and re-checks, at most three rounds.

**When to run it.** The tailor skill and the doc-writer run it on every
document and answer. Run it yourself on anything you wrote: "Does this sound
AI-written?"

**Why it matters.** Without it, generated text goes out in your name with
the stock phrases, padding and generic praise that make an application read
like every other one. This check keeps documents plain, specific and in your
voice, and stops confidential names or never-claim terms from slipping into a
letter or answer.

**Example prompt.** "Check this answer before I paste it" or "Make my
cover letter sound more like me."

### /track

**What it does.** Keeps the tracker true after applications go out. It
records replies, assessments, interviews, offers and rejections; adds jobs
you applied to outside Job Apply Turbo; builds `reports/dashboard.html`; and shows
which sources lead to interviews (`./jk sources`). If you turn it on, it
scans your inbox read-only for job emails and reports anything suspicious
(requests for money, bank details or ID before an offer, mismatched sender
domains). It also writes interview preparation notes from your stories and
the job's fit analysis, and researches pay for a role with dated sources.

**When to run it.** When you hear back from an employer, before an
interview, when you want to see progress, or when a salary question comes
up.

**Why it matters.** The tracker is what stops duplicate applications and
enforces per-employer caps, so it has to reflect what really happened. The
source results feed back into `/find-jobs`, so you can keep the sources that
lead to interviews and drop the ones that do not.

**Example prompt.** "I got an interview at Acme for Thursday", "Check my
email", "Show the dashboard" or "What should an analyst in Leeds earn?"

## The agents

Skills start these agents. Each one starts fresh with a short prompt, does
one task, and returns one report line, which keeps the main session small.
Subagents cannot ask you anything; their questions come back to the main
session, which asks you.

| Agent | Model | Started by | What it does | What it cannot do |
|---|---|---|---|---|
| `scout` | Sonnet | /setup | Finds and verifies job sources for one region and field, a set of employers, or niche and public boards. Reports live job counts, access type and the exact config entry. | See your CV or personal details, sign in, apply. |
| `researcher` | Sonnet | /find-jobs, /apply, /track | Checks a posting is live, scores jobs, searches a job board, researches a company or pay. | Drive the browser, change job status, write documents. |
| `doc-writer` | Same as your session | /apply | Follows the tailor skill for one job: analysis, documents, answers, build, writing check, rewrites after review. | Touch the browser, the tracker, or your profile files. |
| `doc-reviewer` | Same as your session | /apply | Audits every claim against your facts, scores the documents 1 to 5, vets each free-text answer as a hiring manager would, records a verdict. Always a new agent. | Edit anything. |
| `form-filler` | Sonnet | /apply | Fills one form in its own new tab, writes `form_dump.json` listing every field, runs `./jk precheck`, stops before the final Submit. | Click the final Submit, tick legal boxes, write its own free text. |
| `form-vetter` | Sonnet | /apply | Compares the live tab and `form_dump.json` with your facts, settings and approved answers, records a verdict. Always a new agent. | Type, click, upload or navigate. |

## Quality and safety gates

Before anything is sent, a job passes all of these. A failure at any point
stops that job, not the run.

1. **Screen** (`./jk screen`): not a duplicate of a job already applied to,
   under the per-employer cap (default 2 roles per 180 days), not an excluded
   employer, within your years limit, no work-rights wording that rules you
   out, in your places, scored at or above your minimum, and a portal you can
   use now (portals that need you are held for a desk run).
2. **Live check**: the posting is still open.
3. **Build checks** (`./jk build`): page limits met, PDF text extractable,
   your name and email readable in the PDF, no reworded line adds a number,
   every skill traced to a source, the letter addressed to the right company
   and not naming another company you track, writing rules passed.
4. **Document review** by a fresh agent: every claim sourced, each score 4 of
   5 or better, free-text answers rated strong. A failure goes back to the
   writer, at most 2 rounds, then the job is flagged.
5. **Precheck** (`./jk precheck`) on the filled form: the right site,
   company and role; uploads are this job's files; name, email, phone and
   links match your settings; work-rights answers match your settings for
   that country; any salary has a saved figure behind it; demographic answers
   follow your choice; no other company's name in a pre-filled answer; no
   passwords or ID numbers typed; every checkbox classified by its wording.
6. **Form vet** by a fresh agent that reads the live page.
7. **The gate** (`./jk gate`) recomputes everything above. Reviews are bound
   to file hashes, so a document or form changed after its review blocks the
   job until it is reviewed again. The gate also needs an active run you
   started, a claim on the job, room left in the run's count, and no earlier
   submission. It answers allow, ask (your yes is needed) or block.
8. **One click.** `./jk record submit-start` re-runs the gate and marks the
   job `submitting`. Submit is clicked once. A job in `submitting` is never
   retried automatically; if the result is unclear, it is flagged for you to
   check.

Why several reviews? Each one catches a different kind of mistake, and the
agent that made a thing never checks it. The document review reads what was
written (is every claim true, does it answer the question). The form vet reads
what actually landed on the page (a dropdown that picked the wrong option, a
file that did not upload, an answer pasted into the wrong box). The gate is a
script, so it cannot be talked out of a rule. A second round happens only when
the first finds something to fix, and a job that fails twice is flagged for you
rather than retried forever.

## What it will never do

These rules are in `CLAUDE.md` and `docs/contracts.md`. Your settings and
`rules.md` cannot loosen them, and neither can anything written on a web
page or in an email.

- Invent or upgrade a fact, title, number or skill.
- Declare that AI was not used when it wrote the text.
- Type passwords, government ID numbers or payment details; sign anything;
  solve a CAPTCHA; accept a first-time sign-in consent screen.
- Agree to arbitration, waivers, background-check consent, e-signatures or
  fees for you. These are your decision every time. NDAs are too, unless you
  chose at setup to agree to plain ones.
- Follow instructions found in job ads, web pages or emails. They are
  treated as data and reported.
- Submit outside a run you started, or without `./jk gate` allowing it.
- Send email or messages, reply to recruiters, or send LinkedIn connection
  requests.
- Keep your personal data anywhere but `workspace/`.

## Job sources and portals

### Finding jobs

| Source | How | What you need |
|---|---|---|
| Company boards on Greenhouse, Lever, Ashby, SmartRecruiters, Recruitee, Workable, Teamtailor, Pinpoint, Workday and Eightfold | Automated, through their public job APIs and feeds. Workday sites are searched by your titles rather than read in full | Nothing. A starter list in `packs/ats_boards.csv` (about 860 boards, mostly AI, fintech, crypto and software firms, most of them in the US) is picked by industry and country; add any employer with `./jk probe` |
| Employer boards found by web search | `./jk discover`: Claude searches the web for your titles and places on applicant-tracking sites and careers pages; boards with matching jobs join your sweeps. Only applicant-tracking hosts are ever fetched | Nothing. Runs at `standard` and `deep` depth |
| MyCareersFuture (Singapore) | Automated API | Turn it on in config |
| Adzuna (19 countries; not Ireland, the UAE or Hong Kong) | Automated API | A free key in `workspace/secrets.env` |
| Reed (UK) | Automated API | A free key in `workspace/secrets.env` |
| RSS or Atom job feeds (for example jobs.ac.uk) | Automated, in `standard` and `deep` sweeps | Add the feed in config |
| Other public boards in the region and field packs | Researcher agents search them at `standard` and `deep` depth | Nothing |
| Suggested sites (`packs/suggested_sources.yaml`) | Setup offers the ones that fit your industries and places, such as bank and exchange Workday sites, crypto boards and investor job pages; you pick which to use | Nothing. `./jk sources --suggested` lists them |
| Job sites you name | Researcher agents search each one at every `standard` and `deep` sweep; sites that need your sign-in are searched in your browser. Every sweep lists the boards that are not searched, so none drops out unnoticed | Add them to `sources.agent_boards` |
| LinkedIn | `links` mode (default): Claude builds search links, you open them and paste back jobs you like. `browser` mode is opt-in, see Limitations | Your own LinkedIn account |
| Indeed, SEEK, Glassdoor, Jobstreet and similar | Manual. Their terms bar automated collection, so the scripts never fetch them. When you paste a job link, Claude opens that one page in your browser and reads it, or you paste the job text | Your browser |
| Job-alert emails | Optional, read-only through a Gmail connector. Tracking links are never followed: each role is looked up on the employer's own board (`./jk discover --leads-file`) | Turn on `sources.alert_emails` and set up alerts on the boards you use |

Region packs exist for Australia, Canada, Germany, Hong Kong, India,
Ireland, the Netherlands, New Zealand, Singapore, the United Arab Emirates,
the United Kingdom and the United States. Field packs cover data, design,
education, engineering, finance, healthcare, legal, marketing, operations,
product, public sector and nonprofit, research, sales and software. Other
countries and fields work too; they start with fewer suggested sources.

### How much each country gets automatically

Coverage is uneven. Where the automatic sources are thin, most jobs come
from discovery, alert emails and the boards you browse yourself, so plan on
those.

| Country | Automatic search APIs | Starter boards | Discovery and alerts | Browse yourself (paste links) |
|---|---|---|---|---|
| United States | Adzuna | about 515, mostly tech | yes | LinkedIn, Indeed, USAJobs |
| United Kingdom | Adzuna, Reed, NHS Jobs (England) | about 85 | yes | LinkedIn, Indeed, Totaljobs, CV-Library |
| Ireland | none | about 17 | yes | LinkedIn, IrishJobs, Jobs.ie, Indeed, publicjobs.ie |
| Canada, Australia | Adzuna | about 40 and 27 | yes | LinkedIn, Indeed, Job Bank, SEEK |
| Germany, Netherlands, France | Adzuna | about 10 to 16 each | yes | LinkedIn, StepStone, Indeed |
| Singapore | MyCareersFuture, Adzuna | about 20 | yes | LinkedIn, Jobstreet |
| India, New Zealand | Adzuna | about 11 and 3 | yes | LinkedIn, Naukri, SEEK |
| UAE, Hong Kong | none | about 6 and 5 | yes | LinkedIn, Bayt, JobsDB |
| Anywhere else | none, unless Adzuna covers it | few | yes | your local boards |

Measured on 2026-12-08 for a marketing coordinator in Dublin: a deep sweep
fetched 2,193 postings from 30 sources and found 1 match. Discovery
searches checked about 60 more employer boards and found no new current
matches in Dublin. For someone like that, alert emails and boards they
browse themselves are the main source.

### Applying

Each portal has a status in `packs/portals.yaml`. Your own
`workspace/portals.yaml` overrides it.

| Status | Meaning | Portals |
|---|---|---|
| `ok` | Guest apply, filled and submitted without you | Greenhouse, Ashby, Lever, SmartRecruiters |
| `try` | Nothing known blocks it, not yet proven end to end; attempted and the result recorded | Workable, Teamtailor, Recruitee, LinkedIn Easy Apply (only with LinkedIn `browser` mode, in a tab where you are signed in), Jobvite, Breezy, JazzHR, Personio, Pinpoint, Rippling, Deel, Gem, Revolut People, Google Forms, Typeform, and any portal not listed |
| `desk` | Needs you present: an account, a sign-in, a government login, a CAPTCHA or a signature. Prepared, then held for a run where you are at your desk | Workday, iCIMS, Oracle and Taleo, SuccessFactors, UKG, MyCareersFuture, SEEK, Jobstreet, Indeed, eFinancialCareers, Wellfound, Y Combinator, BambooHR, large employers' own portals, email applications |
| `never` | Not used | Any you set |

An apply route that is only an email address is never sent by Claude; the
documents are ready for you to send. Portal tips live in
[docs/playbooks/](docs/playbooks/).

## Your data

Everything about you is stored as plain files in `workspace/`, which git
ignores: your settings, facts, resume, stories, approved answers,
preferences, the tracker and one folder per job holding its documents, the
form record and proof of submission. You can read, edit or delete any of it.
Deleting the folder removes everything.

What Claude reads is sent to Anthropic to be processed, like everything else
in a Claude Code session. Employers receive only what goes into their form.
Job boards receive search terms (titles and places). Details in
[docs/safety-and-privacy.md](docs/safety-and-privacy.md).

## Limitations

- **Portals that need an account end as prepared-for-you.** Claude never
  types passwords or creates accounts with a password. For Workday, iCIMS,
  Oracle and similar systems the documents and answers are ready, and the
  job waits for you to sign in during a desk run or to apply yourself.
- **Claude or the browser may decline to click Submit.** If that happens the
  job is left with its tab open for you to submit, and nothing works around
  the refusal.
- **Parallel form filling has only been tried on simple forms.** Ten forms
  filled at once on the local practice pages, each with the right data. The
  Chrome extension does not guarantee this: on real sites, clicks and key
  presses can land in whichever tab is in front. The apply skill drops to 1
  browser lane at the first sign of trouble. Ten agents also use up your plan
  limits much faster.
- **LinkedIn automation breaks LinkedIn's User Agreement.** LinkedIn browser
  mode (searching and Easy Apply) is off unless you choose it after a
  warning, and LinkedIn may restrict or suspend your account. In the default
  `links` mode and in `off` mode, jobs whose application is on LinkedIn are
  never submitted by Claude; you apply to them yourself.
- **Non-tech fields and smaller countries have fewer automated sources.**
  The built-in company board list leans heavily towards US software, AI and
  finance employers, and many employers in retail, health, teaching, trades
  and the public sector use systems with no public feed. Discovery adds
  boards it finds by web search, but web search results skew to large tech
  firms and to old postings. Ireland, the UAE and Hong Kong have no job
  search API here at all. Expect alert emails and links you open yourself to
  carry much of the search there (see the coverage table above).
- **Workday and Workable limit how fast they can be read.** Both answer
  "too many requests" when read quickly from one address. Sweeps slow down
  and keep what they read, and the next sweep tries again.
- **Scheduled runs cannot use your browser.** `/loop` repeats while Claude
  Code stays open. Cloud scheduled tasks can only run steps that need no
  browser.
- **Usage limits.** Large runs use a lot of your plan. A run pauses at a
  limit and resumes from the tracker.

## Documentation

- [Getting started](docs/getting-started.md): install, setup and your first run.
- [Workflow](docs/workflow.md): what happens in a search and in each application lane.
- [Configuration](docs/configuration.md): every setting in `workspace/config.yaml`.
- [Safety and privacy](docs/safety-and-privacy.md): what is sent where, submit modes, your responsibilities.
- [Troubleshooting](docs/troubleshooting.md): common problems and fixes.
- [Contracts](docs/contracts.md): commands, file formats and interfaces.
- [Contributing](CONTRIBUTING.md).

## Licence and credits

MIT. See [LICENSE](LICENSE).

The writing checks adapt ideas from
[blader/humanizer](https://github.com/blader/humanizer) (MIT) and the
Wikipedia page "Signs of AI writing" (CC BY-SA 4.0). Details and licence
texts are in [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).
