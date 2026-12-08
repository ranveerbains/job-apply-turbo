"""Portal rules: how an application site behaves, from packs/portals.yaml and workspace/portals.yaml.

A rule matches when its `match` text is a substring of the apply URL. The
user's own workspace rules are checked first, then the pack's; inside each
file the longest match wins, so `jobs.example.com` beats `example.com`.
"""

from urllib.parse import urlsplit

from . import paths
from .config import load_yaml
from .text import company_key

STATUSES = ("ok", "try", "desk", "never")
LANES = ("parallel", "serial_by_host", "serial")
ACCOUNTS = ("none", "optional", "required")
DEFAULT = {"match": "", "status": "try", "lanes": "parallel", "account": "", "playbook": "", "note": "unknown portal",
           "session_minutes": None}
MAX_SESSION_MINUTES = 240
ACCOUNT_ORDER = {"none": 0, "optional": 1, "": 2, "required": 3}
STATUS_ORDER = {"ok": 0, "try": 1, "desk": 2, "never": 3}


def _rules_from(path, origin: str) -> list:
    data = load_yaml(path, default={}) or {}
    out = []
    for raw in data.get("portals") or []:
        if not isinstance(raw, dict) or not raw.get("match"):
            continue
        rule = dict(DEFAULT)
        rule.update({k: v for k, v in raw.items() if v is not None})
        rule["match"] = str(rule["match"]).lower()
        if rule["status"] not in STATUSES:
            rule["status"] = "try"
        if rule["lanes"] not in LANES:
            rule["lanes"] = "parallel"
        rule["session_minutes"] = session_minutes(rule.get("session_minutes"))
        rule["origin"] = origin
        out.append(rule)
    return sorted(out, key=lambda r: -len(r["match"]))


def session_minutes(value):
    """Minutes a signed-in form stays alive on this portal, or None when unknown or not a sensible number."""
    if isinstance(value, bool):
        return None
    try:
        minutes = int(value)
    except (TypeError, ValueError):
        return None
    return minutes if 1 <= minutes <= MAX_SESSION_MINUTES else None


def short_session(rule: dict) -> bool:
    """True when the form must be filled in one pass: every answer is gathered before the tab opens."""
    return session_minutes(rule.get("session_minutes")) is not None


def needs_account(rule: dict) -> bool:
    """True when this portal holds a job for the desk because applying needs a sign-in or an account."""
    return rule.get("account") == "required" or rule.get("status") == "desk"


def sign_in_free(rule: dict) -> bool:
    """True for a portal known to take applications without an account and without the user present."""
    return rule.get("account") == "none" and rule.get("status") in ("ok", "try")


LINKEDIN = "linkedin.com"
LINKEDIN_CONSENT_NOTE = ("LinkedIn applications are yours to submit: Claude applies on LinkedIn (Easy Apply) only "
                         "when sources.linkedin.mode is browser, which you chose after the account-risk warning")


def linkedin_mode(ws) -> str:
    """sources.linkedin.mode from the workspace config; anything unreadable counts as not browser."""
    try:
        data = load_yaml(ws.config, default={}) or {}
    except Exception:
        return "links"
    mode = ((data.get("sources") or {}).get("linkedin") or {}).get("mode", "links")
    return "off" if mode is False else str(mode)


def load_rules(ws=None) -> list:
    """Workspace rules first (they win), then the pack's.

    The LinkedIn consent rule comes before both: unless the user chose
    `sources.linkedin.mode: browser`, no LinkedIn application is automated,
    whatever a portals.yaml says."""
    rules = []
    if ws is None or linkedin_mode(ws) != "browser":
        rules.append(dict(DEFAULT, match=LINKEDIN, status="never", lanes="serial", account="required",
                          playbook="linkedin-easy-apply", note=LINKEDIN_CONSENT_NOTE, origin="consent"))
    if ws is not None:
        rules += _rules_from(ws.portals, "workspace")
    rules += _rules_from(paths.PACKS / "portals.yaml", "pack")
    return rules


def host(url: str) -> str:
    url = (url or "").strip()
    if not url:
        return ""
    netloc = urlsplit(url if "://" in url else "https://" + url).netloc.lower()
    return netloc[4:] if netloc.startswith("www.") else netloc


def lookup(url: str, rules) -> dict:
    """The rule for this URL, or the default 'try' rule for an unknown site."""
    low = (url or "").lower()
    if low:
        for rule in rules:
            if rule["match"] in low:
                return rule
    return dict(DEFAULT)


def lane_keys(url: str, company: str, rule: dict) -> list:
    """Keys two concurrent claims must not share: always the company, and the
    portal itself when it only takes one application at a time."""
    keys = [f"company:{company_key(company)}"]
    if rule.get("lanes") == "serial_by_host":
        # One system on several hosts (boards.greenhouse.io, job-boards.greenhouse.io) is one lane:
        # when the rule matches a domain, the lane is that domain.
        site, match = host(url), str(rule.get("match") or "")
        if match and "/" not in match and (site == match or site.endswith("." + match)):
            site = match
        keys.append(f"host:{site}")
    elif rule.get("lanes") == "serial":
        keys.append(f"portal:{rule.get('match') or host(url)}")
    return keys


def allowed(rule: dict, desk: str) -> bool:
    """`never` portals are never queued; `desk` portals only when the user is at the desk."""
    if rule.get("status") == "never":
        return False
    if rule.get("status") == "desk" and desk == "away":
        return False
    return True


def preference(rule: dict) -> tuple:
    """Sort key: lower is a better copy of the same posting (no account, automatable)."""
    return (ACCOUNT_ORDER.get(rule.get("account", ""), 2), STATUS_ORDER.get(rule.get("status"), 1))
