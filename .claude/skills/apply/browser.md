# Browser: tabs, parallel lanes and the submit click

The browser tools come from the Claude in Chrome extension and are named
`mcp__claude-in-chrome__*`. They may need loading first. Load the ones the
main session needs in one ToolSearch call:

```
select:mcp__claude-in-chrome__tabs_context_mcp,mcp__claude-in-chrome__find,mcp__claude-in-chrome__read_page,mcp__claude-in-chrome__get_page_text,mcp__claude-in-chrome__computer,mcp__claude-in-chrome__tabs_close_mcp,mcp__claude-in-chrome__list_connected_browsers,mcp__claude-in-chrome__select_browser
```

If the tools are missing or report no connection, tell the user to run
/chrome and connect the extension. If more than one browser is connected,
`list_connected_browsers` and `select_browser` once at the start of the run.
Do it before any form tab is open, and never call `select_browser` again during
the run: it can reset the tab group and orphan the tabs other lanes are using.
These tools are not pre-approved in settings: the user sees and approves them.

## One tab per job

- Each form-filler opens its own new tab with `tabs_create_mcp` and works only
  in that tab id. It never touches, reuses or closes another tab.
- Before it fills fields and before every upload it reads the tab's URL and
  checks it is still the job's application page. If not, it stops with
  `BLOCKED wrong tab`.
- It prefers `find`, `read_page` and `form_input`, which act on a tab by id,
  over screenshots, clicks and key presses, which can depend on which tab is
  in front.
- It uploads only files from its own job folder.
- Keep one blank tab open in the browser window. On some setups closing the
  last tab of a group closes the group and other lanes lose their tabs.

## Browser lanes

Steps 7 and 8 (form-filler and form-vetter) use the browser. Concurrent form
filling in several tabs is not guaranteed by the browser extension: clicks,
key presses and screenshots can land in whichever tab is in front.

- Use up to P browser lanes (P is at most 10). Ten forms filled at once has
  worked on simple local forms; real sites with custom widgets are harder.
- If any browser action fails, lands in the wrong tab, or a form-filler reports
  `BLOCKED wrong tab`, drop to 1 browser lane for the rest of the run and carry
  on. Document lanes (steps 3 to 6) can stay parallel.
- Portals with `lanes: serial_by_host` or `serial` in `portals.yaml` never get
  a second tab on the same host at once. `./jk run next` already avoids this.

## Reading back what is on the page

`find`, `read_page` and `get_page_text` often do not show typed text, chosen
files or ticked boxes. Read them with `javascript_tool`, using exactly this
script (it only reads):

```js
(()=>{const cut=v=>{v=String(v);return v.length>300?v.slice(0,300)+' ...(+'+(v.length-300)+' chars)':v};
const out=[...document.querySelectorAll('input,select,textarea')].map(e=>{
  const k=e.name||e.id||e.type; let v;
  if(e.type==='password') v='(not read)';
  else if(e.type==='hidden') return v=e.value.length>80?null:k+' (hidden): '+e.value;
  else if(e.type==='checkbox'||e.type==='radio') v=(e.type==='radio'?e.value+' ':'')+(e.checked?'TICKED':'unticked');
  else if(e.type==='file') v=[...e.files].map(f=>f.name).join(', ')||'no file';
  else if(e.tagName==='SELECT') v=[...e.selectedOptions].map(o=>o.text).join(', ');
  else v=e.value;
  return k+': '+cut(v);
}).filter(Boolean);
document.querySelectorAll('[role=radio],[role=checkbox],[role=switch],[role=option][aria-selected=true]').forEach(e=>
  out.push('['+e.getAttribute('role')+'] '+cut((e.getAttribute('aria-label')||e.textContent||'').trim())+': '+
    (e.getAttribute('aria-checked')==='true'||e.getAttribute('aria-selected')==='true'?'TICKED':'unticked')));
return out.join('\n').replace(/@/g,' [at] ').replace(/[=&?]/g,' ')})()
```

`[at]` stands for `@`, and `=`, `&` and `?` show as spaces (the browser tool
blocks output that looks like a query string). Hidden fields longer than 80
characters (saved page state) are left out, and any value over 300 characters
is cut, so one huge field cannot push the answers out of the result. Lines in
`[brackets]` are custom radio buttons, checkboxes and chosen options that are
not form fields. Custom dropdowns and upload widgets show in `get_page_text`.
If the result is still cut off, read the form one step or section at a time
with `find` and `get_page_text` on that section. A value you cannot see by any
of these routes is unverified, never assumed correct.

## Signing in

At the desk, when several claimed jobs need the user to sign in, open each
one's login page in its own tab together and ask in one message ("Iress, EY,
MyCareersFuture: please sign in"). Start each form-filler as soon as the user
says that portal is done. Sessions time out, so open a sign-in tab only when
its lane is ready for the form.

- The user signs in. Never type a password. "Sign in with Google" (or a
  similar provider) is fine only when it signs into an existing account with
  no consent screen; a first-time "allow access" screen is the user's step.
- A portal that needs a new account is `status: desk, account: required`.
  Away: flag it. At the desk: the user creates the account in the tab, then the
  form-filler continues.
- Codes: an account or login code is the user's. A code that only confirms
  this one application (some ATS email a short code at submit) may be read
  from the inbox by the main session when `inbox.enabled` is true, read-only.
- An apply route that is only an email address (`mailto:`) is never sent by
  Claude. Flag it with code `portal`; the documents are ready for the user to
  send themselves.
- Session timeouts: some portals drop a signed-in session after 20 to 30
  minutes. Fill such forms in one pass and resolve questions before filling,
  not halfway.

## The submit click (main session only)

1. `./jk record ID submit-start` must succeed first.
2. Use the job's tab id from the form-filler report. Check its URL.
3. `find` the final submit button ("Submit", "Submit application", "Apply",
   "Send application"). If more than one could be final, or it is unclear
   whether a button sends the application or only moves to the next step,
   read the page and decide before clicking. Multi-step forms often say
   "Submit" on steps that only advance.
4. Click it once. Wait a few seconds. Read the page with `get_page_text` or
   `find` for confirmation text ("Thank you", "Application submitted",
   "received").
5. Confirmation seen: `./jk record ID submitted --confirmation "<the text>"`,
   then close the tab with `tabs_close_mcp`.
6. A validation error appears instead (a required field, a failed upload):
   nothing was sent. Do not click again. `./jk record ID flagged --reason
   "submit error: <text>"`. At the desk, tell the user; if they want it fixed,
   the form-filler fixes it, a new vetter checks, and the gate runs again.
7. Nothing clear: `./jk record ID flagged --reason "submit unconfirmed"`,
   leave the tab, tell the user to check their email or the portal.

Never click Submit for a job whose gate did not allow it, in a tab you have not
checked, or a second time.

## Tabs at the end

- Submitted: closed at once.
- `ready` (waiting for the user): left open, listed in the final report.
- Flagged or skipped: closed, unless the user is at the desk and wants to
  finish it now.
