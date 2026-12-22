"""Load and validate workspace/config.yaml. No personal value or filter lives in code."""

import copy
from pathlib import Path

from .errors import ConfigError, EnvError

DEFAULTS = {
    "version": 1,
    "person": {"first_name": "", "last_name": "", "preferred_name": "", "pronouns": "",
               "email": "", "phone": "",
               "address": {"line1": "", "city": "", "region": "", "postcode": "", "country": ""},
               "links": {"linkedin": "", "github": "", "portfolio": "", "website": ""}},
    "tracks": [],
    "targets": {"fields": [], "exclude_titles": [], "seniority_exclude": [], "max_years_required": None,
                "unstated_years": "apply", "employment_types": ["full_time"], "locations": [],
                "remote": {"accept": False, "countries": []}, "relocate": False,
                "exclude_companies": [], "dealbreakers": [],
                "company_cap": {"roles": 2, "days": 180, "overrides": {}}, "employer_groups": [],
                "min_score": 60},
    "work_rights": {},
    "availability": {"notice_weeks": None, "earliest_start": None, "office_days_ok": 5,
                     "travel_ok": True, "shifts_ok": True},
    "sources": {"industries": [], "boards": [], "workday": [],
                "apis": {"mycareersfuture": False, "adzuna": False, "reed": False, "nhsjobs": False}, "rss": [],
                "linkedin": {"mode": "links", "keywords": [], "geo_ids": {}},
                "discovery": True, "alert_emails": False, "agent_boards": [], "manual": [],
                "portfolio_pages": []},
    "documents": {"resume": "tailored", "fixed_resume": None, "own_docx": None, "paper": "A4", "spelling": "en-GB",
                  "max_pages": {"resume": 2, "letter": 1, "statement": 3},
                  "cover_letter": "when_accepted", "file_prefix": "", "font_path": None,
                  "folder_layout": "by_status_country"},
    "forms": {"demographics": "decline", "demographic_answers": {}, "marketing_consent": False,
              "legal_boxes": "ask", "nda_boxes": "ask", "source_answer": "Company website", "optional_sections": "fill",
              "no_ai_requests": "continue"},
    "salary": {"below_band": "ask", "band_rule": "midpoint", "no_row": "use_expected", "company_types": {},
               "markets": {}},
    "run": {"submit": "auto", "default_count": 5, "parallel": 3, "browser": "chrome"},
    "inbox": {"enabled": False, "silent_days": 3, "follow_up_days": 14},
    "guard": {"never_claim": [], "confidential": []},
}

CHOICES = {
    "targets.unstated_years": ("apply", "review", "skip"),
    "documents.resume": ("tailored", "own_docx", "fixed"),
    "documents.paper": ("A4", "Letter"),
    "documents.cover_letter": ("always", "when_accepted", "when_required"),
    "documents.folder_layout": ("by_status_country", "flat"),
    "forms.demographics": ("decline", "provide"),
    "forms.legal_boxes": ("ask", "tick_required_standard"),
    "forms.nda_boxes": ("ask", "agree"),
    "forms.optional_sections": ("fill", "skip"),
    "forms.no_ai_requests": ("continue", "ask", "skip"),
    "salary.below_band": ("apply_at_top", "ask", "skip"),
    "salary.band_rule": ("midpoint", "figure", "top"),
    "salary.no_row": ("use_expected", "ask"),
    "run.submit": ("auto", "ask", "never"),
    "run.browser": ("chrome", "none"),
    "sources.linkedin.mode": ("off", "links", "browser"),
}
MAX_PARALLEL = 10


def _yaml():
    try:
        import yaml
    except ImportError:
        raise EnvError("PyYAML is not installed. Run ./jk install")
    return yaml


def load_yaml(path, default=None):
    path = Path(path)
    if not path.exists():
        return default
    try:
        data = _yaml().safe_load(path.read_text(encoding="utf-8"))
    except Exception as exc:  # yaml errors carry the line number in their message
        raise ConfigError(f"{path.name}: {exc}")
    return default if data is None else data


def dump_yaml(path, data) -> None:
    Path(path).write_text(_yaml().safe_dump(data, sort_keys=False, allow_unicode=True, width=100), encoding="utf-8")


def _merge(base, extra):
    if not isinstance(base, dict) or not isinstance(extra, dict):
        return copy.deepcopy(base if extra is None else extra)
    out = copy.deepcopy(base)
    for key, value in extra.items():
        out[key] = _merge(out[key], value) if key in out else copy.deepcopy(value)
    return out


def _country(code):
    # YAML 1.1 reads a bare NO (Norway) as false.
    return "NO" if code is False else str(code or "").upper()


class Config:
    def __init__(self, data: dict):
        self.data = data

    def get(self, dotted: str, default=None):
        node = self.data
        for part in dotted.split("."):
            if not isinstance(node, dict) or part not in node:
                return default
            node = node[part]
        return node

    def __getitem__(self, key):
        return self.data[key]

    @property
    def full_name(self) -> str:
        return f"{self.get('person.first_name', '')} {self.get('person.last_name', '')}".strip()

    @property
    def file_prefix(self) -> str:
        prefix = self.get("documents.file_prefix") or self.full_name
        return "".join(c for c in prefix if c.isalnum() or c in "-_") or "Candidate"

    def track(self, track_id: str | None = None) -> dict:
        tracks = self.data.get("tracks") or []
        if not tracks:
            raise ConfigError("no resume tracks defined in config.yaml (run /setup)")
        if track_id is None:
            return tracks[0]
        for item in tracks:
            if item.get("id") == track_id:
                return item
        raise ConfigError(f"unknown track '{track_id}'")

    def all_titles(self) -> list:
        return [t for track in self.data.get("tracks") or [] for t in track.get("titles", [])]


def validate(data: dict) -> list:
    errors = []
    cfg = Config(data)
    for dotted, allowed in CHOICES.items():
        value = cfg.get(dotted)
        if value not in allowed:
            errors.append(f"{dotted} must be one of {', '.join(allowed)} (got {value!r})")
    parallel = cfg.get("run.parallel")
    if not isinstance(parallel, int) or not 1 <= parallel <= MAX_PARALLEL:
        errors.append(f"run.parallel must be a whole number from 1 to {MAX_PARALLEL}")
    ids = [t.get("id") for t in data.get("tracks") or []]
    if len(ids) != len(set(ids)) or any(not i for i in ids):
        errors.append("every track needs a unique id")
    for track in data.get("tracks") or []:
        look = track.get("lookback_days")
        if look is not None and (isinstance(look, bool) or not isinstance(look, int) or not 1 <= look <= 365):
            errors.append(f"tracks {track.get('id')}: lookback_days must be a whole number of days from 1 to 365")
    for loc in cfg.get("targets.locations") or []:
        if not loc.get("country"):
            errors.append("every entry in targets.locations needs a country code")
    for key in ("inbox.silent_days", "inbox.follow_up_days"):
        value = cfg.get(key)
        if isinstance(value, bool) or not isinstance(value, int) or not 1 <= value <= 365:
            errors.append(f"{key} must be a whole number of days from 1 to 365")
    answers = cfg.get("forms.demographic_answers")
    if not isinstance(answers, dict):
        errors.append("forms.demographic_answers must map a category to a wording or a list of wordings")
    else:
        for key, value in answers.items():
            values = value if isinstance(value, list) else [value]
            if not values or any(not isinstance(v, str) or not v.strip() for v in values):
                errors.append(f"forms.demographic_answers.{key} must be a wording or a list of wordings")
    boards = cfg.get("sources.agent_boards")
    if not isinstance(boards, list) or any(
            not isinstance(b, dict) or not str(b.get("name") or "").strip()
            or not str(b.get("url") or "").startswith("https://")
            or not isinstance(b.get("browser", False), bool) for b in boards):
        errors.append("every entry in sources.agent_boards needs a name, a url starting https:// "
                      "and, if given, browser: true or false")
    pages = cfg.get("sources.portfolio_pages")
    if not isinstance(pages, list) or any(not isinstance(p, dict) or not str(p.get("url") or "").startswith("https://")
                                          for p in pages):
        errors.append("every entry in sources.portfolio_pages needs a url starting https://")
    from .caps import validate as validate_caps
    errors += validate_caps(cfg)
    from .salary import config_errors
    return errors + config_errors(data)


def prepare(raw: dict) -> dict:
    data = _merge(DEFAULTS, raw or {})
    linkedin = data["sources"]["linkedin"]
    if linkedin.get("mode") is False:  # bare `off` in YAML
        linkedin["mode"] = "off"
    address = data["person"].get("address") or {}
    if isinstance(address.get("region"), bool):  # bare ON (Ontario) or NO read as a boolean
        address["region"] = "ON" if address["region"] else "NO"
    for loc in data["targets"]["locations"] or []:
        if "country" in loc:
            loc["country"] = _country(loc["country"])
    data["targets"]["remote"]["countries"] = [_country(c) for c in data["targets"]["remote"].get("countries") or []]
    data["work_rights"] = {_country(k): v for k, v in (data.get("work_rights") or {}).items()}
    data["salary"]["markets"] = {_country(k): v for k, v in (data["salary"].get("markets") or {}).items()}
    return data


def load_config(ws, *, strict: bool = True) -> Config:
    if not ws.config.exists():
        raise ConfigError(f"{ws.config} not found. Run /setup (or ./jk init)")
    data = prepare(load_yaml(ws.config, default={}))
    if strict:
        errors = validate(data)
        if errors:
            raise ConfigError("; ".join(errors))
    return Config(data)


def load_secrets(ws) -> dict:
    secrets = {}
    if ws.secrets.exists():
        for line in ws.secrets.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                key, value = line.split("=", 1)
                secrets[key.strip()] = value.strip().strip("\"'")
    return secrets
