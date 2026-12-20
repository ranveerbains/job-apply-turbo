"""The pay figure for one job, worked out the same way by `./jk salary` and by the gate.

config.yaml `salary` holds one market per country (currency, period, expected,
floor, current) and, optionally, rows under a market that change expected and
floor for a resume track, a company type, or both. A job's inputs are all
recorded in files: its country (tracker or jd.md), its track (spec.json, else
score.json), its company type (config.yaml company lists, else jd.md) and the
posted band (jd.md). `decide` turns those into one action: enter a figure, ask
the user, or skip the job. Nothing here reads a web page or guesses.
"""

import math
import re

from . import text

PER_YEAR = {"year": 1, "month": 12, "week": 52, "day": 260, "hour": 2080}
PERIODS = [("hour", r"hour|/\s*hr\b|\bp/?h\b|stunde"), ("day", r"\bday\b|daily|per diem|/\s*d\b"),
           ("week", r"week|/\s*wk\b"), ("month", r"month|/\s*mo\b|\bpcm\b|\bp/?m\b|monat|mensual|\bmois\b"),
           ("year", r"annual|year|/\s*yr\b|per annum|\bp\.?a\.?(?![a-z])|\bjahr|\banual")]
CURRENCIES = {"USD": r"\busd\b|(?<![a-z])us\$", "EUR": r"\beur\b|€", "GBP": r"\bgbp\b|£",
              "SGD": r"\bsgd\b|(?<![a-z])s\$", "HKD": r"\bhkd\b|(?<![a-z])hk\$", "AUD": r"\baud\b|(?<![a-z])a\$",
              "CAD": r"\bcad\b|(?<![a-z])c\$", "NZD": r"\bnzd\b|(?<![a-z])nz\$",
              "INR": r"\binr\b|₹|\brs\.?\s?\d", "AED": r"\baed\b", "CHF": r"\bchf\b", "JPY": r"\bjpy\b|¥",
              "CNY": r"\bcny\b|\brmb\b", "MYR": r"\bmyr\b|\brm\s?\d", "IDR": r"\bidr\b"}
BAND_RULES = ("midpoint", "figure", "top")
NO_ROW = ("use_expected", "ask")
ROW_KEYS = ("track", "company_type", "expected", "floor", "note")
MARKET_KEYS = ("currency", "period", "expected", "floor", "current", "round_to", "rows")
# A form field asking for one of these, not for the figure you want.
CURRENT_FIELD = re.compile(r"current|present|existing|\blast\b|previous|prior|most recent|now earn|drawn", re.I)
MINIMUM_FIELD = re.compile(r"minimum|lowest|\bleast\b|\bfloor\b|walk[- ]away", re.I)


# ---------------------------------------------------------------- amounts and periods

def parse_amounts(value) -> list:
    out = []
    for match in re.finditer(r"(\d[\d,. ]*\d|\d)\s*([kKmM])?(?![A-Za-z])", str(value or "")):
        digits = match.group(1).replace(",", "").replace(" ", "")
        if digits.count(".") > 1:
            digits = digits.replace(".", "")
        try:
            number = float(digits)
        except ValueError:
            continue
        unit = (match.group(2) or "").lower()
        number *= 1000 if unit == "k" else 1_000_000 if unit == "m" else 1
        out.append(number)
    return out


_MARK = (r"(?:[£€¥₹]|(?:\b(?:us|s|hk|a|c|nz))?\$|"
         r"\b(?:usd|eur|gbp|sgd|hkd|aud|cad|nzd|inr|aed|chf|jpy|cny|rmb|myr|idr)\b)")
_NUMBER = r"\d[\d,.]*\s?[kKmM]?\b"
_PER = r"(?:\s*(?:per|a|an|/)\s*(?:annum|year|month|week|day|hour|yr|mo|hr)\b)?"
AD_BAND = re.compile(rf"{_MARK}\s?{_NUMBER}(?:\s*(?:-|–|—|to)\s*(?:{_MARK}\s?)?{_NUMBER})?{_PER}", re.I)
PAY_WORDS = re.compile(r"\b(?:salary|salaries|pay|compensation|remuneration|wages?|base|ote|package|"
                       r"per (?:annum|year|month|week|day|hour)|an? (?:year|month|hour)|p\.?a\.?)(?![a-z])", re.I)


def band_in_text(description) -> str:
    """The first pay figure or band an ad states on a line about pay, or ''. Used to catch a band the
    ad gives that jd.md does not record, so the salary rule never runs without it."""
    for line in str(description or "").splitlines():
        if not PAY_WORDS.search(line):
            continue
        perk_line = PERK_WORDS.search(line) and not SALARY_WORDS.search(line)
        for match in AD_BAND.finditer(line):
            figure = " ".join(match.group(0).split())
            if perk_line or not _plausible_pay(figure):
                continue          # a stipend, allowance or fee ("$500 stipend", "$50 per month"), not pay
            return figure
    return ""


PERK_WORDS = re.compile(r"\b(?:stipend|allowance|reimburse\w*|credits?|budget|vouchers?|wellness|gym|"
                        r"internet|phone|mobile|lunch|meals?|referral|fee|fees|subscription|equipment)\b", re.I)
SALARY_WORDS = re.compile(r"\b(?:salary|salaries|compensation|remuneration|base pay|pay range|pay band|ote)\b",
                          re.I)
MIN_PAY_PER_YEAR = 3000       # below this in a year, a figure is a perk or a fee, not a salary


def _plausible_pay(figure: str) -> bool:
    amounts = parse_amounts(figure)
    if not amounts:
        return False
    return convert(max(amounts), period_named(figure) or "year", "year") >= MIN_PAY_PER_YEAR


def period_named(*texts) -> str | None:
    """The pay period a value or label names; the first text that names one wins."""
    for value in texts:
        low = str(value or "").lower()
        for period, pattern in PERIODS:
            if re.search(pattern, low):
                return period
    return None


def currencies_named(*texts) -> set:
    joined = " ".join(str(t or "") for t in texts)
    return {code for code, pattern in CURRENCIES.items() if re.search(pattern, joined, re.I)}


def convert(amount: float, from_period: str, to_period: str) -> float:
    """Plain arithmetic between pay periods (52 weeks, 260 working days, 2080 hours a year)."""
    return amount * PER_YEAR.get(from_period or "year", 1) / PER_YEAR.get(to_period or "year", 1)


def round_up(amount: float, step) -> float:
    return math.ceil(amount / step - 1e-9) * step if step else amount


def show(amount) -> str:
    if amount is None:
        return "-"
    return f"{amount:,.0f}" if abs(amount - round(amount)) < 0.005 else f"{amount:,.2f}"


def field_kind(label: str) -> str:
    """expected | minimum | current: which configured figure a salary field asks for."""
    if CURRENT_FIELD.search(label or ""):
        return "current"
    if MINIMUM_FIELD.search(label or ""):
        return "minimum"
    return "expected"


# ---------------------------------------------------------------- validation

def _as_list(value) -> list:
    if value is None:
        return []
    return [str(v) for v in value] if isinstance(value, (list, tuple)) else [str(value)]


def _number(value) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def config_errors(data: dict) -> list:
    """Problems in config.yaml `salary`, for config.validate."""
    salary = data.get("salary") or {}
    errors = []
    types = salary.get("company_types") or {}
    if not isinstance(types, dict):
        return ["salary.company_types must be a mapping of id to {means, companies}"]
    owner = {}
    for type_id, spec in types.items():
        if not isinstance(spec, dict) or not str(spec.get("means") or "").strip():
            errors.append(f"salary.company_types.{type_id} needs 'means': one plain sentence saying which "
                          f"employers it covers")
            continue
        for name in _as_list(spec.get("companies")):
            key = text.company_key(name)
            if key in owner and owner[key] != type_id:
                errors.append(f"salary.company_types: '{name}' is listed under both {owner[key]} and {type_id}")
            owner[key] = type_id
    track_ids = {str(t.get("id")) for t in data.get("tracks") or [] if isinstance(t, dict)}
    for code, market in (salary.get("markets") or {}).items():
        where = f"salary.markets.{code}"
        if not isinstance(market, dict):
            errors.append(f"{where} must be a mapping")
            continue
        unknown = set(market) - set(MARKET_KEYS)
        if unknown:
            errors.append(f"{where}: unknown keys {sorted(unknown)}")
        if market.get("period") and market["period"] not in PER_YEAR:
            errors.append(f"{where}.period must be one of {', '.join(PER_YEAR)}")
        for key in ("expected", "floor", "round_to"):
            if market.get(key) is not None and (not _number(market[key]) or market[key] < 0):
                errors.append(f"{where}.{key} must be a number, 0 or more")
        rows = market.get("rows") or []
        if not isinstance(rows, list):
            errors.append(f"{where}.rows must be a list")
            continue
        seen = {}
        for i, row in enumerate(rows, 1):
            at = f"{where}.rows[{i}]"
            if not isinstance(row, dict):
                errors.append(f"{at} must be a mapping")
                continue
            unknown = set(row) - set(ROW_KEYS)
            if unknown:
                errors.append(f"{at}: unknown keys {sorted(unknown)} (a row has {', '.join(ROW_KEYS)})")
            if not row.get("track") and not row.get("company_type"):
                errors.append(f"{at} needs a track, a company_type or both (the market's own figure is the default)")
            if not _number(row.get("expected")) or row["expected"] <= 0:
                errors.append(f"{at}.expected must be a number above 0")
            if row.get("floor") is not None and (not _number(row["floor"]) or row["floor"] < 0):
                errors.append(f"{at}.floor must be a number, 0 or more")
            for track in _as_list(row.get("track")):
                if track not in track_ids:
                    errors.append(f"{at}: unknown track '{track}' (tracks: {', '.join(sorted(track_ids)) or 'none'})")
            for kind in _as_list(row.get("company_type")):
                if kind not in types:
                    errors.append(f"{at}: company_type '{kind}' is not in salary.company_types")
            for track in _as_list(row.get("track")) or [None]:
                for kind in _as_list(row.get("company_type")) or [None]:
                    if (track, kind) in seen:
                        errors.append(f"{at} repeats rows[{seen[(track, kind)]}] for "
                                      f"track {track or 'any'}, company type {kind or 'any'}")
                    seen.setdefault((track, kind), i)
    return errors


# ---------------------------------------------------------------- a job's inputs

def job_track(config, folder) -> tuple:
    """(track id or None, where it came from)."""
    ids = [t.get("id") for t in config.get("tracks") or []]
    for path in (folder.spec, folder.score):
        data = folder.read_json(path, default=None)
        if isinstance(data, dict) and data.get("track") in ids:
            return data["track"], path.name
    if len(ids) == 1:
        return ids[0], "the only track"
    return None, ""


def job_company_type(config, company: str, meta: dict) -> tuple:
    """(type id or None, where it came from, problem or ''). A company listed in config.yaml beats jd.md."""
    types = config.get("salary.company_types") or {}
    listed = [t for t, spec in types.items() if isinstance(spec, dict)
              and any(text.same_company(name, company) for name in _as_list(spec.get("companies")))]
    if len(listed) > 1:
        return None, "", f"'{company}' matches companies listed under {', '.join(listed)} in salary.company_types"
    if listed:
        return listed[0], f"config.yaml salary.company_types.{listed[0]}.companies", ""
    recorded = meta.get("company_type")
    if recorded:
        if str(recorded) not in types:
            return None, "", f"jd.md company_type '{recorded}' is not in salary.company_types"
        why = str(meta.get("company_type_why") or "").strip()
        return str(recorded), f"jd.md ({why})" if why else "jd.md", "" if why else \
            "jd.md company_type has no company_type_why: record it with ./jk salary ID --company-type T --why TEXT"
    return None, "", ""


def job_inputs(config, folder, meta: dict, company: str, country: str) -> dict:
    track, track_from = job_track(config, folder)
    kind, kind_from, kind_problem = job_company_type(config, company, meta)
    band_text, band_from = "", ""
    for key in ("salary_band", "salary"):
        if str(meta.get(key) or "").strip():
            band_text, band_from = str(meta[key]).strip(), f"jd.md {key}"
            break
    return {"country": country, "company": company, "track": track, "track_from": track_from,
            "company_type": kind, "company_type_from": kind_from, "company_type_problem": kind_problem,
            "band_text": band_text, "band_from": band_from}


# ---------------------------------------------------------------- the lookup

def _matches(row: dict, track, kind) -> bool:
    tracks, kinds = _as_list(row.get("track")), _as_list(row.get("company_type"))
    return (not tracks or track in tracks) and (not kinds or kind in kinds)


def lookup(market: dict, track, kind) -> dict:
    """The figures for one market and job: the most specific matching row, the first listed on a tie,
    else the market's own figure. `needs` names inputs that could change the answer but are unknown."""
    rows = [r for r in market.get("rows") or [] if isinstance(r, dict)]
    needs = []
    if track is None and any(r.get("track") for r in rows):
        needs.append("track")
    if kind is None and any(r.get("company_type") and (track is None or not r.get("track")
                                                       or track in _as_list(r.get("track"))) for r in rows):
        needs.append("company_type")
    best, best_score = None, -1
    for index, row in enumerate(rows, 1):
        if _matches(row, track, kind):
            score = bool(row.get("track")) + bool(row.get("company_type"))
            if score > best_score:
                best, best_score = (index, row), score
    floor = market.get("floor") or 0
    if best:
        index, row = best
        parts = [f"track {'/'.join(_as_list(row['track']))}" if row.get("track") else "",
                 f"company type {'/'.join(_as_list(row['company_type']))}" if row.get("company_type") else ""]
        return {"expected": row["expected"], "floor": row["floor"] if row.get("floor") is not None else floor,
                "row": index, "source": f"rows[{index}] ({', '.join(p for p in parts if p)})", "needs": needs}
    return {"expected": market.get("expected") or None, "floor": floor, "row": None,
            "source": "the market's own figure", "needs": needs, "rows": bool(rows)}


def parse_band(band_text: str, market: dict) -> dict | None:
    """{'low', 'high', 'period', 'currency'} in the market's period, or None when no figure is posted.
    Numbers under a fifth of the largest (a bonus %, a year) are not part of the band."""
    amounts = parse_amounts(band_text)
    if not amounts:
        return None
    top = max(amounts)
    amounts = [a for a in amounts if a >= top / 5]
    period = period_named(band_text) or market.get("period") or "year"
    named = currencies_named(band_text)
    currency = str(market.get("currency") or "").upper()
    other = sorted(named - {currency}) if currency and named and currency not in named else []
    return {"low": convert(min(amounts), period, market.get("period") or "year"),
            "high": convert(max(amounts), period, market.get("period") or "year"),
            "posted_period": period, "currency_problem": "/".join(other)}


def decide(config, inputs: dict) -> dict:
    """{'action': enter|ask|skip, 'figure', 'floor', 'current', 'currency', 'period', 'reason', ...}."""
    country = inputs.get("country") or ""
    out = {"action": "ask", "figure": None, "floor": None, "current": None, "currency": "", "period": "",
           "source": "", "band": None, "reason": "", **inputs}
    market = (config.get("salary.markets") or {}).get(country) if country else None
    if not isinstance(market, dict):
        out["reason"] = (f"salary.markets has no entry for {country or 'this job (no country)'}: research the "
                         f"figure with the user (salary-research.md) and save it first")
        return out
    period = market.get("period") or "year"
    out.update(currency=str(market.get("currency") or "").upper(), period=period, current=market.get("current"))
    if inputs.get("company_type_problem"):
        out["reason"] = inputs["company_type_problem"]
        return out
    picked = lookup(market, inputs.get("track"), inputs.get("company_type"))
    out.update(source=picked["source"], row=picked["row"])
    if picked["needs"]:
        missing = " and ".join("the job's track (spec.json)" if n == "track" else
                               "the company type (./jk salary ID --company-type T --why TEXT)"
                               for n in picked["needs"])
        out["reason"] = f"salary.markets.{country} has rows that depend on {missing}, which is not recorded"
        return out
    figure = picked["expected"]
    out["floor"] = picked["floor"] or None
    if picked["row"] is None and picked.get("rows") and config.get("salary.no_row") == "ask":
        out["reason"] = (f"no row in salary.markets.{country} fits this job and salary.no_row is ask: research a "
                         f"figure, show the table and save what the user approves")
        return out
    if not figure:
        out["reason"] = f"salary.markets.{country} has no expected figure for this job"
        return out
    floor = picked["floor"] or 0
    band = parse_band(inputs.get("band_text") or "", market) if inputs.get("band_text") else None
    out["band"] = band
    if band and band["currency_problem"]:
        out["reason"] = (f"the posted band is in {band['currency_problem']}, the market in {out['currency']}: "
                         f"confirm a figure with the user")
        return out
    if not band:
        out.update(action="enter", figure=figure, reason=f"no posted band: {picked['source']}")
        return out
    low, high = band["low"], band["high"]
    rule = config.get("salary.band_rule") or "midpoint"
    if floor and high < floor:
        choice = config.get("salary.below_band") or "ask"
        if choice == "apply_at_top":
            out.update(action="enter", figure=high, reason="the whole band is under your floor; "
                                                            "salary.below_band is apply_at_top: the band's top")
        elif choice == "skip":
            out.update(action="skip", reason="the whole band is under your floor and salary.below_band is skip")
        else:
            out["reason"] = "the whole band is under your floor and salary.below_band is ask"
        return out
    if high < figure:
        out.update(action="enter", figure=high, reason=f"the band tops out under your {show(figure)}: its top")
    elif rule == "top":
        out.update(action="enter", figure=high, reason="salary.band_rule is top: the band's top")
    elif rule == "figure":
        out.update(action="enter", figure=figure, reason=f"salary.band_rule is figure: {picked['source']}")
    else:
        middle = min(round_up((low + high) / 2, market.get("round_to")), high)
        if middle > figure:
            out.update(action="enter", figure=middle, reason="salary.band_rule is midpoint: the band's middle"
                       + (f", rounded up to {show(market['round_to'])}" if market.get("round_to") else ""))
        else:
            out.update(action="enter", figure=figure, reason=f"your figure is above the band's middle: "
                                                             f"{picked['source']}")
    return out


def target_for(decision: dict, kind: str):
    """The configured number a field of this kind should hold, in the market's period, or None."""
    return {"expected": decision.get("figure"), "minimum": decision.get("floor"),
            "current": decision.get("current")}[kind]
