"""The sweep: discover -> dedupe -> hard filters -> prescore -> verify and tag -> report.

Sources are company boards (packs/ats_boards.csv rows for config.sources.industries,
config.sources.boards and workday, state/watchlist.csv), the enabled search APIs
and RSS feeds. They are fetched in parallel; a failing source is recorded in
state/sources.json and never stops the sweep. Nothing here writes tracker.xlsx:
`./jk add --from-sweep` does that.
"""

import concurrent.futures as cf
import csv
import datetime as dt
import importlib
import json
import os
import time
from pathlib import Path

from . import closing, paths, repost
from .config import load_secrets, load_yaml
from .dedupe import TrackerIndex, collapse, sweep_key
from .errors import ConfigError, EnvError
from .filters import REASONS, Filters, load_regions
from .locking import locked
from .models import Job, SearchQuery
from .portals import load_rules, lookup, preference
from .prescore import age_days, prescore, resume_terms
from .text import canonical_url, normalize
from .tracker import Tracker

DEPTHS = ("quick", "standard", "deep")
QUICK_DAYS = 3          # quick sweeps never look further back than this
DEEP_MIN_DAYS = 30      # deep sweeps always look at least this far back
BACKFILL_DAYS = 180     # first ever run on a source (standard and deep)
RETIRE_AFTER_404 = 3    # a board that 404s this many sweeps in a row is retired
EXAMPLES = 6            # examples kept per drop reason for --explain
WATCHLIST_FIELDS = ["company", "ats", "slug", "added", "via"]


def sources_module():
    """jobkit.sources, imported only when needed so other commands work without it."""
    try:
        return importlib.import_module("jobkit.sources")
    except ImportError as exc:
        raise EnvError(f"jobkit.sources is not available ({exc})")


# -- state files --------------------------------------------------------------

def health_path(ws) -> Path:
    return ws.state / "sources.json"


def load_health(ws) -> dict:
    path = health_path(ws)
    if not path.exists():
        return {}
    try:
        return json.loads(path.read_text(encoding="utf-8")) or {}
    except json.JSONDecodeError:
        return {}


def update_health(ws, outcomes: dict, when: str | None = None) -> dict:
    """Record one sweep's results. Returns {key: reason} for sources retired now."""
    when = when or dt.datetime.now().isoformat(timespec="seconds")
    retired = {}
    path = health_path(ws)
    ws.state.mkdir(parents=True, exist_ok=True)
    with locked(path):
        health = load_health(ws)
        for key, info in outcomes.items():
            entry = health.setdefault(key, {"first_seen": when[:10], "total_found": 0,
                                            "consecutive_failures": 0, "consecutive_404": 0})
            entry["last_attempt"] = when
            if info.get("ok"):
                entry.update(last_success=when, last_count=info.get("count", 0), consecutive_failures=0,
                             consecutive_404=0, last_error="")
                entry["total_found"] = int(entry.get("total_found") or 0) + int(info.get("count") or 0)
                entry.pop("retired", None)
                entry.pop("retired_reason", None)
            else:
                entry["consecutive_failures"] = int(entry.get("consecutive_failures") or 0) + 1
                entry["last_error"] = info.get("error", "")
                entry["consecutive_404"] = (int(entry.get("consecutive_404") or 0) + 1
                                            if info.get("status") == 404 else 0)
                if entry["consecutive_404"] >= RETIRE_AFTER_404 and not entry.get("retired"):
                    entry["retired"] = when[:10]
                    entry["retired_reason"] = f"HTTP 404 on {entry['consecutive_404']} sweeps in a row"
                    retired[key] = entry["retired_reason"]
        path.write_text(json.dumps(health, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return retired


def watchlist_path(ws) -> Path:
    return ws.state / "watchlist.csv"


def read_watchlist(ws) -> list:
    path = watchlist_path(ws)
    if not path.exists():
        return []
    with path.open(newline="", encoding="utf-8") as fh:
        return [{k: (v or "").strip() for k, v in row.items() if k}
                for row in csv.DictReader(fh) if (row.get("ats") or "").strip() and (row.get("slug") or "").strip()]


def append_watchlist(ws, entries: list) -> list:
    """Add boards not already listed. Returns the entries actually added."""
    if not entries:
        return []
    path = watchlist_path(ws)
    ws.state.mkdir(parents=True, exist_ok=True)
    with locked(path):
        existing = read_watchlist(ws)
        known = {board_key(r["ats"], r["slug"]) for r in existing}
        fields = WATCHLIST_FIELDS
        if path.exists() and path.stat().st_size:
            with path.open(newline="", encoding="utf-8") as fh:
                fields = next(csv.reader(fh), None) or WATCHLIST_FIELDS
        added = []
        new_file = not path.exists() or not path.stat().st_size
        with path.open("a", newline="", encoding="utf-8") as fh:
            writer = csv.DictWriter(fh, fieldnames=fields, extrasaction="ignore")
            if new_file:
                writer.writeheader()
            for entry in entries:
                key = board_key(entry["ats"], entry["slug"])
                if key in known:
                    continue
                known.add(key)
                writer.writerow(entry)
                added.append(entry)
        return added


def board_key(ats: str, slug: str) -> str:
    return f"{str(ats).strip().lower()}:{str(slug).strip()}"


def _split(value) -> list:
    if isinstance(value, (list, tuple)):
        return [str(v).strip() for v in value if str(v).strip()]
    return [v.strip() for v in str(value or "").split(";") if v.strip()]


def load_pack_boards() -> list:
    path = paths.PACKS / "ats_boards.csv"
    if not path.exists():
        return []
    with path.open(newline="", encoding="utf-8") as fh:
        rows = []
        for row in csv.DictReader(fh):
            if (row.get("ats") or "").strip() and (row.get("slug") or "").strip():
                rows.append({"company": (row.get("company") or "").strip(), "ats": row["ats"].strip().lower(),
                             "slug": row["slug"].strip(), "industries": [i.lower() for i in _split(row.get("industries"))],
                             "countries": [c.upper() for c in _split(row.get("countries"))]})
        return rows


# -- planning -----------------------------------------------------------------

def target_countries(cfg) -> set:
    found = {str(loc.get("country", "")).upper() for loc in cfg.get("targets.locations") or [] if loc.get("country")}
    return found | {str(c).upper() for c in cfg.get("targets.remote.countries") or []}


def window_days(depth: str, last_success: str | None, days: int | None, today: dt.date) -> int:
    if days is not None:
        return max(0, int(days))
    if not last_success:
        return QUICK_DAYS if depth == "quick" else BACKFILL_DAYS
    try:
        since = dt.date.fromisoformat(str(last_success)[:10])
    except ValueError:
        return QUICK_DAYS if depth == "quick" else BACKFILL_DAYS
    gap = max(0, (today - since).days) + 1   # one day of overlap
    if depth == "quick":
        return min(gap, QUICK_DAYS)
    if depth == "deep":
        return max(gap, DEEP_MIN_DAYS)
    return gap


def _track_window_keeps(filters, cfg, job, posted: str, today) -> bool:
    """True when the job's title is on a track whose lookback_days reaches back to its posting date."""
    hit = filters.match_track(job.title or "")
    if not hit:
        return False
    track = next((t for t in cfg.get("tracks") or [] if t.get("id") == hit[1]), {})
    look = int(track.get("lookback_days") or 0)
    return bool(look) and posted >= (today - dt.timedelta(days=look)).isoformat()


def plan_sources(ws, cfg, *, depth: str = "standard", days: int | None = None, only=None,
                 health: dict | None = None, today: dt.date | None = None, extra_boards=None):
    """(sources to fetch, [(key, reason) skipped because retired]). `extra_boards` ({company, ats, slug, origin})
    are planned like watchlist boards; `./jk discover` passes the boards it found."""
    today = today or dt.date.today()
    health = load_health(ws) if health is None else health
    planned, retired = {}, []
    countries = target_countries(cfg)
    remote_any = bool(cfg.get("targets.remote.accept")) and not cfg.get("targets.remote.countries")

    def add_board(company, ats, slug, origin):
        key = board_key(ats, slug)
        if key not in planned:
            planned[key] = {"key": key, "kind": "board", "ats": ats.lower(), "slug": slug,
                            "company": company, "origin": origin}

    industries = {str(i).lower() for i in cfg.get("sources.industries") or []}
    for row in load_pack_boards():
        if not industries & set(row["industries"]):
            continue
        if row["countries"] and countries and not (countries & set(row["countries"])) and not remote_any:
            continue
        add_board(row["company"], row["ats"], row["slug"], "pack")
    for board in cfg.get("sources.boards") or []:
        if isinstance(board, dict) and board.get("ats") and board.get("slug"):
            add_board(board.get("company", ""), str(board["ats"]), str(board["slug"]), "config")
    for site in cfg.get("sources.workday") or []:
        if isinstance(site, dict) and site.get("url"):
            add_board(site.get("company", ""), "workday", str(site["url"]), "config")
    for row in read_watchlist(ws):
        add_board(row.get("company", ""), row["ats"], row["slug"], "watchlist")
    for board in extra_boards or []:
        add_board(board.get("company", ""), board["ats"], board["slug"], board.get("origin", "discover"))
    for name, enabled in (cfg.get("sources.apis") or {}).items():
        if enabled:
            key = f"api:{name}"
            planned[key] = {"key": key, "kind": "search", "name": str(name), "origin": "config"}
    if depth != "quick":
        for feed in cfg.get("sources.rss") or []:
            if isinstance(feed, dict) and feed.get("url"):
                name = feed.get("name") or feed["url"]
                key = f"rss:{name}"
                planned[key] = {"key": key, "kind": "rss", "name": str(name), "url": feed["url"], "origin": "config",
                                "company": str(feed.get("company") or "")}

    if only:
        wanted = [o.strip() for o in only if o.strip()]
        chosen = {}
        for item in wanted:
            if item in planned:
                chosen[item] = planned[item]
            elif ":" in item and not item.startswith(("api:", "rss:")):
                ats, slug = item.split(":", 1)
                key = board_key(ats, slug)
                chosen[key] = planned.get(key) or {"key": key, "kind": "board", "ats": ats.lower(),
                                                   "slug": slug, "company": "", "origin": "only"}
        planned = chosen
    sources = []
    longest = max([int(t.get("lookback_days") or 0) for t in cfg.get("tracks") or []] or [0])
    for key, src in planned.items():
        entry = health.get(key) or {}
        if entry.get("retired") and not only:
            retired.append((key, entry.get("retired_reason", "retired")))
            continue
        span = window_days(depth, entry.get("last_success"), days, today)
        src["window_days"] = span
        src["since"] = (today - dt.timedelta(days=span)).isoformat()
        # A track with its own lookback_days (e.g. trader roles that stay open for months) widens the fetch;
        # jobs on other tracks are still held to the normal window when they are filtered.
        if days is None and longest > span:
            src["default_since"] = src["since"]
            src["since"] = (today - dt.timedelta(days=longest)).isoformat()
        src["first_run"] = not entry.get("last_success")
        sources.append(src)
    return sources, retired


# -- coverage: what the scripted sweep cannot reach ------------------------------

API_KEYS = {"adzuna": ("ADZUNA_APP_ID", "ADZUNA_APP_KEY"), "reed": ("REED_API_KEY",)}
KEYLESS_APIS = ("mycareersfuture", "nhsjobs")
THIN_CANDIDATES = 5


def _pack_boards_for(cfg) -> list:
    """Job boards from the region packs of the target countries and the chosen field packs."""
    countries = sorted(target_countries(cfg))
    fields = {str(f) for f in cfg.get("targets.fields") or []}
    out, seen = [], set()

    def keep(board, code, origin):
        if not isinstance(board, dict) or not board.get("name"):
            return
        wanted = {str(f) for f in board.get("fields") or ["any"]}
        if not (wanted & fields or "any" in wanted):
            return
        key = (board["name"], code)
        if key in seen:
            return
        seen.add(key)
        out.append({"name": board["name"], "url": board.get("url", ""), "access": board.get("access", "browser"),
                    "company": board.get("company", ""),
                    "adapter": board.get("adapter", ""), "notes": board.get("notes", ""), "country": code,
                    "specific": bool(wanted & fields), "origin": origin})

    regions = load_regions()
    for field in sorted(fields):
        pack = load_yaml(paths.PACKS / "fields" / f"{field}.yaml", default={}) or {}
        for board in pack.get("job_boards") or []:
            where = [str(c).upper() for c in board.get("countries") or ["ANY"]]
            for code in [c for c in countries if c in where] or (["any"] if "ANY" in where else []):
                keep(board, code, f"field:{field}")
    for code in countries:
        for board in (regions.get(code) or {}).get("job_boards") or []:
            keep(board, code, f"region:{code}")
    out.sort(key=lambda b: (not b["specific"], b["access"] != "rss", b["name"]))
    return out


def coverage(cfg, sources: list, secrets: dict, candidates: int | None = None) -> dict:
    """Where the user still has to look: boards for agents, boards for the user, keys that would help."""
    boards = _pack_boards_for(cfg)
    apis = {str(k): bool(v) for k, v in (cfg.get("sources.apis") or {}).items()}
    keys_missing = [name for name, on in apis.items() if on and name in API_KEYS
                    and not all(secrets.get(k) or os.environ.get(k) for k in API_KEYS[name])]
    configured_rss = {str(f.get("url")) for f in cfg.get("sources.rss") or [] if isinstance(f, dict)}
    suggest_apis = sorted({b["adapter"] for b in boards if b["access"] == "api" and b["adapter"] in API_KEYS
                           and not apis.get(b["adapter"])})
    suggest_keyless = sorted({b["adapter"] for b in boards if b["access"] == "api" and b["adapter"] in KEYLESS_APIS
                              and not apis.get(b["adapter"])})
    suggest_rss = [b for b in boards if b["access"] == "rss" and b["url"] not in configured_rss and b["specific"]]
    # the user's own boards for agents come first and are searched at every standard and deep sweep
    own = [{"name": str(b.get("name") or ""), "url": str(b.get("url") or ""), "country": str(b.get("country") or ""),
            "notes": str(b.get("notes") or ""), "browser": bool(b.get("browser")), "own": True}
           for b in cfg.get("sources.agent_boards") or [] if isinstance(b, dict) and b.get("url")]
    own_keys = {b["name"].lower() for b in own} | {b["url"] for b in own}
    for_agents = [b for b in boards if (b["access"] == "browser"
                  or (b["access"] == "rss" and b["url"] not in configured_rss)
                  or (b["access"] == "api" and not apis.get(b["adapter"])))
                  and b["name"].lower() not in own_keys and b["url"] not in own_keys]
    manual = [{"name": m.get("name", ""), "url": m.get("url", "")} for m in cfg.get("sources.manual") or []
              if isinstance(m, dict)]
    manual += [{"name": b["name"], "url": b["url"]} for b in boards if b["access"] == "manual"
               and b["name"] not in {m["name"] for m in manual}]
    scripted = len(sources)
    thin = scripted == 0 or (candidates is not None and candidates < THIN_CANDIDATES)
    return {"scripted_sources": scripted, "thin": thin, "keys_missing": keys_missing,
            "suggest_apis": suggest_apis, "suggest_keyless_apis": suggest_keyless,
            "suggest_rss": [{"name": b["name"], "url": b["url"], "company": b["company"]} for b in suggest_rss],
            "for_agents": own + [{"name": b["name"], "url": b["url"], "country": b["country"], "notes": b["notes"],
                                  "browser": False, "own": False} for b in for_agents],
            "manual": manual}


def search_query(cfg, since: str, url: str = "") -> SearchQuery:
    keywords = list(dict.fromkeys(cfg.all_titles()))
    locations = [{"country": loc.get("country"), "places": list(loc.get("places") or [])}
                 for loc in cfg.get("targets.locations") or [] if loc.get("country")]
    return SearchQuery(keywords=keywords, locations=locations, since=since, url=url)


def _fetch_one(src, mod, cfg, secrets):
    started = time.time()
    try:
        if src["kind"] == "board":
            if src["ats"] == "workday":       # big sites: use their search for the track titles
                jobs = mod.fetch_board(src["ats"], src["slug"], company=src.get("company", ""), since=src["since"],
                                       keywords=list(dict.fromkeys(cfg.all_titles())))
            else:
                jobs = mod.fetch_board(src["ats"], src["slug"], company=src.get("company", ""), since=src["since"])
        elif src["kind"] == "search":
            jobs = mod.fetch_search(src["name"], search_query(cfg, src["since"]), secrets=secrets)
        else:
            jobs = mod.fetch_search("rss", search_query(cfg, src["since"], src["url"]), secrets=secrets)
        jobs = [j if isinstance(j, Job) else Job.from_dict(j) for j in jobs or []]
        for job in jobs:
            if src["kind"] in ("board", "rss") and not job.company:   # an employer's own feed names no company
                job.company = src.get("company", "")
        return src, jobs, {"ok": True, "count": len(jobs), "error": "", "seconds": round(time.time() - started, 1)}
    except Exception as exc:  # one source failing never stops the sweep
        return src, [], {"ok": False, "count": 0, "error": str(exc)[:200] or exc.__class__.__name__,
                         "status": getattr(exc, "status", None), "seconds": round(time.time() - started, 1)}


def fetch_all(sources, mod, cfg, secrets, workers: int = 8):
    workers = max(1, min(int(workers or 1), 32))
    with cf.ThreadPoolExecutor(workers) as pool:
        return list(pool.map(lambda s: _fetch_one(s, mod, cfg, secrets), sources))


def _parallel(fn, items, workers):
    if not items:
        return []
    with cf.ThreadPoolExecutor(max(1, min(int(workers or 1), 16))) as pool:
        return list(pool.map(fn, items))


# -- watchlist growth ----------------------------------------------------------

def known_boards(ws, cfg) -> set:
    keys = {board_key(r["ats"], r["slug"]) for r in load_pack_boards()}
    keys |= {board_key(b["ats"], b["slug"]) for b in cfg.get("sources.boards") or []
             if isinstance(b, dict) and b.get("ats") and b.get("slug")}
    keys |= {board_key("workday", w["url"]) for w in cfg.get("sources.workday") or [] if isinstance(w, dict) and w.get("url")}
    keys |= {board_key(r["ats"], r["slug"]) for r in read_watchlist(ws)}
    return keys


def grow_watchlist(ws, cfg, jobs, mod=None, via: str = "sweep") -> list:
    """Add the employer board behind each job (when detect_board finds one) to state/watchlist.csv."""
    mod = mod or sources_module()
    detect = getattr(mod, "detect_board", None)
    if detect is None:
        return []
    known = known_boards(ws, cfg)
    entries = []
    for job in jobs:
        for url in (job.apply_url, job.url):
            if not url:
                continue
            try:
                found = detect(url)
            except Exception:
                found = None
            if found:
                ats, slug = found
                key = board_key(ats, slug)
                if key not in known:
                    known.add(key)
                    entries.append({"company": job.company, "ats": str(ats).lower(), "slug": slug,
                                    "added": dt.date.today().isoformat(), "via": via})
                break
    return append_watchlist(ws, entries)


# -- the sweep ----------------------------------------------------------------

def _run_id(ws) -> str:
    base = dt.datetime.now().strftime("%Y%m%dT%H%M")
    run, n = base, 2
    while (ws.sweeps / run).exists():
        run, n = f"{base}-{n}", n + 1
    return run


def latest_run(ws) -> str | None:
    marker = ws.sweeps / "latest.txt"
    if marker.exists():
        name = marker.read_text(encoding="utf-8").strip()
        if name and (ws.sweeps / name / "candidates.json").exists():
            return name
    runs = sorted(p.name for p in ws.sweeps.glob("*") if (p / "candidates.json").exists()) if ws.sweeps.exists() else []
    return runs[-1] if runs else None


def load_candidates(ws, run: str | None = None) -> tuple:
    run = run or latest_run(ws)
    if not run:
        raise ConfigError("no sweep found. Run ./jk sweep first")
    path = ws.sweeps / run / "candidates.json"
    if not path.exists():
        raise ConfigError(f"no candidates.json in sweep {run}")
    return run, json.loads(path.read_text(encoding="utf-8"))


def _example(job, detail: str = "") -> str:
    where = job.location or job.country or "?"
    return f"{job.company} | {job.title} | {where}" + (f" ({detail})" if detail else "")


def _jd_text(cid: str, job: Job) -> str:
    from .config import _yaml
    meta = {"id": cid, "company": job.company, "role": job.title, "location": job.location,
            "country": job.country, "apply_url": job.apply_url or job.url, "source_url": job.url,
            "source": job.source, "posted": job.posted, "employment_type": job.employment_type,
            "salary": job.salary, "closes": job.closes}
    front = _yaml().safe_dump(meta, sort_keys=False, allow_unicode=True, width=200).strip()
    return f"---\n{front}\n---\n\n{(job.description or '').strip()}\n"


def run_sweep(ws, cfg, *, depth: str = "standard", days: int | None = None, workers: int = 8,
              only=None, today: dt.date | None = None, extra_boards=None) -> dict:
    if depth not in DEPTHS:
        raise ConfigError(f"--depth must be one of {', '.join(DEPTHS)}")
    today = today or dt.date.today()
    mod = sources_module()
    warnings = []
    regions = load_regions(warnings)
    filters = Filters(cfg, regions)
    rules = load_rules(ws)
    terms = resume_terms(load_yaml(ws.resume, default={}) or {}, cfg)
    if not filters.tracks:
        warnings.append("no tracks in config.yaml: every title is kept")
    health = load_health(ws)
    sources, retired_skipped = plan_sources(ws, cfg, depth=depth, days=days, only=only, health=health, today=today,
                                            extra_boards=extra_boards)
    secrets = load_secrets(ws)
    if not sources:
        if only:
            raise ConfigError(f"none of --only {','.join(only)} is a planned source. See ./jk sources")
        # Nothing a script can read covers this user yet: say where to look instead of failing.
        warnings.append("no scripted source covers your fields and places yet: the sweep fetched nothing")
        return _write_run(ws, depth, [], {}, {}, [], {}, [], warnings, {}, retired_skipped, {},
                          coverage(cfg, [], secrets, 0))
    fetched = fetch_all(sources, mod, cfg, secrets, workers)
    outcomes = {src["key"]: info for src, _, info in fetched}
    retired_now = update_health(ws, outcomes)

    dropped, examples = {}, {}

    def drop(reason, job, detail=""):
        dropped[reason] = dropped.get(reason, 0) + 1
        bucket = examples.setdefault(reason, [])
        if len(bucket) < EXAMPLES:
            bucket.append(_example(job, detail))

    # 1. discover: everything inside each source's window
    items = []
    for src, jobs, _ in fetched:
        for job in jobs:
            posted = str(job.posted or "")[:10]
            if posted and posted < src["since"]:
                drop("too_old", job, f"posted {job.posted}")
                continue
            if posted and posted < src.get("default_since", "") and not _track_window_keeps(filters, cfg, job,
                                                                                            posted, today):
                drop("too_old", job, f"posted {job.posted}")
                continue
            items.append({"job": job, "src": src, "flags": []})
    raw_count = sum(len(j) for _, j, _ in fetched)

    # 2. dedupe: exact copies inside the sweep, then exact matches in the tracker
    try:
        rows = Tracker(ws).rows()
    except EnvError:
        rows = []
    index = TrackerIndex(rows)
    seen, unique = {}, []
    for item in items:
        job = item["job"]
        keys = [k for k in (job.source_id, canonical_url(job.apply_url), canonical_url(job.url)) if k]
        if any(k in seen for k in keys):
            dropped["same_posting"] = dropped.get("same_posting", 0) + 1
            continue
        for k in keys:
            seen[k] = item
        hit = index.exact(job)
        if hit:
            drop("duplicate", job, hit.label())
            continue
        unique.append(item)

    # 3. hard filters that need no description
    kept, excluded = [], []
    for item in unique:
        decision = filters.check(item["job"])
        if not decision.keep:
            drop(decision.reason, item["job"], decision.detail)
            if decision.reason == "company_excluded" and item["job"].description:
                excluded.append(item["job"])     # remembered, so a repost under another name is caught
            continue
        item["decision"] = decision
        kept.append(item)

    # company + title against the whole tracker
    survivors = []
    for item in kept:
        verdict = index.fuzzy(item["job"].company, item["job"].title, item["job"].location)
        if verdict.duplicate:
            drop("duplicate", item["job"], verdict.duplicate.label())
            continue
        item["flags"] += verdict.flags()
        survivors.append(item)

    # one candidate per posting: other cities and other boards collapse into the best copy
    for item in survivors:
        url = item["job"].apply_url or item["job"].url
        item["portal"] = lookup(url, rules)

    def copy_rank(item):
        job = item["job"]
        return (item["decision"].location_rank, preference(item["portal"]), 0 if job.description else 1,
                -(age_days(job.posted, today) is not None), age_days(job.posted, today) or 0)

    survivors, copies = collapse(survivors, lambda i: sweep_key(i["job"]), copy_rank)
    for other, best in copies:
        dropped["same_posting"] = dropped.get("same_posting", 0) + 1
        place = other["job"].location or other["job"].country
        if place and place != best["job"].location:
            note = "also: " + place
            if note not in best["flags"]:
                best["flags"].append(note)

    # 4. descriptions, then the checks that need them
    def detail(item):
        if item["job"].description:
            return item
        try:
            filled = mod.fetch_detail(item["job"])
            if filled is not None:
                item["job"] = filled if isinstance(filled, Job) else Job.from_dict(filled)
        except Exception as exc:
            item["flags"].append(f"description not fetched ({str(exc)[:60]})")
        return item

    survivors = _parallel(detail, survivors, workers)
    checked = []
    for item in survivors:
        decision = filters.check_text(item["job"], item["decision"])
        if not decision.keep:
            drop(decision.reason, item["job"], decision.detail)
            continue
        checked.append(item)

    # 5. verify: aggregator results can be stale, board results are live by definition
    if depth != "quick":
        check = getattr(mod, "check_live", None)

        def verify(item):
            if item["src"]["kind"] == "board" or check is None:
                return item, True
            try:
                return item, check(item["job"].apply_url or item["job"].url)
            except Exception:
                return item, None

        live = []
        for item, state in _parallel(verify, checked, workers):
            if state is False:
                drop("closed", item["job"])
                continue
            if state is None:
                item["flags"].append("live status unknown")
            live.append(item)
        checked = live

    # the same ad under another employer's name, including excluded employers and past applications
    if excluded:
        repost.remember_excluded(ws, excluded)
    reposts = repost.build(ws, rows)
    for item in checked:
        job = item["job"]
        item["flags"] += [h.label() for h in reposts.check(job.company, repost.shingles(job.description, job.company))][:2]

    # 6. prescore, tag and write
    previous = set()
    last = latest_run(ws)
    if last:
        try:
            _, old = load_candidates(ws, last)
            previous = {c["job"].get("source_id") or canonical_url(c["job"].get("url", ""))
                        for c in old.get("candidates") or []}
        except (OSError, ValueError, ConfigError):
            previous = set()
    for item in checked:
        job, decision = item["job"], item["decision"]
        item["prescore"], item["parts"] = prescore(job, terms, decision.location_rank, today)
        if (job.source_id or canonical_url(job.url)) in previous:
            item["flags"].append(f"also in sweep {last}")
    checked.sort(key=lambda i: (-i["prescore"], i["decision"].location_rank, i["job"].company.lower()))

    added_boards = grow_watchlist(ws, cfg, [i["job"] for i in checked if i["src"]["kind"] != "board"], mod)

    return _write_run(ws, depth, checked, dropped, examples, sources, outcomes, added_boards, warnings,
                      retired_now, retired_skipped, {"fetched": raw_count},
                      coverage(cfg, sources, secrets, len(checked)))


def _write_run(ws, depth, checked, dropped, examples, sources, outcomes, added_boards, warnings, retired_now,
               retired_skipped, extra, cover) -> dict:
    run = _run_id(ws)
    folder = ws.sweeps / run
    (folder / "jd").mkdir(parents=True, exist_ok=True)
    candidates, lines = [], []
    for n, item in enumerate(checked, start=1):
        cid = f"c{n:04d}"
        job, decision, rule = item["job"], item["decision"], item["portal"]
        job.closes = closing.clean(job.closes) or closing.from_text(job.description, country=job.country)
        (folder / "jd" / f"{cid}.md").write_text(_jd_text(cid, job), encoding="utf-8")
        flags = decision.flags + item["flags"]
        job_data = {k: v for k, v in job.to_dict().items() if k != "description"}   # the text is in jd/<cid>.md
        candidates.append({"cid": cid, "job": job_data, "prescore": item["prescore"],
                           "prescore_parts": item["parts"], "years_required": decision.years,
                           "track": decision.track, "location_rank": decision.location_rank,
                           "flags": flags, "portal": rule["status"], "portal_account": rule.get("account", ""),
                           "source_key": item["src"]["key"], "jd": f"jd/{cid}.md", "score": None})
        years = "?" if decision.years is None else decision.years
        lines.append(f"{cid}  {item['prescore']:>3}  {job.company} | {job.title} | {job.location or job.country or '?'}"
                     f" | {years} yrs | {job.posted or '?'} | {rule['status']}"
                     + (f" | closes {job.closes}" if job.closes else "")
                     + (f" | {'; '.join(flags)}" if flags else ""))
    kept_examples = [_example(i["job"], f"prescore {i['prescore']}: " + ", ".join(
        f"{k} {v}" for k, v in i["parts"].items() if isinstance(v, int))) for i in checked[:EXAMPLES * 2]]
    sources_out = {key: dict(info, since=next(s["since"] for s in sources if s["key"] == key))
                   for key, info in outcomes.items()}
    data = {"run": run, "depth": depth, "created": dt.datetime.now().isoformat(timespec="seconds"),
            "candidates": candidates, "dropped": dropped, "sources": sources_out,
            "counts": {"sources": len(sources), "sources_ok": sum(1 for i in outcomes.values() if i["ok"]),
                       "fetched": extra.get("fetched", 0), "candidates": len(candidates)},
            "retired": {**{k: r for k, r in retired_skipped}, **retired_now},
            "watchlist_added": added_boards, "warnings": warnings, "coverage": cover,
            "explain": {"kept": kept_examples, "dropped": examples,
                        "reasons": {k: REASONS.get(k, k) for k in dropped}}}
    (folder / "candidates.json").write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    header = f"# Sweep {run} ({depth}): {len(candidates)} candidates\n\ncid  prescore  company | role | location | years | posted | portal | flags\n\n"
    (folder / "candidates.md").write_text(header + "\n".join(lines) + "\n", encoding="utf-8")
    (ws.sweeps / "latest.txt").write_text(run + "\n", encoding="utf-8")
    data["folder"] = str(folder)
    return data


def save_candidates(ws, run: str, data: dict) -> None:
    path = ws.sweeps / run / "candidates.json"
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def resolve_candidate(ws, ref: str):
    """(run, cid) from 'c0001' (latest sweep) or '<run>/c0001'."""
    run, _, cid = ref.rpartition("/")
    if not normalize(cid).startswith("c"):
        raise ConfigError(f"not a candidate id: {ref}")
    return (run or latest_run(ws)), cid


# -- discovery: boards found by web search or job-alert emails --------------------

DISCOVER_MAX_BOARDS = 60      # boards checked per ./jk discover call
DISCOVER_VIAS = ("search", "alerts", "manual", "linkedin", "portfolio")


def discover_state_path(ws) -> Path:
    return ws.state / "discover.json"


def load_discover_state(ws) -> dict:
    path = discover_state_path(ws)
    if not path.exists():
        return {}
    try:
        return json.loads(path.read_text(encoding="utf-8")) or {}
    except json.JSONDecodeError:
        return {}


def _save_discover_state(ws, via: str, entry: dict) -> None:
    path = discover_state_path(ws)
    ws.state.mkdir(parents=True, exist_ok=True)
    with locked(path):
        state = load_discover_state(ws)
        state[via] = entry
        path.write_text(json.dumps(state, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def _role_matches(title: str, role: str) -> bool:
    from .filters import phrase_in_title
    return bool(role) and (phrase_in_title(title, role) or phrase_in_title(role, title))


def run_discovery(ws, cfg, *, urls=(), leads=(), via: str = "search", depth: str = "standard",
                  days: int | None = None, workers: int = 8, max_boards: int = DISCOVER_MAX_BOARDS,
                  today: dt.date | None = None) -> dict:
    """Boards behind search-result links and alert leads, run through the normal filters.

    Only applicant tracking system hosts are called (jobkit.net refuses any other host while this
    runs). A link that is not a board on a supported system is listed, never fetched. A board joins
    state/watchlist.csv only when it has at least one job that passed the filters, so later sweeps
    cover it without filling the watchlist with boards that never match."""
    from . import net
    from .sources import ats as _ats
    from .sources import discover as disc

    mod = sources_module()
    planned, retired = plan_sources(ws, cfg, depth=depth, days=days, today=today)
    covered = {s["key"] for s in planned} | {key for key, _ in retired}
    report = {"via": via, "links": len(urls), "boards": [], "known": [], "unrecognised": [], "blocked": [],
              "leads": [], "over_cap": 0, "run": None, "sweep": None}
    found = {}

    def note(key: str, board: dict) -> bool:
        if key in covered:
            if key not in report["known"]:
                report["known"].append(key)
            return False
        found.setdefault(key, board)
        return True

    with net.only_hosts(disc.ats_host, "applicant tracking system hosts"):
        for url in urls:
            if mod.blocked_site(url):
                report["blocked"].append(url)
                continue
            board = disc.board_from_url(url)
            if board and board[0] == "workable" and not board[1]:
                try:
                    slug = _ats._workable_slug_for(board[2])
                except Exception:
                    slug = ""
                board = disc.board_from_url(f"https://apply.workable.com/{slug}/") if slug else None
            if not board:
                report["unrecognised"].append(url)
                continue
            note(board_key(board[0], board[1]),
                 {"company": "", "ats": board[0], "slug": board[1], "origin": f"discover:{via}", "from": url})
        for lead in leads:
            entry = dict(lead, board="", status="")
            try:
                candidates = mod.probe_name(lead["company"])
            except Exception:
                candidates = []
            if not candidates:
                entry["status"] = "no board on a supported system"
            else:
                best = candidates[0]
                key = board_key(best.ats, best.slug)
                entry["board"] = key
                entry["status"] = "checked" if note(key, {"company": best.company, "ats": best.ats, "slug": best.slug,
                                                          "origin": f"discover:{via}", "from": lead["company"]}) \
                    else "already in your sweeps"
            report["leads"].append(entry)

        keys = list(found)
        if len(keys) > max_boards:
            report["over_cap"] = len(keys) - max_boards
            keys = keys[:max_boards]
        data = None
        if keys:
            data = run_sweep(ws, cfg, depth=depth, days=days, workers=workers, only=keys, today=today,
                             extra_boards=[found[k] for k in keys])

    by_key = {}
    for cand in (data or {}).get("candidates") or []:
        by_key.setdefault(cand.get("source_key"), []).append(cand)
    additions = []
    for key in keys:
        board, cands = found[key], by_key.get(key, [])
        info = ((data or {}).get("sources") or {}).get(key) or {}
        company = board.get("company") or (cands[0]["job"].get("company") if cands else "") \
            or disc.board_label(board["ats"], board["slug"])
        report["boards"].append({"key": key, "company": company, "fetched": info.get("count", 0),
                                 "matching": len(cands), "ok": bool(info.get("ok")),
                                 "error": info.get("error", ""), "watched": bool(cands), "from": board.get("from", "")})
        if cands:
            additions.append({"company": company, "ats": board["ats"], "slug": board["slug"],
                              "added": (today or dt.date.today()).isoformat(), "via": f"discover:{via}"})
    append_watchlist(ws, additions)
    for entry in report["leads"]:
        if entry["status"] != "checked":
            continue
        cands = by_key.get(entry["board"], [])
        if not entry.get("role"):          # a name only (portfolio pages): the board is what counts
            entry["status"] = (f"board watched, {len(cands)} matching jobs" if cands
                               else "board has no jobs matching your titles and places; not watched")
        elif any(_role_matches(c["job"].get("title", ""), entry["role"]) for c in cands):
            entry["status"] = "role found"
        elif cands:
            entry["status"] = "board watched; this role was not among your matching jobs"
        else:
            entry["status"] = "board has no jobs matching your titles and places; not watched"
    if data:
        report["run"] = data["run"]
        report["sweep"] = data
    _save_discover_state(ws, via, {"last": dt.datetime.now().isoformat(timespec="seconds"),
                                   "links": len(urls), "leads": len(leads), "boards_checked": len(keys),
                                   "boards_watched": len(additions), "run": report["run"] or ""})
    return report
