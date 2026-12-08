'use strict';
/* Draws the dashboard from the JSON block. Every value from the tracker or the inbox becomes a text node
   (never HTML), links must be http(s), and the page's Content-Security-Policy runs only this script. */
(function () {
const DATA = JSON.parse(document.getElementById('jk-data').textContent);
const D = DATA.rows || [], INBOX = DATA.inbox, MANUAL = DATA.manual || [], TRACKS = DATA.tracks || [];
const $ = s => document.querySelector(s), $$ = s => Array.from(document.querySelectorAll(s));
const SVG = 'http://www.w3.org/2000/svg';
const safeUrl = u => /^https?:\/\//i.test(String(u || '')) ? String(u) : '';

function h(tag, props, ...kids) {
  const svg = tag.startsWith('svg:');
  const el = svg ? document.createElementNS(SVG, tag.slice(4)) : document.createElement(tag);
  for (const [k, v] of Object.entries(props || {})) {
    if (v == null || v === false) continue;
    if (k === 'on') for (const [ev, fn] of Object.entries(v)) el.addEventListener(ev, fn);
    else if (k === 'style') for (const [p, val] of Object.entries(v)) el.style.setProperty(p, val);
    else if (k === 'href') { const u = safeUrl(v); if (u) { el.setAttribute('href', u); el.setAttribute('target', '_blank'); el.setAttribute('rel', 'noopener noreferrer'); } }
    else el.setAttribute(k, v === true ? '' : String(v));
  }
  for (const kid of kids.flat(Infinity)) {
    if (kid == null || kid === false || kid === '') continue;
    el.append(kid instanceof Node ? kid : document.createTextNode(String(kid)));
  }
  return el;
}
const put = (sel, ...kids) => { const el = typeof sel === 'string' ? $(sel) : sel; el.replaceChildren(...kids.flat(Infinity).filter(k => k != null && k !== '')); return el; };
const link = (url, label) => safeUrl(url) ? h('a', { href: url }, label) : h('span', null, label);

/* ---------- dates: the browser's today, so overdue stays right after the page was built ---------- */
const DAY = 864e5, now = new Date();
const TODAY = [now.getFullYear(), String(now.getMonth() + 1).padStart(2, '0'), String(now.getDate()).padStart(2, '0')].join('-');
const t0 = Date.parse(TODAY + 'T00:00:00Z');
const dnum = d => Math.round((Date.parse(d + 'T00:00:00Z') - t0) / DAY);
const iso = n => new Date(t0 + n * DAY).toISOString().slice(0, 10);
const fmt = (d, o) => new Date(d + 'T00:00:00Z').toLocaleDateString(undefined, Object.assign({ timeZone: 'UTC' }, o || { weekday: 'short', day: 'numeric', month: 'short' }));
const plural = (n, w) => `${n} ${w}${n === 1 ? '' : 's'}`;
const rel = d => { const n = dnum(d); return n < 0 ? `overdue by ${plural(-n, 'day')}` : n === 0 ? 'today' : n === 1 ? 'tomorrow' : `in ${n} days`; };
const ago = d => { const n = -dnum(d); return n <= 0 ? 'today' : n === 1 ? 'yesterday' : `${n} days ago`; };

/* ---------- groups and views ---------- */
const SENT = ['submitting', 'applied', 'interviewing', 'offer', 'rejected', 'withdrawn'];
const QUEUED = ['backlog', 'claimed', 'ready'], ASIDE = ['parked', 'skipped', 'closed'];
const isSent = r => SENT.includes(r.status);
const DOING = ['interview', 'assessment', 'offer', 'action'];
const VIEW = {
  all: { l: 'All', f: () => true },
  sent: { l: 'Sent', f: isSent },
  waiting: { l: 'Waiting to hear', f: r => r.status === 'applied' && (r.kind === '' || r.kind === 'waiting') },
  assessed: { l: 'Assessments (unique roles)', f: r => !!r.assess },
  interviewed: { l: 'Interview processes (unique roles)', f: r => r.intv },
  todo: { l: 'Has a to-do', f: r => DOING.includes(r.kind) },
  offers: { l: 'Offers', f: r => r.status === 'offer' },
  rejected: { l: 'Rejected', f: r => r.status === 'rejected' },
  queued: { l: 'Queued', f: r => QUEUED.includes(r.status) },
  blocked: { l: 'Blocked (flagged)', f: r => r.status === 'flagged' },
  aside: { l: 'Parked, skipped, closed', f: r => ASIDE.includes(r.status) },
};
const KIND = { interview: { l: 'Interview', c: 'var(--good)', o: 0 }, offer: { l: 'Offer', c: 'var(--good)', o: 0 },
  assessment: { l: 'Assessment', c: 'var(--serious)', o: 1 }, action: { l: 'Action needed', c: 'var(--warn)', o: 2 },
  blocked: { l: 'Blocked', c: 'var(--crit)', o: 3 }, waiting: { l: 'Waiting', c: 'var(--s7)', o: 4 } };
const byUrgency = (a, b) => String(a.due || '9999').localeCompare(String(b.due || '9999')) || KIND[a.kind].o - KIND[b.kind].o || a.company.localeCompare(b.company);
const DO = D.filter(r => DOING.includes(r.kind)).sort(byUrgency);
const OVER = DO.filter(t => t.due && dnum(t.due) < 0), WEEK = DO.filter(t => t.due && dnum(t.due) >= 0 && dnum(t.due) <= 7);
const LATER = DO.filter(t => t.due && dnum(t.due) > 7), NODATE = DO.filter(t => !t.due);
const WAIT = D.filter(r => r.kind === 'waiting').sort(byUrgency), BLOCK = D.filter(r => r.kind === 'blocked').sort(byUrgency);
const PAL = ['var(--s1)', 'var(--s2)', 'var(--s3)', 'var(--s4)', 'var(--s5)', 'var(--s6)', 'var(--s7)', 'var(--s8)'];

/* ---------- state ---------- */
const BLANK = { view: '', track: '', company: '', country: '', status: '', source: '', day: '', week: '', q: '', aside: false, limit: 60 };
const S = Object.assign({}, BLANK);
const LBL = { view: 'View', track: 'Track', company: 'Company', country: 'Country', status: 'Status', source: 'Source', day: 'Sent on', week: 'Sent in week of', q: 'Search' };
let PERIOD = '7', PAGE = 'overview';
try { PERIOD = localStorage.getItem('jkDashPeriod') || '7'; } catch (e) { /* file pages may block storage */ }
function pass(r) {
  if (S.view && !VIEW[S.view].f(r)) return false;
  if (!S.aside && S.view !== 'aside' && ASIDE.includes(r.status) && !S.company) return false;
  for (const f of ['track', 'company', 'country', 'status', 'source']) if (S[f] && r[f] !== S[f]) return false;
  if (S.day && r.applied !== S.day) return false;
  if (S.week && !(r.applied >= S.week && r.applied <= iso(dnum(S.week) + 6))) return false;
  if (S.q && ![r.company, r.role, r.location, r.country, r.status, r.stage, r.next, r.reason, r.track, r.source, r.id].join(' ').toLowerCase().includes(S.q)) return false;
  return true;
}
const count = (rs, fn) => { const m = new Map(); rs.forEach(r => { const k = fn(r); m.set(k, (m.get(k) || 0) + 1); }); return m; };
function go(page, filters) {
  if (filters) { Object.assign(S, BLANK, filters); $('#q').value = ''; $('#faside').checked = S.aside; }
  PAGE = page; if (location.hash !== '#' + page) history.replaceState(null, '', '#' + page); window.scrollTo(0, 0); draw();
}
const toApps = filters => () => go('apps', filters);

/* ---------- overview ---------- */
function drawKpis() {
  const n = f => D.filter(f).length;
  const sent = n(isSent), queued = n(VIEW.queued.f), blocked = n(VIEW.blocked.f), aside = n(VIEW.aside.f);
  const T = [
    ['Jobs tracked', D.length, 'var(--base)', 'Every role found and screened', toApps({ view: 'all', aside: true })],
    ['Applications sent', sent, 'var(--s1)', 'Submitted to the employer', toApps({ view: 'sent' })],
    ['Waiting to hear', n(VIEW.waiting.f), 'var(--s7)', 'Sent, no reply yet', toApps({ view: 'waiting' })],
    ['Assessments', n(VIEW.assessed.f), 'var(--serious)', `Unique roles: ${n(r => r.assess === 'done')} done, ${n(r => r.assess === 'pending')} pending`, toApps({ view: 'assessed' })],
    ['Interviews', n(VIEW.interviewed.f), 'var(--good)', `Unique roles: ${n(r => r.status === 'interviewing')} active now`, toApps({ view: 'interviewed' })],
    ['Offers', n(VIEW.offers.f), 'var(--good)', 'Waiting for your decision', toApps({ view: 'offers' })],
    ['Rejected', n(VIEW.rejected.f), 'var(--crit)', 'Said no', toApps({ view: 'rejected' })],
    ['Your to-dos', DO.length, 'var(--warn)', `${OVER.length} overdue, ${WEEK.length} in the next 7 days`, () => go('todo')],
    ['Queued', queued, 'var(--s3)', 'Found and waiting to be applied to', toApps({ view: 'queued' })],
    ['Blocked on you', blocked, 'var(--crit)', 'Flagged: needs your answer or account', toApps({ view: 'blocked' })],
    ['Set aside', aside, 'var(--base)', 'Parked, skipped (not a fit) or closed', toApps({ view: 'aside', aside: true })]];
  put('#kpis', T.map(([label, value, color, note, fn]) => h('button', { class: 'kpi', style: { '--c': color }, on: { click: fn } },
    h('b', null, value), h('span', null, label), h('small', null, note))));
  const other = D.length - sent - queued - blocked - aside;
  put('#recon', h('b', null, D.length), ' tracked = ', h('b', null, sent), ' sent + ', h('b', null, queued), ' queued + ',
    h('b', null, blocked), ' blocked + ', h('b', null, aside), ' set aside', other ? ` (+ ${other} other)` : '', '.');
}
function drawPeriod() {
  $$('#period button').forEach(b => b.classList.toggle('on', b.dataset.n === PERIOD));
  const sentRows = D.filter(r => isSent(r) && r.applied), weekly = PERIOD === 'w';
  const N = weekly ? 12 : +PERIOD || 7, span = weekly ? 7 : 1;
  const monday = weekly ? -((new Date(t0).getUTCDay() + 6) % 7) : 0;
  const starts = []; for (let i = N - 1; i >= 0; i--) starts.push(iso(monday - i * span));
  const inBucket = (r, s) => r.applied >= s && r.applied <= iso(dnum(s) + span - 1);
  const c = starts.map(s => sentRows.filter(r => inBucket(r, s)).length);
  const total = c.reduce((a, b) => a + b, 0);
  const prevStart = iso(dnum(starts[0]) - N * span), prev = sentRows.filter(r => r.applied >= prevStart && r.applied < starts[0]).length;
  const best = c.indexOf(Math.max(...c)), mx = Math.max(1, ...c), unit = weekly ? 'week' : 'day';
  const delta = total - prev;
  put('#pstats',
    h('div', null, h('b', null, total), h('span', null, 'sent'), (total || prev) ? h('span', { class: 'delta' + (delta > 0 ? ' up' : '') }, `${delta >= 0 ? '+' : ''}${delta} vs the previous ${N} ${unit}s`) : null),
    h('div', null, h('b', null, (total / N).toFixed(1)), h('span', null, `per ${unit}`)),
    h('div', null, h('b', null, c[best] || 0), h('span', null, `best ${unit}` + (c[best] ? ` (${fmt(starts[best], { day: 'numeric', month: 'short' })})` : ''))),
    h('div', null, h('b', null, c.filter(Boolean).length), h('span', null, `active ${unit}s`)));
  put('#chart', starts.map((s, i) => h('button', { class: 'col' + ((weekly ? S.week : S.day) === s ? ' on' : ''),
    title: `${weekly ? 'Week of ' : ''}${fmt(s)}: ${c[i]} sent`,
    on: { click: toApps(weekly ? { view: 'sent', week: s } : { view: 'sent', day: s }) } },
    h('i', null, c[i] || ''), h('u', { style: { height: (c[i] / mx * 100) + '%' } }))));
  put('#xl', starts.map((s, i) => h('span', null, N <= 7 ? fmt(s, { weekday: 'short', day: 'numeric' })
    : (weekly ? (i % 2 === 0 || i === N - 1) : (i % 5 === 0 || i === N - 1)) ? fmt(s, { day: 'numeric', month: 'short' }) : '')));
  const end = iso(dnum(starts[N - 1]) + span - 1);
  const inP = sentRows.filter(r => r.applied >= starts[0] && r.applied <= end).sort((a, b) => b.applied.localeCompare(a.applied) || a.company.localeCompare(b.company));
  const g = new Map(); inP.forEach(r => { if (!g.has(r.applied)) g.set(r.applied, []); g.get(r.applied).push(r); });
  put('#sentlist', g.size ? [...g].map(([d, rs]) => h('div', null, h('div', { class: 'd' }, `${fmt(d)} · ${rs.length}`),
    h('div', { class: 'l' }, rs.map(r => h('span', null, h('b', null, r.company), ' · ', r.role, r.status === 'rejected' ? h('span', { class: 's' }, ' (rejected)') : null)))))
    : h('div', { class: 'empty' }, 'Nothing sent in this period.'));
}
function bars(el, pairs, onPick, max) {
  const top = pairs.slice(0, max || pairs.length), mx = Math.max(1, ...top.map(p => p[1]));
  put(el, top.length ? top.map(([label, v]) => h('button', { class: 'bar', title: `${label}: ${v}`, on: { click: () => onPick(label) } },
    h('span', { class: 'n' }, label), h('span', { class: 't' }, h('u', { style: { width: (v / mx * 100) + '%' } })), h('span', { class: 'v' }, v)))
    : h('span', { class: 's' }, 'Nothing yet.'));
}
const sorted = m => [...m].sort((a, b) => b[1] - a[1] || String(a[0]).localeCompare(String(b[0])));
function drawFunnel() {
  const n = f => D.filter(f).length;
  const st = [['Sent', n(isSent), { view: 'sent' }], ['Waiting to hear', n(VIEW.waiting.f), { view: 'waiting' }],
    ['Assessments', n(VIEW.assessed.f), { view: 'assessed' }], ['Interviews', n(VIEW.interviewed.f), { view: 'interviewed' }],
    ['Offers', n(VIEW.offers.f), { view: 'offers' }], ['Rejected', n(VIEW.rejected.f), { view: 'rejected' }]];
  const byLabel = Object.fromEntries(st.map(s => [s[0], s[2]]));
  bars('#funnel', st.map(s => [s[0], s[1]]), l => go('apps', byLabel[l]));
}
function donut(el, field, rs, order) {
  const c = count(rs, r => r[field]), keys = order.filter(k => c.get(k));
  const tot = keys.reduce((s, k) => s + c.get(k), 0), R = 54, C = 2 * Math.PI * R, GAP = keys.length > 1 ? 2 : 0;
  let off = 0;
  const color = k => k === 'Other' ? 'var(--base)' : PAL[order.indexOf(k) % PAL.length];
  const pick = k => toApps({ [field]: k, view: 'all' });
  const segs = keys.map(k => {
    const len = c.get(k) / (tot || 1) * C;
    const s = h('svg:circle', { class: 'seg', r: R, cx: 70, cy: 70, fill: 'none', stroke: color(k), 'stroke-width': 18,
      'stroke-dasharray': `${Math.max(0, len - GAP)} ${C - Math.max(0, len - GAP)}`, 'stroke-dashoffset': -off, transform: 'rotate(-90 70 70)', on: { click: pick(k) } },
      h('svg:title', null, `${k}: ${c.get(k)}`));
    off += len; return s;
  });
  put(el, h('svg:svg', { viewBox: '0 0 140 140', role: 'img', 'aria-label': `${field} breakdown` },
    h('svg:circle', { r: R, cx: 70, cy: 70, fill: 'none', stroke: 'var(--bd)', 'stroke-width': 18 }), segs,
    h('svg:text', { x: 70, y: 70, 'text-anchor': 'middle', 'font-size': 22, 'font-weight': 700, fill: 'currentColor' }, tot),
    h('svg:text', { x: 70, y: 87, 'text-anchor': 'middle', 'font-size': 10, fill: 'var(--mut)' }, 'roles')),
    h('div', { class: 'legend' }, keys.map(k => h('button', { class: 'lg', on: { click: pick(k) } }, h('i', { style: { background: color(k) } }), k, h('em', null, c.get(k))))));
}
function drawBreakdown() {
  const L = D.filter(r => !ASIDE.includes(r.status));
  $('#trackPanel').hidden = !TRACKS.length;
  if (TRACKS.length) donut($('#trackDonut'), 'track', L, TRACKS);
  bars('#topco', sorted(count(L, r => r.company)), k => go('apps', { company: k, view: 'all' }), 10);
  bars('#ctry', sorted(count(L.filter(r => r.country), r => r.country)), k => go('apps', { country: k, view: 'all' }), 8);
  const src = new Map();
  D.forEach(r => { const e = src.get(r.source) || [0, 0, 0]; e[0]++; e[1] += isSent(r); e[2] += !!r.intv || r.status === 'interviewing' || r.status === 'offer'; src.set(r.source, e); });
  const rowsS = [...src].sort((a, b) => b[1][2] - a[1][2] || b[1][1] - a[1][1] || b[1][0] - a[1][0]);
  put('#sources', rowsS.length ? h('table', null, h('thead', null, h('tr', null, h('th', null, 'Source'), h('th', { class: 'n' }, 'Found'), h('th', { class: 'n' }, 'Sent'), h('th', { class: 'n' }, 'Interviews'))),
    h('tbody', null, rowsS.map(([s, e]) => h('tr', null, h('td', null, h('button', { class: 'lnk', on: { click: toApps({ source: s, view: 'all', aside: true }) } }, s)),
      h('td', { class: 'n' }, e[0]), h('td', { class: 'n' }, e[1]), h('td', { class: 'n' }, e[2]))))) : h('span', { class: 's' }, 'Nothing yet.'));
  $('#manualWrap').hidden = !MANUAL.length;
  put('#manual', h('ul', null, MANUAL.map(b => h('li', null, link(b.url, b.name)))));
}

/* ---------- to do ---------- */
function taskCard(t) {
  const k = KIND[t.kind], n = t.due ? dnum(t.due) : null, over = n !== null && n < 0 && t.kind !== 'waiting';
  return h('div', { class: 'task' + (over ? ' over' : ''), style: { '--kc': k.c } },
    h('div', { class: 'tp' }, h('span', { class: 'kd' }, k.l), h('span', { class: 'co' }, t.company), h('span', { class: 'ro' }, t.role),
      h('div', { class: 'when' + (over ? ' over' : '') }, t.due ? [fmt(t.due), h('small', null, rel(t.due))] : h('span', { class: 's' }, 'No date'))),
    h('div', null, t.next || t.reason || t.stage || t.status),
    h('div', { class: 'ft' }, t.link ? link(t.link, 'Open posting') : null,
      h('button', { class: 'lnk', on: { click: toApps({ company: t.company, view: 'all', aside: true }) } }, `All roles at ${t.company}`),
      t.stage && t.kind !== 'interview' ? h('span', { class: 's' }, t.stage) : null, h('span', { class: 's' }, t.id)));
}
function group(title, id, arr, fold) {
  if (!arr.length) return null;
  const body = h('div', { class: 'tasks' }, arr.map(taskCard));
  return [h('h2', { id }, `${title} · ${arr.length}`), fold ? h('details', { class: 'fold' }, h('summary', null, `Show ${arr.length}`), body) : body];
}
function badge() { const b = OVER.length + WEEK.filter(t => dnum(t.due) <= 3).length; $('#todoBdg').hidden = !b; $('#todoBdg').textContent = b; }
function drawTodo() {
  const P = [['red', OVER.length, 'overdue', 'g-over'], ['amb', WEEK.length, 'in the next 7 days', 'g-week'], ['', LATER.length, 'later', 'g-later'],
    ['', NODATE.length, 'no deadline', 'g-nodate'], ['', WAIT.length, 'waiting on others', 'g-wait'], ['', BLOCK.length, 'blocked', 'g-block']];
  put('#tpills', P.filter(p => p[1]).map(([cls, n, label, id]) => h('button', { class: 'pill ' + cls, on: { click: () => {
    const e = document.getElementById(id); if (!e) return; const nx = e.nextElementSibling; if (nx && nx.tagName === 'DETAILS') nx.open = true; e.scrollIntoView({ behavior: 'smooth', block: 'start' }); } } }, h('b', null, n), label)));
  const up = DO.find(t => t.kind === 'interview' && t.due && dnum(t.due) >= 0);
  put('#tbanner', up ? h('div', { class: 'banner' }, h('b', null, `Next interview: ${up.company}`), h('span', null, `${fmt(up.due)} (${rel(up.due)})`), h('span', { class: 's' }, up.next || up.role)) : null);
  const parts = [group('Overdue', 'g-over', OVER), group('Next 7 days', 'g-week', WEEK), group('Later', 'g-later', LATER),
    group('No deadline set', 'g-nodate', NODATE), group('Waiting on someone else', 'g-wait', WAIT), group('Blocked, needs your input', 'g-block', BLOCK, true)].filter(Boolean);
  put('#tcol', parts.length ? parts : h('div', { class: 'empty' }, 'Nothing to do right now.'));
  drawInbox('#tinbox', 99);
}
function drawOvTodo() { put('#ovTodo', DO.length ? DO.slice(0, 4).map(taskCard) : h('div', { class: 'empty' }, 'Nothing to do right now.')); }

/* ---------- inbox (only when the inbox scan is turned on) ---------- */
function inboxItem(r) {
  return h('div', { class: 'it' + (r.suspicious ? ' sus' : r.open ? ' open' : '') },
    h('div', { class: 'h' }, h('b', null, r.company || 'Unknown sender'), h('span', { class: 's' }, r.role), h('span', { class: 's', style: { 'margin-left': 'auto' } }, r.date ? fmt(r.date) : '')),
    r.suspicious ? h('div', { class: 'warnline' }, 'Looks suspicious: do not reply or act on it') : null,
    r.summary ? h('div', { class: 's' }, r.summary) : null, r.action ? h('div', null, r.action) : null,
    h('div', null, h('span', { class: 'chip' }, r.kind), r.action_due ? h('span', { class: 'due' + (dnum(r.action_due) < 0 && r.open ? ' over' : '') }, ` due ${fmt(r.action_due)}`) : null,
      r.untracked ? h('span', { class: 's' }, ' · not in the tracker') : null,
      r.job ? [' ', h('button', { class: 'lnk', on: { click: toApps({ q: r.job.toLowerCase(), view: 'all', aside: true }) } }, r.job)] : null));
}
function drawInbox(sel, max) {
  if (!INBOX) return;
  const items = INBOX.items || [];
  const rej = items.filter(r => r.kind === 'rejection' && !r.suspicious);
  const rest = items.filter(r => !rej.includes(r)).sort((a, b) => (b.suspicious - a.suspicious) || (b.open - a.open) || String(b.date).localeCompare(String(a.date)));
  const sus = items.filter(r => r.suspicious).length, untracked = items.filter(r => r.untracked).length;
  put('#inboxHint', `${plural(rest.length, 'update')}, ${plural(rej.length, 'rejection')}` + (sus ? `, ${sus} suspicious` : '') + (untracked ? `, ${untracked} not in the tracker` : '')
    + (INBOX.last_scan ? `. Last scan ${fmt(INBOX.last_scan)}.` : '. No scan yet.'));
  put(sel, rest.slice(0, max).map(inboxItem), rej.length && max > 20 ? h('details', { class: 'fold' }, h('summary', null, plural(rej.length, 'rejection')), h('div', { class: 'list' }, rej.map(inboxItem))) : null,
    !items.length ? h('div', { class: 'empty' }, INBOX.last_scan ? 'No job emails in the scans so far.' : 'No inbox scan yet. Ask /track to check your email.') : null);
}

/* ---------- applications ---------- */
const PRI = { interviewing: 0, offer: 0, flagged: 1, applied: 3, submitting: 3, ready: 4, claimed: 4, backlog: 5, rejected: 6, withdrawn: 6 };
const KPRI = { interview: 0, offer: 0, assessment: 1, action: 2, blocked: 3, waiting: 4 };
function sortRows(rs) {
  if (S.view === 'queued') return rs.sort((a, b) => (b.score ?? -1) - (a.score ?? -1) || a.added.localeCompare(b.added));
  if (S.view === 'waiting') return rs.sort((a, b) => String(a.applied || '9999').localeCompare(String(b.applied || '9999')));
  return rs.sort((a, b) => (KPRI[a.kind] ?? 9) - (KPRI[b.kind] ?? 9) || (PRI[a.status] ?? 8) - (PRI[b.status] ?? 8)
    || String(a.due || '9999').localeCompare(String(b.due || '9999')) || String(b.applied).localeCompare(String(a.applied)) || (b.score ?? -1) - (a.score ?? -1));
}
function chip(field, value, label) {
  return value ? h('button', { class: 'chip' + (S[field] === value ? ' on' : ''), title: `Show only ${label || value}`, on: { click: () => { S[field] = S[field] === value ? '' : value; S.limit = 60; draw(); } } }, label || value) : null;
}
function drawApps() {
  put('#views', Object.entries(VIEW).map(([k, v]) => h('button', { class: 'chip' + ((S.view || 'all') === k ? ' on' : ''),
    on: { click: () => { S.view = k === 'all' ? '' : k; if (k === 'aside') { S.aside = true; $('#faside').checked = true; } S.limit = 60; draw(); } } }, `${v.l} (${D.filter(v.f).length})`)));
  const active = [];
  if (S.view && S.view !== 'all') active.push(['view', VIEW[S.view].l]);
  for (const f of ['track', 'company', 'country', 'status', 'source', 'day', 'week']) if (S[f]) active.push([f, f === 'day' || f === 'week' ? fmt(S[f]) : S[f]]);
  if (S.q) active.push(['q', S.q]);
  put('#active', active.map(([f, v]) => h('button', { class: 'chip on', title: 'Remove this filter', on: { click: () => { S[f] = ''; if (f === 'q') $('#q').value = ''; draw(); } } }, `${LBL[f]}: ${v} ×`)));
  const rs = sortRows(D.filter(pass));
  put('#rh', plural(rs.length, 'role'));
  put('#rows', rs.length ? rs.slice(0, S.limit).map(r => h('div', { class: 'row' },
    h('div', { class: 't1' }, h('button', { class: 'co', title: `All roles at ${r.company}`, on: { click: () => { S.company = S.company === r.company ? '' : r.company; draw(); } } }, r.company), link(r.link, r.role), h('span', { class: 's' }, r.id)),
    h('div', { class: 'tags' }, chip('status', r.status, r.stage && !/wait/i.test(r.stage) ? `${r.status}: ${r.stage}` : r.status), chip('track', r.track), chip('country', r.country), chip('source', r.source),
      r.assess ? h('span', { class: 'chip' }, `assessment ${r.assess}`) : null, r.intv ? h('span', { class: 'chip' }, 'interviewed') : null),
    h('div', { class: 'meta' }, [r.location, r.applied ? `applied ${fmt(r.applied)} (${ago(r.applied)})` : r.added ? `added ${fmt(r.added)}` : '', r.score != null ? `score ${r.score}` : ''].filter(Boolean).join(' · ')),
    r.closes && !r.applied ? h('div', { class: 'due' + (dnum(r.closes) < 0 ? ' over' : '') }, `Closes ${fmt(r.closes)} (${rel(r.closes).replace('overdue by', 'passed')})`) : null,
    r.next ? h('div', null, r.next, r.due ? h('span', { class: 'due' + (dnum(r.due) < 0 ? ' over' : '') }, ` · due ${fmt(r.due)} (${rel(r.due)})`) : null) : null,
    r.reason && ['flagged', 'parked', 'skipped', 'closed', 'withdrawn'].includes(r.status) ? h('div', { class: 's' }, r.reason) : null))
    : h('div', { class: 'empty' }, 'No roles match these filters. Try Clear filters.'));
  $('#more').hidden = rs.length <= S.limit; $('#more').textContent = `Show more (${rs.length - S.limit} left)`;
  $('#fcountry').value = S.country; $('#fstatus').value = S.status; $('#ftrack').value = S.track;
}

/* ---------- wiring ---------- */
function options(sel, label, values) { put(sel, h('option', { value: '' }, label), values.map(v => h('option', { value: v }, v))); }
function setup() {
  options('#fcountry', 'All countries', [...new Set(D.map(r => r.country).filter(Boolean))].sort());
  options('#fstatus', 'All statuses', [...new Set(D.map(r => r.status))].sort());
  options('#ftrack', 'All tracks', TRACKS); $('#ftrack').hidden = !TRACKS.length;
  put('#sub', `Built ${DATA.generated}. ${plural(D.length, 'job')} in the tracker.`);
  $('#q').addEventListener('input', e => { S.q = e.target.value.toLowerCase().trim(); S.limit = 60; draw(); });
  for (const [id, f] of [['#fcountry', 'country'], ['#fstatus', 'status'], ['#ftrack', 'track']]) $(id).addEventListener('change', e => { S[f] = e.target.value; S.limit = 60; draw(); });
  $('#faside').addEventListener('change', e => { S.aside = e.target.checked; draw(); });
  $('#clear').addEventListener('click', () => { Object.assign(S, BLANK); $('#q').value = ''; $('#faside').checked = false; draw(); });
  $('#more').addEventListener('click', () => { S.limit += 100; drawApps(); });
  $$('#nav button').forEach(b => b.addEventListener('click', () => go(b.dataset.p)));
  $$('[data-go]').forEach(b => b.addEventListener('click', () => go(b.dataset.go)));
  $$('#period button').forEach(b => b.addEventListener('click', () => { PERIOD = b.dataset.n; try { localStorage.setItem('jkDashPeriod', PERIOD); } catch (e) { /* ignore */ } S.day = S.week = ''; drawPeriod(); }));
  window.addEventListener('hashchange', () => { const p = location.hash.slice(1); if (['overview', 'todo', 'apps'].includes(p) && p !== PAGE) { PAGE = p; draw(); } });
  $('#ovInboxWrap').hidden = !INBOX; $('#tinboxWrap').hidden = !INBOX;
}
function draw() {
  $$('.page').forEach(p => p.classList.toggle('on', p.id === 'p-' + PAGE));
  $$('#nav button').forEach(b => b.classList.toggle('on', b.dataset.p === PAGE));
  if (PAGE === 'overview') { drawKpis(); drawPeriod(); drawFunnel(); drawOvTodo(); drawBreakdown(); drawInbox('#ovInbox', 6); }
  if (PAGE === 'todo') drawTodo();
  if (PAGE === 'apps') drawApps();
  badge();
}
setup();
const first = location.hash.slice(1);
if (['overview', 'todo', 'apps'].includes(first)) PAGE = first;
draw();
})();
