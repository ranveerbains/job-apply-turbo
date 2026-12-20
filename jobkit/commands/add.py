"""jk add: create tracker rows and job folders.

    add URL                                  any job link (read by jobkit.sources)
    add --from-sweep [RUN] [--pick c1,c2] [--min-score N]
    add --jd-file F --company C --role R [--url U]

Exit 1 when the only job given is a duplicate or closed, 4 when a link cannot be read.
"""

import re
from pathlib import Path

from .. import closing, repost
from ..cli import emit
from ..config import load_config
from ..dedupe import TrackerIndex
from ..errors import ConfigError, EXIT_FAIL, NeedsHuman, SourceError
from ..filters import Filters
from ..jobfolder import add_job, folder_for
from ..text import normalize
from ..locking import locked
from ..models import Job
from ..portals import load_rules, lookup
from ..tracker import Tracker


def _notes(flags) -> str:
    return "; ".join(dict.fromkeys(f for f in flags if f))[:500]


def _screen_flags(filters: Filters, job: Job) -> list:
    """Filter problems for a job the user chose by hand: reported, not enforced."""
    flags = []
    decision = filters.check(job)
    if decision.keep:
        decision = filters.check_text(job, decision)
    if not decision.keep:
        flags.append(f"filter: {decision.reason} {decision.detail}".strip())
    return flags + decision.flags


def _add_rows(ws, cfg, jobs_with_extra):
    """Add [(job, extra dict)] under one tracker lock. Returns (added, skipped)."""
    rules = load_rules(ws)
    added, skipped = [], []
    with Tracker(ws).edit() as editor:
        index = TrackerIndex(editor.rows)
        reposts = repost.build(ws, editor.rows)
        for job, extra in jobs_with_extra:
            marks = repost.shingles(job.description, job.company)
            same = [h.label() for h in reposts.check(job.company, marks)][:2]
            if not extra.get("force"):
                verdict = index.check(job)
                if verdict.duplicate:
                    skipped.append({"company": job.company, "role": job.title, "reason": "duplicate",
                                    "detail": verdict.duplicate.label(), "ref": extra.get("ref", "")})
                    continue
                flags = verdict.flags() + same + extra.get("flags", [])
            else:
                flags = same + extra.get("flags", [])
            rule = lookup(job.apply_url or job.url, rules)
            fields = {"portal": rule["status"], "notes": _notes(flags)}
            score = extra.get("score")
            if score:
                fields["score"] = score.get("score", "")
            row = add_job(ws, editor, job, **fields)
            if score:
                folder = folder_for(ws, row)
                folder.write_json(folder.score, score)
            index.add(row)
            reposts.add(repost.Entry(row["id"], row["company"], row["role"], row["status"], marks))
            added.append({"id": row["id"], "company": row["company"], "role": row["role"], "folder": row["folder"],
                          "portal": rule["status"], "flags": flags, "ref": extra.get("ref", "")})
    return added, skipped


def _read_jd(path: Path) -> str:
    text = path.read_text(encoding="utf-8") if path.exists() else ""
    match = re.match(r"^---\n.*?\n---\n?(.*)$", text, re.S)
    return (match.group(1) if match else text).strip()


JD_SUFFIXES = (".txt", ".md", ".markdown", ".text", ".html", ".htm")


def _jd_text(ws, path: Path) -> str:
    """A saved job ad. Only text files, and never secrets.env: the text is copied into jd.md for agents to read."""
    if not path.is_file():
        raise ConfigError(f"no such file: {path}")
    if path.resolve() == ws.secrets.resolve() or path.suffix.lower() not in JD_SUFFIXES:
        raise ConfigError(f"--jd-file must be a saved job ad ({', '.join(JD_SUFFIXES)}), not {path.name}")
    return path.read_text(encoding="utf-8")


def _fill_stated(job) -> None:
    """Posted date and employment type the ad itself states, where the source gave none."""
    from ..sources._util import employment_type_from_text

    if not job.posted:
        job.posted = closing.posted_from_text(job.description, country=job.country)
    if not job.employment_type:
        job.employment_type = employment_type_from_text(job.description)


SKIP_LINES = 10


def _from_sweep(args, ws, cfg):
    from ..pipeline import grow_watchlist, load_candidates, save_candidates

    run_id, data = load_candidates(ws, args.from_sweep or None)
    picks = {p.strip() for p in (args.pick or "").split(",") if p.strip()}
    min_cfg = cfg.get("targets.min_score")
    chosen, skipped = [], []
    for cand in data.get("candidates") or []:
        cid = cand["cid"]
        if picks and cid not in picks:
            continue
        if cand.get("added"):
            skipped.append({"ref": cid, "reason": "already added", "detail": cand["added"]})
            continue
        agent = cand.get("score") or None
        value = agent.get("score") if agent else cand.get("prescore", 0)
        if not picks and getattr(args, "scored", False) and not agent:
            skipped.append({"ref": cid, "reason": "not scored", "detail": ""})
            continue
        if not picks:
            if agent and agent.get("verdict") == "skip":
                skipped.append({"ref": cid, "reason": "agent verdict skip", "detail": agent.get("reason_code", "")})
                continue
            threshold = args.min_score if args.min_score is not None else (min_cfg if agent else None)
            if threshold is not None and (value or 0) < threshold:
                kind = "score" if agent else "prescore"
                skipped.append({"ref": cid, "reason": f"{kind} {value} under {threshold}", "detail": ""})
                continue
        job = Job.from_dict(cand["job"])
        job.description = _read_jd(ws.sweeps / run_id / cand.get("jd", f"jd/{cid}.md"))
        chosen.append((job, {"ref": cid, "score": agent, "flags": list(cand.get("flags") or []), "value": value or 0}))
    per_company = getattr(args, "per_company", None)
    if per_company and not picks:
        kept, counts = [], {}
        for job, extra in sorted(chosen, key=lambda c: -c[1]["value"]):
            key = normalize(job.company)
            counts[key] = counts.get(key, 0) + 1
            if counts[key] > per_company:
                skipped.append({"ref": extra["ref"], "reason": f"over {per_company} for {job.company}", "detail": ""})
            else:
                kept.append((job, extra))
        chosen = kept
    missing = picks - {c["cid"] for c in data.get("candidates") or []}
    if missing:
        raise ConfigError(f"no such candidates in sweep {run_id}: {', '.join(sorted(missing))}")
    added, dupes = _add_rows(ws, cfg, chosen)
    if added:
        path = ws.sweeps / run_id / "candidates.json"
        with locked(path):
            _, fresh = load_candidates(ws, run_id)
            ids = {a["ref"]: a["id"] for a in added}
            for cand in fresh.get("candidates") or []:
                if cand["cid"] in ids:
                    cand["added"] = ids[cand["cid"]]
            save_candidates(ws, run_id, fresh)
    try:
        grow_watchlist(ws, cfg, [job for job, _ in chosen], via="add")
    except Exception:
        pass
    return run_id, added, skipped + dupes


def run(args, ws) -> int:
    cfg = load_config(ws)
    if getattr(args, "url_flag", None):
        if args.url and args.url != args.url_flag:
            raise ConfigError("give the link once, either as URL or as --url")
        args.url = args.url_flag
    if args.from_sweep is not None:
        run_id, added, skipped = _from_sweep(args, ws, cfg)
        summary = f"sweep {run_id}: added {len(added)}, skipped {len(skipped)}"
        reasons = {}
        for item in skipped:
            reasons[item["reason"]] = reasons.get(item["reason"], 0) + 1
        lines = [summary]
        lines += [f"  + {a['id']} {a['company']} | {a['role']} ({a['ref']}, portal {a['portal']})" for a in added]
        lines += [f"  - {s['ref']}: {s['reason']} {s.get('detail', '')}".rstrip() for s in skipped[:SKIP_LINES]]
        if len(skipped) > SKIP_LINES:
            lines.append(f"  ... {len(skipped) - SKIP_LINES} more skipped (--json lists them all)")
        if skipped:
            lines.append("skipped by reason: " + ", ".join(f"{k} {v}" for k, v in sorted(reasons.items())))
        lines.append(summary)       # again last, so a cut-off or tailed output still shows the totals
        emit(args, {"run": run_id, "added": added, "skipped": skipped}, "\n".join(lines))
        return 0

    filters = Filters(cfg)
    if args.jd_file:
        if not args.company or not args.role:
            raise ConfigError("--jd-file needs --company and --role")
        description = _jd_text(ws, Path(args.jd_file).expanduser())
        job = Job(company=args.company, title=args.role, url=args.url or "", apply_url=args.url or "",
                  location=args.location or "", country=(args.country or "").upper(), source="manual",
                  description=description)
    elif args.url:
        from ..pipeline import sources_module

        mod = sources_module()
        if mod.check_live(args.url) is False:
            emit(args, {"added": [], "skipped": [{"ref": args.url, "reason": "closed"}]},
                 f"closed: {args.url} is no longer live")
            return EXIT_FAIL
        try:
            job = mod.read_url(args.url)
        except SourceError as exc:
            if getattr(exc, "status", None) in (404, 410):
                emit(args, {"added": [], "skipped": [{"ref": args.url, "reason": "closed"}]},
                     f"closed: {args.url} ({exc})")
                return EXIT_FAIL
            raise NeedsHuman(f"could not read {args.url} ({exc}). Save the text and use --jd-file")
        if not job.url:
            job.url = args.url
    else:
        raise ConfigError("give a URL, --from-sweep or --jd-file")
    _fill_stated(job)
    if args.closes:
        job.closes = closing.parse(args.closes, country=job.country)
        if not job.closes:
            raise ConfigError(f"--closes: cannot read '{args.closes}' as a date (use YYYY-MM-DD)")
    flags = _screen_flags(filters, job)
    added, skipped = _add_rows(ws, cfg, [(job, {"ref": args.url or args.jd_file, "flags": flags,
                                                "force": args.force})])
    if args.url and not args.jd_file:
        try:
            from ..pipeline import grow_watchlist
            grow_watchlist(ws, cfg, [job], via="add")
        except Exception:
            pass
    if not added:
        s = skipped[0]
        emit(args, {"added": [], "skipped": skipped}, f"duplicate: {s['detail']} (use --force to add anyway)")
        return EXIT_FAIL
    a = added[0]
    emit(args, {"added": added, "skipped": []},
         f"{a['id']} {a['company']} | {a['role']} added ({a['folder']}, portal {a['portal']})"
         + (f"\n  flags: {'; '.join(a['flags'])}" if a["flags"] else ""))
    return 0


def register(subparsers, common):
    parser = subparsers.add_parser("add", parents=[common], help="add a job link, sweep candidates or a saved ad")
    parser.add_argument("url", nargs="?", help="a job link")
    parser.add_argument("--from-sweep", nargs="?", const="", metavar="RUN", help="add candidates from a sweep (default: latest)")
    parser.add_argument("--pick", help="comma separated candidate ids, e.g. c0001,c0004")
    parser.add_argument("--min-score", type=int, help="only candidates at or above this (agent score, else prescore)")
    parser.add_argument("--scored", action="store_true", help="only candidates a researcher scored (skips unscored ones)")
    parser.add_argument("--per-company", type=int, metavar="N", help="at most N new jobs per employer, best scores first")
    parser.add_argument("--jd-file", help="a saved job ad (text or markdown)")
    parser.add_argument("--url", dest="url_flag", metavar="URL", help="with --jd-file: the posting's link")
    parser.add_argument("--company")
    parser.add_argument("--role")
    parser.add_argument("--location")
    parser.add_argument("--country")
    parser.add_argument("--closes", metavar="DATE", help="the closing date, when the ad gives one (YYYY-MM-DD); "
                        "otherwise it is read from the ad's text")
    parser.add_argument("--force", action="store_true", help="add even if it looks like a duplicate")
    parser.set_defaults(func=run)
