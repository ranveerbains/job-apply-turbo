"""jk score REF --file F: validate an agent's score and store it.

REF is a job id (writes score.json in the job folder and the tracker Score
column) or a sweep candidate (`c0001` in the latest sweep, or `<run>/c0001`).
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

from ..cli import emit
from ..config import load_config
from ..errors import CheckFailed
from ..jobfolder import folder_for
from ..locking import locked
from ..tracker import REASON_CODES, Tracker

VERDICTS = ("apply", "caveats", "skip")
LISTS = ("met", "gaps", "dealbreakers")


def validate(data, track_ids=()) -> tuple:
    """(clean score dict, list of problems)."""
    problems = []
    if not isinstance(data, dict):
        return {}, ["the score must be a JSON object"]
    out = dict(data)
    score = data.get("score")
    if isinstance(score, bool) or not isinstance(score, (int, float)) or not 0 <= score <= 100:
        problems.append("score must be a number from 0 to 100")
    else:
        out["score"] = int(round(score))
    if data.get("verdict") not in VERDICTS:
        problems.append(f"verdict must be one of {', '.join(VERDICTS)}")
    code = data.get("reason_code") or ""
    if code and code not in REASON_CODES:
        problems.append(f"reason_code must be one of {', '.join(REASON_CODES)}")
    if data.get("verdict") == "skip" and not code:
        problems.append("a skip verdict needs a reason_code")
    years = data.get("years_required")
    if years is not None and (isinstance(years, bool) or not isinstance(years, int) or not 0 <= years <= 40):
        problems.append("years_required must be a whole number or null")
    if data.get("track") and track_ids and data["track"] not in track_ids:
        problems.append(f"track must be one of {', '.join(track_ids)}")
    for key in LISTS:
        value = data.get(key, [])
        if not isinstance(value, list) or not all(isinstance(v, str) for v in value):
            problems.append(f"{key} must be a list of strings")
    for key in ("notes", "reason_code", "track"):
        if key in data and data[key] is not None and not isinstance(data[key], str):
            problems.append(f"{key} must be text")
    out.setdefault("years_required", None)
    for key in LISTS:
        out.setdefault(key, [])
    for key in ("track", "reason_code", "notes"):
        out[key] = out.get(key) or ""
    return out, problems


def _read(path: str):
    text = sys.stdin.read() if path == "-" else Path(path).read_text(encoding="utf-8")
    try:
        return json.loads(text)
    except json.JSONDecodeError as exc:
        raise CheckFailed(f"score file is not valid JSON: {exc}")


def run(args, ws) -> int:
    from ..pipeline import load_candidates, resolve_candidate, save_candidates

    cfg = load_config(ws)
    data, problems = validate(_read(args.file), [t.get("id") for t in cfg.get("tracks") or []])
    if problems:
        raise CheckFailed("; ".join(problems))
    ref = args.ref
    if ref.upper().startswith("J") and ref[1:].isdigit():
        tracker = Tracker(ws)
        with tracker.edit() as editor:
            row = editor.get(ref.upper())
            folder = folder_for(ws, row)
            folder.write_json(folder.score, data)
            editor.update(row["id"], score=data["score"])
        emit(args, {"id": row["id"], "score": data}, f"{row['id']}: score {data['score']} ({data['verdict']}) saved")
        return 0
    run_id, cid = resolve_candidate(ws, ref)
    path = ws.sweeps / str(run_id) / "candidates.json"
    with locked(path):
        run_id, sweep = load_candidates(ws, run_id)
        for cand in sweep["candidates"]:
            if cand["cid"] == cid:
                cand["score"] = data
                break
        else:
            raise CheckFailed(f"no candidate {cid} in sweep {run_id}")
        save_candidates(ws, run_id, sweep)
    emit(args, {"run": run_id, "cid": cid, "score": data}, f"{run_id}/{cid}: score {data['score']} ({data['verdict']}) saved")
    return 0


def register(subparsers, common):
    parser = subparsers.add_parser("score", parents=[common], help="store an agent's score for a job or candidate")
    parser.add_argument("ref", help="job id (J0001) or candidate (c0001 or <run>/c0001)")
    parser.add_argument("--file", required=True, help="score JSON file, or - for stdin")
    parser.set_defaults(func=run)
