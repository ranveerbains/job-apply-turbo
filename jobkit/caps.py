"""Application caps, shared by `screen` and the gate.

Three kinds, all from config.yaml:

- `targets.company_cap`: at most `roles` applications to one employer in `days`.
  `overrides` changes that for one employer, as a number (`{"Example Co": 1}`)
  or with its own window (`{"Example Co": {roles: 1, days: 365}}`).
- `targets.employer_groups`: brands that share one quota (`roles` in `days`
  across every brand), and/or `one_active: true` for employers that take one
  application at a time: blocked while any brand has one in process.

A job must pass every cap that covers it.
"""

import datetime as dt
from dataclasses import dataclass, field

from .text import same_company
from .tracker import APPLIED_STATUSES

# Applications still in process: what `one_active` waits on. Rejected and withdrawn ones are over.
ACTIVE_STATUSES = ("submitting", "applied", "interviewing", "offer")


@dataclass
class Cap:
    kind: str                    # "company" or "group"
    name: str
    roles: int | None            # None: no count limit
    days: int
    one_active: bool = False
    brands: list = field(default_factory=list)

    def covers(self, company: str) -> bool:
        return any(same_company(company, b) for b in self.brands)


def _int(value, default=None):
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def caps_for(cfg, company: str) -> list:
    """Every cap that applies to this employer: its own first, then its groups."""
    base = cfg.get("targets.company_cap") or {}
    roles, days = _int(base.get("roles")), _int(base.get("days"), 180) or 180
    for name, value in (base.get("overrides") or {}).items():
        if same_company(company, name):
            if isinstance(value, dict):
                roles = _int(value.get("roles")) if "roles" in value else roles
                days = _int(value.get("days"), days) or days
            else:
                roles = _int(value)
    caps = [Cap("company", company, roles, days, brands=[company])]
    for index, group in enumerate(cfg.get("targets.employer_groups") or []):
        brands = [str(b) for b in group.get("brands") or [] if str(b or "").strip()]
        if not any(same_company(company, b) for b in brands):
            continue
        caps.append(Cap("group", str(group.get("name") or brands[0] or f"group {index + 1}"),
                        _int(group.get("roles")), _int(group.get("days"), days) or days,
                        bool(group.get("one_active")), brands))
    return caps


def _applied_on(row) -> dt.date | None:
    try:
        return dt.date.fromisoformat(str(row.get("applied") or "")[:10])
    except ValueError:
        return None


def usage(cap: Cap, rows, *, claims=None, exclude_id: str = "", today=None) -> dict:
    """{"used": applications in the window plus live claims, "active": ids still in process or claimed}."""
    today = today or dt.date.today()
    used, active = [], []
    claims = claims or {}
    for row in rows:
        if row.get("id") == exclude_id or not cap.covers(str(row.get("company") or "")):
            continue
        status = row.get("status")
        if status in APPLIED_STATUSES:
            when = _applied_on(row)
            if when is None or (today - when).days <= cap.days:   # an unknown date counts: safer
                used.append(row["id"])
            if status in ACTIVE_STATUSES:
                active.append(row["id"])
        elif row.get("id") in claims:
            used.append(row["id"])
            active.append(row["id"])
    return {"used": used, "active": active}


def check(cfg, company: str, rows, *, claims=None, exclude_id: str = "", today=None) -> list:
    """One result per cap: {"cap", "used", "limit", "blocked", "message"}.

    Messages for a company cap start "company cap", for a group "group cap" or
    "one at a time", so the gate and screen can be read at a glance."""
    out = []
    for cap in caps_for(cfg, company):
        use = usage(cap, rows, claims=claims, exclude_id=exclude_id, today=today)
        used = len(use["used"])
        label = company if cap.kind == "company" else f"{cap.name} ({', '.join(cap.brands)})"
        prefix = "company cap" if cap.kind == "company" else "group cap"
        result = {"cap": cap, "used": used, "limit": cap.roles, "blocked": False,
                  "message": f"{prefix}: {used} of {cap.roles if cap.roles is not None else 'no limit'}"
                             + (f" at {label}" if cap.kind == "group" else "") + f" in {cap.days} days"}
        if cap.roles is not None and used >= cap.roles:
            result["blocked"] = True
            result["message"] = (f"{prefix}: {used} application(s) to {label} in {cap.days} days (cap {cap.roles}): "
                                 + ", ".join(use["used"]))
        elif cap.one_active and use["active"]:
            result["blocked"] = True
            result["message"] = (f"one at a time ({cap.name}): {', '.join(use['active'])} still in process at "
                                 f"{', '.join(cap.brands)}. Record its outcome (rejected, withdrawn or closed) "
                                 "when it ends")
        out.append(result)
    return out


def validate(cfg) -> list:
    """Config errors for company_cap overrides and employer_groups."""
    errors = []
    base = cfg.get("targets.company_cap") or {}
    if not isinstance(base, dict):
        return ["targets.company_cap must be a mapping: {roles, days, overrides}"]
    overrides = base.get("overrides") or {}
    if not isinstance(overrides, dict):
        errors.append("targets.company_cap.overrides must map an employer to a number or {roles, days}")
        overrides = {}
    for name, value in overrides.items():
        roles = value.get("roles") if isinstance(value, dict) else value
        days = value.get("days") if isinstance(value, dict) else None
        if roles is not None and (_int(roles) is None or _int(roles) < 0 or isinstance(roles, bool)):
            errors.append(f"targets.company_cap.overrides.{name}: roles must be a whole number, 0 or more")
        if days is not None and (_int(days) is None or _int(days) < 1 or isinstance(days, bool)):
            errors.append(f"targets.company_cap.overrides.{name}: days must be a whole number, 1 or more")
    groups = cfg.get("targets.employer_groups") or []
    if not isinstance(groups, list):
        return errors + ["targets.employer_groups must be a list of {name, brands, roles, days, one_active}"]
    for n, group in enumerate(groups, start=1):
        where = f"targets.employer_groups entry {n}"
        if not isinstance(group, dict):
            errors.append(f"{where} must be a mapping")
            continue
        brands = group.get("brands")
        if not isinstance(brands, list) or not [b for b in brands if str(b or "").strip()]:
            errors.append(f"{where} needs brands: a list of employer names")
        roles, days = group.get("roles"), group.get("days")
        if roles is not None and (isinstance(roles, bool) or _int(roles) is None or _int(roles) < 0):
            errors.append(f"{where}: roles must be a whole number, 0 or more")
        if days is not None and (isinstance(days, bool) or _int(days) is None or _int(days) < 1):
            errors.append(f"{where}: days must be a whole number, 1 or more")
        if not isinstance(group.get("one_active", False), bool):
            errors.append(f"{where}: one_active must be true or false")
        if roles is None and not group.get("one_active"):
            errors.append(f"{where} needs roles or one_active: true")
    return errors
