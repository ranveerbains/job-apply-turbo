"""jk salary ID: the pay figure a form gets for this job, and why.

Reads config.yaml `salary`, the job's track (spec.json, else score.json), its
company type (config.yaml company lists, else jd.md) and the posted band
(jd.md). The gate works the figure out the same way and fails a form that
holds a different one.

--band TEXT records a band seen on the posting or form that the source did not
carry; --company-type T --why TEXT records which salary.company_types entry
the employer falls under, with the evidence. Both go into jd.md, where the
vetter and the gate read them.

Exit 0 enter the figure, 1 skip the job, 4 the user decides.
"""

from ..cli import emit
from ..errors import CheckFailed, ConfigError
from ..locking import locked
from ..salary import PER_YEAR, band_in_text, convert, show
from ..safety import JobContext

EXIT = {"enter": 0, "skip": 1, "ask": 4}


def _record(ctx, args) -> list:
    changes = {}
    if args.company_type is not None:
        types = ctx.config.get("salary.company_types") or {}
        if args.company_type and args.company_type not in types:
            raise ConfigError(f"'{args.company_type}' is not in salary.company_types "
                              f"({', '.join(types) or 'none defined'})")
        if args.company_type and not (args.why or "").strip():
            raise ConfigError("--company-type needs --why: the evidence from the posting or company site")
        changes["company_type"] = args.company_type or None
        changes["company_type_why"] = (args.why or "").strip() or None
    if args.band is not None:
        changes["salary_band"] = args.band.strip() or None
    if not changes:
        return []
    if not ctx.folder.jd.exists():
        raise CheckFailed(f"{ctx.id}: jd.md is missing")
    with locked(ctx.folder.jd):
        meta, description = ctx.folder.read_jd()
        for key, value in changes.items():
            if value is None:
                meta.pop(key, None)
            else:
                meta[key] = value
        ctx.folder.write_jd(meta, description)
    ctx.meta = meta
    ctx._salary = None
    return [f"recorded in jd.md: {', '.join(f'{k}={v!r}' for k, v in changes.items())}"]


def run(args, ws) -> int:
    ctx = JobContext(ws, args.id.upper())
    notes = _record(ctx, args)
    d = ctx.salary_decision()
    unit = f"{d['currency']} per {d['period']}" if d["currency"] or d["period"] else ""
    data = {key: d.get(key) for key in ("action", "figure", "floor", "current", "currency", "period", "reason",
                                        "source", "track", "track_from", "company_type", "company_type_from",
                                        "band_text", "band_from", "band")}
    data["job_id"] = ctx.id
    if args.period and d["period"]:
        data["in_period"] = {"period": args.period,
                             **{k: round(convert(d[k], d["period"], args.period), 2) if d.get(k) is not None
                                else None for k in ("figure", "floor", "current")}}
    lines = notes + [f"{ctx.id} {ctx.company} | {ctx.role} ({ctx.country or 'no country'})",
                     f"  track:        {d['track'] or 'not recorded'}" + (f" ({d['track_from']})" if d["track_from"] else ""),
                     f"  company type: {d['company_type'] or 'not recorded'}"
                     + (f" ({d['company_type_from']})" if d["company_type_from"] else ""),
                     f"  posted band:  {d['band_text'] or 'none'}" + (f" ({d['band_from']})" if d["band_from"] else "")]
    stated = "" if d["band_text"] else band_in_text(ctx.description)
    data["band_in_ad"] = stated
    if stated:
        lines.append(f"  the ad states pay ({stated}) that jd.md does not record: run ./jk salary {ctx.id} "
                     f"--band \"{stated}\" first (the gate asks until it is recorded)")
    if d.get("band"):
        lines.append(f"                = {show(d['band']['low'])} to {show(d['band']['high'])} {unit}")
    if d["source"]:
        lines.append(f"  figures from: {d['source']}")
    if d["action"] == "enter":
        extra = ""
        if data.get("in_period"):
            extra = f" (= {show(data['in_period']['figure'])} per {args.period})"
        lines.append(f"  ENTER:        {show(d['figure'])} {unit}{extra}")
    else:
        lines.append(f"  {'SKIP' if d['action'] == 'skip' else 'ASK THE USER'}")
    lines += [f"  floor:        {show(d['floor'])}   current: "
              f"{show(d['current']) if d['current'] is not None else 'not set'}", f"  why:          {d['reason']}"]
    emit(args, data, "\n".join(lines))
    return EXIT[d["action"]]


def register(subparsers, common):
    parser = subparsers.add_parser("salary", parents=[common], help="the pay figure a form gets for a job")
    parser.add_argument("id")
    parser.add_argument("--period", choices=list(PER_YEAR), help="also show the figures in this pay period")
    parser.add_argument("--band", help='record the posted band, e.g. "GBP 40,000-48,000 per year" ("" clears it)')
    parser.add_argument("--company-type", dest="company_type",
                        help="record the salary.company_types id this employer falls under (\"\" clears it)")
    parser.add_argument("--why", help="evidence for --company-type, from the posting or the company's site")
    parser.set_defaults(func=run)
