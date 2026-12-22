"""jk recheck: close tracker rows whose postings are gone.

Only a definite "gone" (check_live returns False) closes a row; "cannot tell"
leaves it alone and is reported. A link to an employer's own careers page that
carries a Greenhouse job id (`?gh_jid=123`) is asked of the Greenhouse job board
API. The board and id in the row's source id are trusted; boards listed for the
company by name (watchlist, sources.boards, board pack) close a row only after the
board is confirmed to be the one behind the link's host. With no board known the
page itself is read as before, and the row says why it could not tell.
"""

import concurrent.futures as cf
from urllib.parse import urlsplit

from .. import net
from ..cli import emit
from ..tracker import Tracker

GREENHOUSE_API = "boards-api.greenhouse.io"


def _host(url) -> str:
    host = (urlsplit(str(url or "")).hostname or "").lower()
    return host[4:] if host.startswith("www.") else host


def _source_url(ws, row) -> str:
    """The link the job was found at (jd.md source_url), for rows whose apply link is not on Greenhouse."""
    if not row.get("folder") or _host(row["apply_url"]).endswith("greenhouse.io"):
        return ""
    from ..jobfolder import folder_for
    try:
        return str(folder_for(ws, row).read_jd()[0].get("source_url") or "")
    except Exception:
        return ""


def _target(row, jid, link, listed):
    """(job id, boards, host to confirm) to ask Greenhouse, or None when no board is known."""
    parts = str(row.get("source_id") or "").split(":")
    if len(parts) >= 2 and parts[0] == "greenhouse" and parts[1]:
        return (parts[2] if len(parts) >= 3 and parts[2].isdigit() else jid), [parts[1]], ""
    from ..text import same_company
    boards = []
    for entry in listed:
        slug = str(entry.get("slug") or "")
        if slug and slug not in boards and same_company(row["company"], str(entry.get("company") or "")):
            boards.append(slug)
    return (jid, boards, _host(link)) if boards else None


def _listed_greenhouse(ws) -> list:
    """Greenhouse boards with a company name: the watchlist, sources.boards, then the board pack."""
    from ..config import load_config
    from ..pipeline import load_pack_boards, read_watchlist
    entries = list(read_watchlist(ws))
    try:
        entries += [b for b in load_config(ws, strict=False).get("sources.boards") or [] if isinstance(b, dict)]
    except Exception:
        pass
    entries += load_pack_boards()
    return [e for e in entries if str(e.get("ats") or "").lower() == "greenhouse"]


def run(args, ws) -> int:
    from ..pipeline import sources_module

    mod = sources_module()
    statuses = {s.strip() for s in args.status.split(",") if s.strip()}
    rows = [r for r in Tracker(ws).rows() if r["status"] in statuses and r.get("apply_url")]
    if args.limit:
        rows = rows[:args.limit]
    listed = _listed_greenhouse(ws)

    def check(row):
        """(row, live, why, Greenhouse target or None). The source_url gh_jid is used only when it is on
        the apply link's host, or when the apply link itself cannot tell."""
        url = row["apply_url"]
        link = url if mod.greenhouse_jid(url) else ""
        source = "" if link else _source_url(ws, row)
        if mod.greenhouse_jid(source) and _host(source) == _host(url):
            link = source
        try:
            target = _target(row, mod.greenhouse_jid(link), link, listed) if link else None
            if target:
                return row, None, "", target
            live = mod.check_live(url)
            if live is None and not link and mod.greenhouse_jid(source):
                link = source
                target = _target(row, mod.greenhouse_jid(link), link, listed)
                if target:
                    return row, None, "", target
            if live is None and link:
                return row, None, (f"gh_jid={mod.greenhouse_jid(link)} but no Greenhouse board is known "
                                   f"for {row['company']}"), None
            return row, live, "", None
        except Exception:
            return row, None, "", None

    def ask(target):
        try:
            return mod.greenhouse_live(target[0], target[1], confirm_host=target[2])
        except Exception:
            return None, ""

    with cf.ThreadPoolExecutor(max(1, min(args.workers, 16))) as pool:
        results = list(pool.map(check, rows))
        pending = [i for i, result in enumerate(results) if result[3]]
        if pending:   # every request in this block goes to the Greenhouse API, so the host guard fits them all
            with net.only_hosts(lambda host: host == GREENHOUSE_API, "Greenhouse API host"):
                answers = list(pool.map(ask, [results[i][3] for i in pending]))
            for i, (live, why) in zip(pending, answers):
                results[i] = (results[i][0], live, why, None)
    gone = [(row, why) for row, live, why, _ in results if live is False]
    unknown = [(row, why) for row, live, why, _ in results if live is None]
    why = {row["id"]: text for row, live, text, _ in results if text and live is not True}
    closed = []
    if gone:
        with Tracker(ws).edit() as editor:
            for row, text in gone:
                current = editor.get(row["id"])
                if current["status"] in statuses:   # it may have moved on while we checked
                    editor.set_status(row["id"], "closed", code="closed", reason=text or "posting no longer live")
                    closed.append(row["id"])

    def line(mark, row):
        note = f" ({why[row['id']]})" if row["id"] in why else ""
        return f"  {mark} {row['id']} {row['company']} | {row['role']}{note}"

    lines = [f"checked {len(results)}: {len(closed)} closed, {len(unknown)} could not tell, "
             f"{len(results) - len(gone) - len(unknown)} live"]
    lines += [line("closed", r) for r, _ in gone if r["id"] in closed]
    lines += [line("?     ", r) for r, _ in unknown]
    emit(args, {"checked": len(results), "closed": closed, "unknown": [r["id"] for r, _ in unknown], "why": why},
         "\n".join(lines))
    return 0


def register(subparsers, common):
    parser = subparsers.add_parser("recheck", parents=[common], help="close jobs whose postings are gone")
    parser.add_argument("--status", default="backlog,parked", help="statuses to check (comma separated)")
    parser.add_argument("--limit", type=int)
    parser.add_argument("--workers", type=int, default=6)
    parser.set_defaults(func=run)
