"""Pay figures: market rows by track and company type, posted bands, periods, and the gate re-checking them.

All figures and employers are invented.
"""

import json

import pytest

from jobkit import salary
from jobkit.cli import main
from jobkit.config import Config, DEFAULTS, _merge, load_yaml, validate
from jobkit.safety import JobContext, precheck
from test_safety import gate_json, good_dump, ready, save_dump, set_config  # noqa: F401 (ready is a fixture)

TRACKS = [{"id": "backend", "name": "Backend", "titles": ["Backend Developer"]},
          {"id": "platform", "name": "Platform", "titles": ["Platform Engineer"]}]
TYPES = {"startup": {"means": "Private companies under 200 people", "companies": ["Tallgrass Labs"]},
         "public": {"means": "Government bodies and publicly funded services", "companies": []}}
ROWS = [{"track": "platform", "expected": 60000, "floor": 52000},
        {"company_type": "public", "expected": 50000},
        {"track": "platform", "company_type": "startup", "expected": 64000},
        {"track": ["backend", "platform"], "company_type": "public", "expected": 51000, "floor": 47000}]
MARKET = {"currency": "GBP", "period": "year", "expected": 55000, "floor": 48000, "rows": ROWS}


def cfg(market=None, **salary_settings):
    data = _merge(DEFAULTS, {"tracks": TRACKS, "salary": {"company_types": TYPES, "markets": {"GB": market or MARKET},
                                                          **salary_settings}})
    return Config(data)


def decide(config, track="backend", kind="startup", band="", country="GB"):
    return salary.decide(config, {"country": country, "company": "Example Co", "track": track,
                                  "company_type": kind, "band_text": band})


# ---------------------------------------------------------------- lookup

@pytest.mark.parametrize("track,kind,expected,floor,row", [
    ("backend", "startup", 55000, 48000, None),     # no row fits: the market's own figure
    ("platform", None, None, None, None),          # a platform row depends on company type: not recorded
    ("platform", "startup", 64000, 48000, 3),      # track and type beat track alone; floor from the market
    ("platform", "public", 51000, 47000, 4),       # two keys beat the company-type-only row 2
    ("backend", "public", 51000, 47000, 4),        # a list of tracks matches either
])
def test_lookup_picks_the_most_specific_row(track, kind, expected, floor, row):
    picked = salary.lookup(MARKET, track, kind)
    if expected is None:
        assert picked["needs"] == ["company_type"]
        return
    assert (picked["expected"], picked["floor"], picked["row"], picked["needs"]) == (expected, floor, row, [])


def test_equally_specific_rows_take_the_first_listed():
    market = dict(MARKET, rows=[{"track": "platform", "expected": 61000}, {"company_type": "public", "expected": 50000}])
    assert salary.lookup(market, "platform", "public")["expected"] == 61000


def test_unknown_track_is_needed_only_when_a_row_uses_track():
    assert salary.lookup(MARKET, None, "startup")["needs"] == ["track"]
    only_types = dict(MARKET, rows=[{"company_type": "public", "expected": 50000}])
    assert salary.lookup(only_types, None, "startup")["needs"] == []
    no_type_rows = dict(MARKET, rows=[{"track": "platform", "company_type": "startup", "expected": 64000}])
    assert salary.lookup(no_type_rows, "backend", None)["needs"] == []
    assert salary.lookup(no_type_rows, "platform", None)["needs"] == ["company_type"]


def test_a_single_figure_market_works_as_before():
    old = cfg({"currency": "GBP", "period": "year", "expected": 46000, "floor": 40000})
    d = decide(old, track=None)
    assert (d["action"], d["figure"], d["floor"], d["source"]) == ("enter", 46000, 40000, "the market's own figure")


def test_no_matching_row_asks_when_the_user_chose_that():
    d = decide(cfg(no_row="ask"), "backend", "startup")
    assert d["action"] == "ask" and "salary.no_row is ask" in d["reason"]
    assert decide(cfg(), "backend", "startup")["figure"] == 55000
    rows_only = dict(MARKET, expected=None)
    assert decide(cfg(rows_only), "backend", "startup")["action"] == "ask"


def test_missing_market_and_unrecorded_company_type_ask():
    assert "no entry for US" in decide(cfg(), country="US")["reason"]
    d = decide(cfg(), "platform", None)
    assert d["action"] == "ask" and "company type" in d["reason"] and d["floor"] is None


# ---------------------------------------------------------------- bands

@pytest.mark.parametrize("rule,band,figure", [
    ("midpoint", "", 55000),                          # no band: own figure
    ("midpoint", "GBP 50,000 - 70,000", 60000),       # band contains the figure: its middle is higher
    ("midpoint", "GBP 52,000 - 56,000", 55000),       # own figure above the middle: own figure
    ("midpoint", "£60k-£80k per annum", 70000),       # band above: middle
    ("figure", "GBP 60,000 - 80,000", 55000),         # the user chose their own figure
    ("top", "GBP 50,000 - 70,000", 70000),
    ("midpoint", "GBP 45,000 - 50,000", 50000),       # tops out under the figure, over the floor: its top
    ("figure", "GBP 45,000 - 50,000", 50000),
    ("midpoint", "GBP 58,000", 58000),                # one posted number
    ("midpoint", "GBP 50,000 - 70,000 plus 10% bonus", 60000),
])
def test_band_rules(rule, band, figure):
    d = decide(cfg(band_rule=rule), band=band)
    assert (d["action"], d["figure"]) == ("enter", figure), d["reason"]


def test_band_midpoint_rounds_up_but_never_past_the_top():
    market = dict(MARKET, round_to=1000)
    assert decide(cfg(market), band="GBP 55,000 - 66,500")["figure"] == 61000     # 60,750 up to 61,000
    assert decide(cfg(market), band="GBP 60,100 - 60,300")["figure"] == 60300     # 61,000 capped at the top
    assert decide(cfg(market), band="GBP 58,000 - 62,000")["figure"] == 60000     # already round


@pytest.mark.parametrize("choice,action,figure", [("apply_at_top", "enter", 40000), ("ask", "ask", None),
                                                  ("skip", "skip", None)])
def test_band_under_the_floor_follows_below_band(choice, action, figure):
    d = decide(cfg(below_band=choice), band="GBP 35,000 - 40,000")
    assert (d["action"], d["figure"]) == (action, figure)


def test_band_in_another_currency_goes_to_the_user():
    d = decide(cfg(), band="USD 70,000 - 90,000")
    assert d["action"] == "ask" and "USD" in d["reason"]


# ---------------------------------------------------------------- periods

def test_monthly_market_and_bands_in_other_periods():
    monthly = {"currency": "SGD", "period": "month", "expected": 5000, "floor": 4200}
    config = Config(_merge(DEFAULTS, {"tracks": TRACKS, "salary": {"markets": {"SG": monthly}}}))
    d = decide(config, country="SG", band="SGD 66,000 - 78,000 per year")      # 5,500 - 6,500 a month
    assert (d["figure"], d["period"]) == (6000, "month")
    d = decide(config, country="SG", band="SGD 30 - 40 per hour")              # 5,200 - 6,933 a month
    assert d["figure"] == pytest.approx((5200 + 2080 * 40 / 12) / 2)
    assert salary.convert(60000, "year", "month") == 5000 and salary.convert(25, "hour", "week") == 1000


def test_band_without_a_period_is_read_in_the_markets_period():
    monthly = {"currency": "SGD", "period": "month", "expected": 5000, "floor": 4200}
    config = Config(_merge(DEFAULTS, {"tracks": TRACKS, "salary": {"markets": {"SG": monthly}}}))
    assert decide(config, country="SG", band="SGD 5,000 - 6,000")["figure"] == 5500


# ---------------------------------------------------------------- validation

def test_config_validation_of_rows_and_company_types():
    good = _merge(DEFAULTS, {"tracks": TRACKS, "salary": {"company_types": TYPES, "markets": {"GB": MARKET}}})
    assert validate(good) == []
    bad_rows = [{"expected": 50000},                                     # no key
                {"track": "design", "expected": 50000},                  # unknown track
                {"company_type": "charity", "expected": 50000},          # undeclared type
                {"track": "platform", "expected": 0},                    # no figure
                {"track": "platform", "expected": 61000, "bonus": 5},    # repeats row 4's key; unknown key
                {"track": "platform", "expected": 60000}]
    bad = _merge(DEFAULTS, {"tracks": TRACKS, "salary": {
        "band_rule": "bottom", "no_row": "guess",
        "company_types": {"startup": {"companies": ["Tallgrass Labs"]},
                          "small": {"means": "Small firms", "companies": ["Tallgrass Labs Ltd"]}},
        "markets": {"GB": {"currency": "GBP", "period": "fortnight", "expected": 50000, "rows": bad_rows}}}})
    errors = "\n".join(validate(bad))
    for needle in ("salary.band_rule must be one of", "salary.no_row must be one of", "startup needs 'means'",
                   "period must be one of", "rows[1] needs a track, a company_type", "unknown track 'design'",
                   "company_type 'charity' is not in salary.company_types", "rows[4].expected must be a number",
                   "rows[5]: unknown keys ['bonus']", "rows[6] repeats rows[4]"):
        assert needle in errors, needle


def test_company_listed_under_two_types_is_an_error():
    types = {"a": {"means": "A", "companies": ["Tallgrass Labs"]}, "b": {"means": "B", "companies": ["tallgrass labs"]}}
    assert any("listed under both" in e for e in validate(_merge(DEFAULTS, {"salary": {"company_types": types}})))


def test_skeleton_and_personas_stay_valid():
    from jobkit.paths import ROOT
    skeleton = load_yaml(ROOT / "jobkit" / "templates" / "config.skeleton.yaml")
    assert {"band_rule", "no_row", "company_types"} <= set(skeleton["salary"])
    for name in ("developer", "nurse", "accountant"):
        from jobkit.config import prepare
        assert validate(prepare(load_yaml(ROOT / "examples" / "personas" / name / "config.yaml"))) == []


# ---------------------------------------------------------------- a job: the command and the gate

def salary_json(job_id, capsys, *extra):
    capsys.readouterr()
    code = main(["salary", job_id, "--json", *extra])
    return code, json.loads(capsys.readouterr().out)


def test_command_reports_the_figure_and_the_inputs_it_used(ready, capsys):
    ws, job_id, folder = ready
    code, out = salary_json(job_id, capsys, "--period", "month")
    assert code == 0 and out["figure"] == 115000 and out["track"] == "backend" and out["track_from"] == "spec.json"
    assert out["in_period"]["figure"] == pytest.approx(9583.33)


def test_company_type_comes_from_config_lists_first_then_jd_md(ready, capsys):
    ws, job_id, folder = ready
    set_config(ws, **{"salary.company_types": {
        "startup": {"means": "Private companies under 200 people", "companies": []},
        "enterprise": {"means": "Companies over 5,000 people", "companies": ["Example Widgets"]}},
        "salary.markets.CA.rows": [{"company_type": "startup", "expected": 120000},
                                   {"company_type": "enterprise", "expected": 125000}]})
    code, out = salary_json(job_id, capsys)
    assert out["company_type"] == "enterprise" and out["figure"] == 125000
    assert "salary.company_types.enterprise.companies" in out["company_type_from"]

    set_config(ws, **{"salary.company_types.enterprise.companies": []})
    code, out = salary_json(job_id, capsys)
    assert code == 4 and "company type" in out["reason"]                          # not recorded: ask
    assert main(["salary", job_id, "--company-type", "startup"]) == 2            # evidence required
    assert main(["salary", job_id, "--company-type", "charity", "--why", "x"]) == 2   # undeclared
    code, out = salary_json(job_id, capsys, "--company-type", "startup", "--why", "Careers page: a team of 40")
    assert code == 0 and out["figure"] == 120000 and "a team of 40" in out["company_type_from"]
    meta, _ = folder.read_jd()
    assert meta["company_type"] == "startup" and meta["company_type_why"] == "Careers page: a team of 40"


def test_recorded_band_wins_over_the_sources_band(ready, capsys):
    ws, job_id, folder = ready
    meta, description = folder.read_jd()
    folder.write_jd(dict(meta, salary="CAD 100,000 - 110,000"), description)
    assert salary_json(job_id, capsys)[1]["figure"] == 110000                # tops out under the figure: its top
    code, out = salary_json(job_id, capsys, "--band", "CAD 120,000 - 140,000 per year")
    assert out["figure"] == 130000 and out["band_from"] == "jd.md salary_band"
    assert salary_json(job_id, capsys, "--band", "")[1]["band_from"] == "jd.md salary"


def test_gate_rejects_a_figure_the_rule_does_not_give(ready, capsys):
    ws, job_id, folder = ready
    meta, description = folder.read_jd()
    folder.write_jd(dict(meta, salary="CAD 110,000 - 140,000 per year"), description)   # rule: 125,000
    dump = good_dump(job_id)
    save_dump(ws, job_id, folder, dump)
    code, out = gate_json(job_id, capsys)
    assert code == 1 and any("salary rule gives 125,000 CAD" in b for b in out["blocks"]), out

    dump["fields"][9]["value"] = "125,000"
    save_dump(ws, job_id, folder, dump)
    assert gate_json(job_id, capsys)[0] == 0


@pytest.mark.parametrize("label,value,ok", [
    ("Expected annual salary (CAD)", "115,000", True),
    ("Expected monthly salary", "9,583", True),                   # converted, whole units
    ("Expected monthly salary", "9,000", False),
    ("Salary expectation", "$110,000 - $120,000", True),          # a dropdown range holding the figure
    ("Salary expectation", "$90,000 - $100,000", False),
    ("Minimum acceptable salary (CAD)", "100,000", True),         # the floor
    ("Minimum acceptable salary (CAD)", "115,000", False),
    ("Current salary (CAD)", "80,000", False),                    # current is not set: invented
])
def test_precheck_compares_each_kind_of_pay_field(ready, label, value, ok):
    ws, job_id, folder = ready
    dump = good_dump(job_id)
    kind = "select" if label == "Salary expectation" else "text"      # the range rows are dropdown options
    dump["fields"][9] = {"label": label, "type": kind, "required": False, "value": value}
    fails = precheck(JobContext(ws, job_id), dump).fails
    assert (not fails) == ok, fails


@pytest.mark.parametrize("value", ["60,000 - 115,000", "100,000-130,000", "115,000 to 120,000"])
def test_a_typed_range_is_never_the_figure(ready, value):
    """Only a dropdown option may be a range around the figure; typed text must be the figure itself."""
    ws, job_id, folder = ready
    dump = good_dump(job_id)
    dump["fields"][9] = {"label": "Expected annual salary (CAD)", "type": "text", "required": True, "value": value}
    assert any("salary rule gives 115,000" in f for f in precheck(JobContext(ws, job_id), dump).fails)


def test_a_band_only_in_the_ad_text_makes_the_gate_ask(ready, capsys):
    ws, job_id, folder = ready
    meta, description = folder.read_jd()
    set_config(ws, **{"salary.below_band": "skip"})
    folder.write_jd(meta, description + "\nSalary: CAD 60,000 - 70,000 per year.\n")       # under the floor
    code, out = gate_json(job_id, capsys)
    assert code == 4 and any("the ad states pay (CAD 60,000 - 70,000 per year)" in a for a in out["asks"]), out
    assert main(["salary", job_id, "--json"]) in (0, 1, 4)
    assert json.loads(capsys.readouterr().out)["band_in_ad"] == "CAD 60,000 - 70,000 per year"
    folder.write_jd(dict(meta, salary="CAD 60,000 - 70,000 per year"), description)   # recorded: the rule decides
    code, out = gate_json(job_id, capsys)
    assert not any("the ad states pay" in a for a in out["asks"])
    assert code == 1 and any("below_band is skip" in b for b in out["blocks"]), out


def test_minimum_field_without_a_floor_is_invented(ready):
    ws, job_id, folder = ready
    set_config(ws, **{"salary.markets.CA.floor": None})
    dump = good_dump(job_id)
    dump["fields"][9] = {"label": "Minimum acceptable salary (CAD)", "type": "text", "value": "100,000"}
    assert any("CA.floor is not set" in f for f in precheck(JobContext(ws, job_id), dump).fails)


def test_current_pay_is_checked_against_config(ready):
    ws, job_id, folder = ready
    set_config(ws, **{"salary.markets.CA.current": 82000})
    dump = good_dump(job_id)
    dump["fields"][9] = {"label": "Current salary (CAD)", "type": "text", "value": "82,000"}
    assert not precheck(JobContext(ws, job_id), dump).fails
    dump["fields"][9]["value"] = "90,000"
    assert precheck(JobContext(ws, job_id), dump).fails


def test_gate_asks_or_blocks_when_the_rule_says_so(ready):
    ws, job_id, folder = ready
    meta, description = folder.read_jd()
    folder.write_jd(dict(meta, salary="CAD 60,000 - 70,000"), description)        # under the floor
    set_config(ws, **{"salary.below_band": "skip"})
    findings = precheck(JobContext(ws, job_id), good_dump(job_id))
    assert any("below_band is skip" in f for f in findings.fails)
    set_config(ws, **{"salary.below_band": "ask"})
    findings = precheck(JobContext(ws, job_id), good_dump(job_id))
    assert any("salary rule needs the user" in a for a in findings.asks)
    assert not findings.fails


def test_track_on_the_job_picks_the_row(ready, capsys):
    ws, job_id, folder = ready
    set_config(ws, **{"salary.markets.CA.rows": [{"track": "platform", "expected": 125000}]})
    assert salary_json(job_id, capsys)[1]["figure"] == 115000
    spec = json.loads(folder.spec.read_text(encoding="utf-8"))
    folder.spec.write_text(json.dumps(dict(spec, track="platform")), encoding="utf-8")
    assert salary_json(job_id, capsys)[1]["figure"] == 125000


def test_perks_and_fees_are_not_read_as_pay():
    assert salary.band_in_text("We pay a $500 home office stipend") == ""
    assert salary.band_in_text("Phone allowance of $50 per month") == ""
    assert salary.band_in_text("Pay: $25 per hour") == "$25 per hour"
    assert salary.band_in_text("Base salary $90k-$110k plus $1,000 learning budget") == "$90k-$110k"
    assert salary.band_in_text("Compensation: SGD 6,000 a month") == "SGD 6,000 a month"
