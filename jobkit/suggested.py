"""Suggested job sites (packs/suggested_sources.yaml): offered at setup, never used until the user picks one."""

from . import paths
from .config import load_yaml

KINDS = {  # kind -> (config list, fields kept in the config entry)
    "workday": ("sources.workday", ("company", "url")),
    "rss": ("sources.rss", ("name", "url")),
    "agent_board": ("sources.agent_boards", ("name", "url", "notes")),
    "portfolio_page": ("sources.portfolio_pages", ("name", "url")),
    "manual": ("sources.manual", ("name", "url")),
}


def load() -> list:
    data = load_yaml(paths.PACKS / "suggested_sources.yaml", default={}) or {}
    return [s for s in data.get("sources") or [] if isinstance(s, dict)]


def config_entry(s: dict) -> tuple:
    """(config key, entry) the user's config would hold for this suggestion."""
    key, fields = KINDS[s["kind"]]
    entry = {"company" if f == "company" else f: (s.get("name") if f == "company" else s.get(f)) for f in fields}
    return key, {k: v for k, v in entry.items() if v}


def _configured_urls(cfg) -> set:
    urls = set()
    for key, _ in KINDS.values():
        urls |= {str(e.get("url") or e.get("slug") or "").rstrip("/") for e in cfg.get(key) or [] if isinstance(e, dict)}
    return urls


def for_config(cfg) -> list:
    """Suggestions matching the user's industries and target countries, minus those already configured."""
    from .pipeline import target_countries
    industries = {str(i).lower() for i in cfg.get("sources.industries") or []}
    countries = target_countries(cfg)
    have = _configured_urls(cfg)
    out = []
    for s in load():
        tags = {str(i).lower() for i in s.get("industries") or ["any"]}
        where = {str(c).upper() for c in s.get("countries") or ["ANY"]}
        if not ("any" in tags or tags & industries):
            continue
        if not ("ANY" in where or where & countries):
            continue
        if str(s.get("url") or "").rstrip("/") in have:
            continue
        key, entry = config_entry(s)
        out.append({"name": s.get("name", ""), "kind": s.get("kind", ""), "url": s.get("url", ""),
                    "why": s.get("why", ""), "terms": s.get("terms", ""), "config_key": key, "entry": entry})
    return out
