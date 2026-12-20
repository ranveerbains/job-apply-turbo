"""Job folders arranged as applications/<status bucket>/<Country>/<J0001_Company_Role>. No network."""

from pathlib import Path

from jobkit.cli import main
from jobkit.config import dump_yaml, load_yaml
from jobkit.jobfolder import add_job, folder_for
from jobkit.layout import country_dir
from jobkit.models import Job
from jobkit.tracker import Tracker


def _add(ws, company="Northwind", role="Finance Analyst", country="GB", location="London"):
    with Tracker(ws).edit() as ed:
        row = add_job(ws, ed, Job(company=company, title=role, url=f"https://open.example/{company}",
                                  apply_url=f"https://open.example/{company}", location=location, country=country,
                                  description="Join our finance team."))
    return row["id"]


def _folder(ws, job_id) -> str:
    return Path(Tracker(ws).get(job_id)["folder"]).as_posix()


def test_country_names():
    assert country_dir({"country": "GB"}) == "UK"
    assert country_dir({"country": "HK"}) == "HongKong"
    assert country_dir({"country": "SG"}) == "Singapore"
    assert country_dir({"country": "", "location": "Remote"}) == "Remote"
    assert country_dir({"country": ""}) == "Unknown"


def test_folder_follows_status(persona):
    ws = persona("accountant")
    job_id = _add(ws)
    assert _folder(ws, job_id) == f"applications/pending/UK/{job_id}_Northwind_FinanceAnalyst"
    assert (ws.path / _folder(ws, job_id) / "jd.md").exists()
    assert main(["tracker", "status", job_id, "skipped", "--reason", "not a fit"]) == 0
    assert _folder(ws, job_id) == f"applications/skipped/UK/{job_id}_Northwind_FinanceAnalyst"
    assert (ws.path / _folder(ws, job_id) / "jd.md").exists()
    assert not (ws.applications / "pending").exists()          # empty bucket and country folders are removed
    # an imported or outcome change moves it again
    assert main(["tracker", "status", job_id, "backlog"]) == 0
    assert main(["record", job_id, "submitted-by-user"]) == 0
    assert _folder(ws, job_id).startswith("applications/done/UK/")
    assert main(["tracker", "set", job_id, "country=SG"]) == 0
    assert _folder(ws, job_id).startswith("applications/done/Singapore/")
    assert folder_for(ws, Tracker(ws).get(job_id)).jd.exists()


def test_flat_layout_and_arrange(persona, capsys):
    ws = persona("accountant")
    config = load_yaml(ws.config)
    config.setdefault("documents", {})["folder_layout"] = "flat"
    dump_yaml(ws.config, config)
    first, second = _add(ws), _add(ws, company="Fabrikam", country="HK", location="Hong Kong")
    assert _folder(ws, first) == f"applications/{first}_Northwind_FinanceAnalyst"
    assert main(["tracker", "status", second, "closed"]) == 0
    assert _folder(ws, second) == f"applications/{second}_Fabrikam_FinanceAnalyst"

    config["documents"]["folder_layout"] = "by_status_country"
    dump_yaml(ws.config, config)
    capsys.readouterr()
    assert main(["tracker", "arrange", "--dry-run"]) == 0
    assert "applications/closed/HongKong/" in capsys.readouterr().out
    assert _folder(ws, second).count("/") == 1                   # dry run moved nothing
    assert main(["tracker", "arrange"]) == 0
    assert _folder(ws, first) == f"applications/pending/UK/{first}_Northwind_FinanceAnalyst"
    assert _folder(ws, second) == f"applications/closed/HongKong/{second}_Fabrikam_FinanceAnalyst"
    assert (ws.path / _folder(ws, second) / "jd.md").exists()
    capsys.readouterr()
    assert main(["tracker", "arrange"]) == 0
    assert "moved 0" in capsys.readouterr().out


def test_folder_moved_by_hand_is_still_found(persona):
    ws = persona("accountant")
    job_id = _add(ws)
    row = Tracker(ws).get(job_id)
    old = ws.path / row["folder"]
    (ws.applications / "elsewhere").mkdir()
    old.rename(ws.applications / "elsewhere" / old.name)
    assert folder_for(ws, row).jd.exists()


def test_user_approved_waives_min_score_for_one_job(persona, tmp_path, capsys):
    import json
    ws = persona("accountant")
    job_id = _add(ws, role="Management Accountant")
    low = tmp_path / "low.json"
    low.write_text(json.dumps({"score": 10, "verdict": "caveats"}))
    assert main(["score", job_id, "--file", str(low)]) == 0
    capsys.readouterr()
    assert main(["screen", job_id]) == 1
    assert f"tracker set {job_id} user_approved=score" in capsys.readouterr().out
    assert main(["tracker", "set", job_id, "user_approved=bogus"]) != 0
    assert main(["tracker", "set", job_id, "user_approved=Score"]) == 0
    assert Tracker(ws).get(job_id)["user_approved"] == "score"
    capsys.readouterr()
    main(["screen", job_id])
    out = capsys.readouterr().out
    assert "the user approved this job anyway" in out and "under min_score." not in out


def test_queue_and_run_next_by_track(persona, capsys):
    ws = persona("accountant")
    config = load_yaml(ws.config)
    config["tracks"].append({"id": "audit", "name": "Audit", "titles": ["Auditor"]})
    dump_yaml(ws.config, config)
    finance, audit = _add(ws, company="Northwind"), _add(ws, company="Fabrikam", role="Auditor")
    capsys.readouterr()
    assert main(["queue", "--track", "audit", "--json"]) == 0
    import json
    ids = [i["id"] for i in json.loads(capsys.readouterr().out)["queue"]]
    assert ids == [audit]
    assert main(["queue", "--track", "nope"]) != 0
    assert main(["run", "start", "--count", "2", "--parallel", "2"]) == 0
    capsys.readouterr()
    assert main(["run", "next", "--n", "2", "--track", "audit", "--json"]) == 0
    claimed = [c["id"] for c in json.loads(capsys.readouterr().out)["claimed"]]
    assert claimed == [audit] and Tracker(ws).get(finance)["status"] == "backlog"
