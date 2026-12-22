"""Suggested job sites: offered at setup, matched by industry and country, never swept until picked."""

import json

import yaml

from jobkit import paths
from jobkit.cli import main
from jobkit.config import load_config
from jobkit.pipeline import plan_sources
from jobkit.suggested import KINDS, for_config, load


def _edit(ws, change):
    data = yaml.safe_load(ws.config.read_text())
    change(data)
    ws.config.write_text(yaml.safe_dump(data))


def test_pack_entries_are_well_formed():
    entries = load()
    assert entries
    for s in entries:
        assert s["kind"] in KINDS, s
        assert str(s["url"]).startswith("https://"), s
        assert s.get("name") and s.get("terms") and s.get("why"), s
        assert s.get("industries") and s.get("countries"), s


def test_matches_industry_and_country_and_skips_configured(persona):
    ws = persona("developer")
    _edit(ws, lambda d: (d.setdefault("sources", {}).update(industries=["crypto"]),
                         d["targets"].update(locations=[{"country": "SG", "places": ["Singapore"]}])))
    names = {s["name"]: s for s in for_config(load_config(ws))}
    assert "web3.career" in names and "cryptocurrencyjobs.co" in names
    assert "UOB" not in names                      # finance only
    assert names["web3.career"]["config_key"] == "sources.agent_boards"
    assert names["web3.career"]["entry"]["url"] == "https://web3.career"
    _edit(ws, lambda d: d["sources"].update(agent_boards=[{"name": "web3.career", "url": "https://web3.career"}]))
    assert "web3.career" not in {s["name"] for s in for_config(load_config(ws))}


def test_country_filter_and_workday_entry_shape(persona):
    ws = persona("developer")
    _edit(ws, lambda d: (d.setdefault("sources", {}).update(industries=["finance"]),
                         d["targets"].update(locations=[{"country": "GB", "places": ["London"]}])))
    found = {s["name"]: s for s in for_config(load_config(ws))}
    assert "Barclays" in found and "UOB" not in found and "DBS" not in found
    assert found["Barclays"]["config_key"] == "sources.workday"
    assert set(found["Barclays"]["entry"]) == {"company", "url"}


def test_suggestions_are_never_swept_until_picked(persona, capsys):
    ws = persona("developer")
    _edit(ws, lambda d: (d.setdefault("sources", {}).update(industries=["finance", "crypto"]),
                         d["targets"].update(locations=[{"country": "SG", "places": ["Singapore"]}])))
    planned = plan_sources(ws, load_config(ws), depth="deep")
    sources = planned[0] if isinstance(planned, tuple) else planned
    text = json.dumps(sources, default=str)
    assert "uobgroup.wd3" not in text and "cryptocurrencyjobs.co" not in text
    assert main(["sources", "--suggested", "--json"]) == 0
    listed = json.loads(capsys.readouterr().out)
    assert any(s["name"] == "UOB" for s in listed)
    assert (paths.PACKS / "suggested_sources.yaml").exists()
