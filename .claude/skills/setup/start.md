# Stage: start

## start.disclosure: the data notice

Show this in chat, in these words or close to them, before reading any file:

> **What this tool does with your information**
>
> - **Where it is stored.** Everything about you (your CV, facts, answers,
>   salary figures, the tracker of jobs) is saved as plain files in the
>   `workspace/` folder on this computer. That folder is excluded from git, so
>   it is not uploaded if you publish or share this project. You can read,
>   edit or delete any file in it at any time. Deleting the folder removes
>   everything.
> - **What Claude reads.** To set you up and to write applications, Claude
>   reads the documents you put in `workspace/uploads` and the files in
>   `workspace/`. Like everything else in a Claude Code session, what Claude
>   reads is sent to Anthropic to be processed, under the terms of your Claude
>   plan. Do not put anything in the workspace you are not comfortable with
>   Claude reading.
> - **What goes to employers.** Only what you approve: your resume and letters
>   built from facts you confirmed, and the answers you set here. Nothing is
>   submitted unless your submit setting allows it, and you choose that
>   setting near the end of setup.
> - **What goes to job sites.** Searches send job titles and places to public
>   job boards. Your name and details go only to the employer's own
>   application form.
> - **What Claude never does.** Type your passwords, government ID numbers or
>   payment details; sign anything; accept arbitration, background checks or
>   fees for you (NDAs only if you tell it to); send email or messages; or claim anything you have
>   not confirmed.
> - **Optional connections.** The Chrome extension (to fill forms) and a
>   read-only Gmail connection (to track replies) are off until you turn them
>   on, and you can turn them off again.

Then, in one AskUserQuestion call (the `start.welcome` batch), ask "Continue
with setup?" (options "Yes, continue (recommended)", "I have a question
first") and the browser question below. Answer questions plainly. Record
with `./jk setup-answer start.disclosure` and `start.browser`.

Say once how long it takes: about 40 minutes, about 20 short exchanges, most
of them "here is what I found, is it right?". Stopping is safe; `/setup`
carries on where they left off.

## Install (a step, not a question)

Before the first `setup-answer` (it needs the workspace), run, one after
another, and read the results to the user in plain words:

```
./jk install
./jk init
./jk doctor
```

`install` creates `.venv` and installs the Python packages. `init` creates
`workspace/` and never overwrites anything. `doctor` exits 0 when all is
well, 2 for a config problem, 3 for an environment problem.

On Windows the launcher is `jk.cmd`. If `install` says Python 3.12 or newer is
missing, tell them how to install it for their system and stop until it
works. If `doctor` reports a config problem at this point, it is usually the
empty skeleton; that is expected and the interview fixes it.

## start.browser

Explain:

- Filling application forms uses Claude in Chrome, a browser extension that
  needs a paid Claude plan. Start Claude Code with `claude --chrome`, or type
  `/chrome` in a running session, and check it shows as connected.
- Without it (`run.browser: none`), Claude still finds jobs and prepares every
  resume, letter and answer; the user submits each one by hand.

Ask with AskUserQuestion. Save to `run.browser` (`chrome` or `none`).

## start.permissions: recommended rules

Never edit `.claude/settings.json` or any settings file yourself. The project
already allows the everyday `./jk` commands, web search and file search, and
denies reading `workspace/secrets.env` and Gmail send or delete tools. Claude
Code asks the user before `./jk run start` (their yes to submit), any
`--user-approved`, `./jk add <link>`, `./jk questions <link>` and
`./jk install`, so a job ad cannot start a run or send data to a link of its
choosing. Never suggest an allow rule for those, or for `./jk:*`.

Explain in plain words: Claude Code asks "May I do this?" before most
actions. A permission rule is a standing yes for one kind of action. This is
optional; without rules, setup simply asks more often.

The easiest way, with nothing to type: when Claude asks during setup to edit
a workspace file or read a web page, choose the option "Yes, and don't ask
again" for that kind of action.

The other way, for all of them at once:

1. Type `/permissions` and press Enter.
2. On the Allow tab, choose "Add a new rule".
3. Copy one line from a box below exactly, paste it, press Enter, and when
   asked where to save it, choose this project.
4. Repeat for each line you want, then press Esc.

Fewer prompts during setup and document work (copy each line on its own):

```
Edit(./workspace/**)
Write(./workspace/**)
WebFetch
```

They let Claude edit and create files inside your `workspace/` folder only,
and read public web pages (job postings, company boards).

Only if they want unattended runs with the browser (away from the desk):

```
mcp__claude-in-chrome__tabs_context_mcp
mcp__claude-in-chrome__tabs_create_mcp
mcp__claude-in-chrome__navigate
mcp__claude-in-chrome__get_page_text
mcp__claude-in-chrome__read_page
mcp__claude-in-chrome__find
mcp__claude-in-chrome__form_input
mcp__claude-in-chrome__file_upload
```

Say plainly: these let Claude read pages and fill forms in your browser
without asking each time. Submitting is still controlled by your submit
setting and `./jk gate`, and the risky boxes (arbitration, background
checks, signatures, fees) always come back to you. Leave them out if you
would rather approve browser actions one by one.

Do not suggest allowing all Bash, all MCP tools, or anything outside the
project folder.
