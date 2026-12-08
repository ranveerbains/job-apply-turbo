"""Closing dates: read from sources or from the ad's own text, kept as `closes` (YYYY-MM-DD).

The queue moves jobs closing within SOON_DAYS up inside their years group, and
hides jobs whose date has passed. A date more than MAX_AHEAD_DAYS away is a
placeholder some boards set ("2099-01-01"), not a deadline, and is dropped.
"""

import datetime as dt
import re

SOON_DAYS = 7
MAX_AHEAD_DAYS = 400
MONTH_FIRST = ("US",)        # countries that write 03/04/2027 for 4 March

MONTHS = {m: i for i, names in enumerate(
    [("jan", "january"), ("feb", "february"), ("mar", "march"), ("apr", "april"), ("may",), ("jun", "june"),
     ("jul", "july"), ("aug", "august"), ("sep", "sept", "september"), ("oct", "october"), ("nov", "november"),
     ("dec", "december")], start=1) for m in names}
_MONTH = r"(?P<{0}>" + "|".join(sorted(MONTHS, key=len, reverse=True)) + r")\.?"
_DATE = (r"(?:(?P<iy>\d{4})-(?P<im>\d{1,2})-(?P<id>\d{1,2})"
         r"|(?P<na>\d{1,2})[/.](?P<nb>\d{1,2})[/.](?P<ny>\d{4}|\d{2})\b"
         r"|(?P<dd>\d{1,2})(?:st|nd|rd|th)?\s+(?:of\s+)?" + _MONTH.format("dm") + r",?(?:\s+(?P<dy>\d{4}))?"
         r"|" + _MONTH.format("md") + r"\s+(?P<mdd>\d{1,2})(?:st|nd|rd|th)?(?:,?\s+(?P<mdy>\d{4}))?)")
_WEEKDAY = r"(?:(?:mon|tue|tues|wed|thu|thur|thurs|fri|sat|sun)[a-z]*,?\s+)?"
# The wording that introduces a deadline, then at most a few joining words before the date.
_CUE = re.compile(
    r"\b(?:closing date|closing on|closes(?: on)?|close date|deadline(?: for applications)?|apply by|apply before|"
    r"applications? (?:close|closing|due|deadline|must be (?:received|submitted) by|(?:will be )?accepted until)|"
    r"(?:last|final) (?:date|day) (?:to|for) appl\w+|open until|advert(?:isement)? closes|expiry date|expires(?: on)?)"
    r"\s*(?:is|on|by|:|-|–)?\s*(?:on|by|at|the)?\s*(?:midnight|\d{1,2}:\d{2}\s*(?:am|pm)?|\d{1,2}\s*(?:am|pm))?,?\s*(?:on\s+)?"
    + _WEEKDAY + _DATE, re.I)


def _today(today=None) -> dt.date:
    return today or dt.date.today()


def _date(match, country: str, today: dt.date) -> dt.date | None:
    g = match.groupdict()
    try:
        if g.get("iy"):
            return dt.date(int(g["iy"]), int(g["im"]), int(g["id"]))
        if g.get("na"):
            a, b, year = int(g["na"]), int(g["nb"]), int(g["ny"])
            year += 2000 if year < 100 else 0
            month_first = (str(country or "").upper() in MONTH_FIRST and b <= 31) or a > 12
            if b > 12:
                month_first = True
            return dt.date(year, a, b) if month_first else dt.date(year, b, a)
        if g.get("dm") or g.get("md"):
            month = MONTHS[(g.get("dm") or g.get("md")).lower()]
            day = int(g.get("dd") or g.get("mdd"))
            year = g.get("dy") or g.get("mdy")
            if year:
                return dt.date(int(year), month, day)
            guess = dt.date(today.year, month, day)
            # "closes 15 January" read in December means next January
            return guess if guess >= today - dt.timedelta(days=60) else dt.date(today.year + 1, month, day)
    except ValueError:
        return None
    return None


def clean(value, today=None) -> str:
    """An ISO date worth keeping, or ''. Placeholder dates far in the future are dropped."""
    text = str(value or "").strip()[:10]
    try:
        date = dt.date.fromisoformat(text)
    except ValueError:
        return ""
    return "" if (date - _today(today)).days > MAX_AHEAD_DAYS else date.isoformat()


def parse(value, *, country: str = "", today=None) -> str:
    """A date the user typed (--closes): ISO, 15/01/2027, 15 Jan 2027, Jan 15 2027. '' if unreadable."""
    today = _today(today)
    match = re.fullmatch(r"\s*" + _WEEKDAY + _DATE + r"\s*", str(value or ""), re.I)
    date = _date(match, country, today) if match else None
    return date.isoformat() if date else ""


def from_text(text: str, *, country: str = "", today=None) -> str:
    """The closing date an ad states ("Closing date: 15 January 2027", "apply by 2027-01-15"), or ''."""
    today = _today(today)
    for match in _CUE.finditer(text or ""):
        date = _date(match, country, today)
        if date:
            return clean(date.isoformat(), today)
    return ""


# The wording that introduces the date an ad was posted.
_POSTED_CUE = re.compile(
    r"\b(?:date posted|posted(?: on| date)?|posting date|date published|published(?: on)?|date listed|listed on)"
    r"\s*(?:is|on|:|-|–)?\s*(?:on\s+)?" + _WEEKDAY + _DATE, re.I)
_POSTED_AGO = re.compile(r"\bposted\s*(?::|-|–)?\s*(?:(today)|(yesterday)|(\d{1,3})\s+(day|week)s?\s+ago)", re.I)


def posted_from_text(text: str, *, country: str = "", today=None) -> str:
    """The date an ad says it was posted ("Posted: 2 September 2026", "Date posted 2026-09-02",
    "Posted 3 days ago"), or ''. Never a date after today."""
    today = _today(today)
    for match in _POSTED_CUE.finditer(text or ""):
        date = _date(match, country, today)
        if date and date > today and not (match.group("dy") or match.group("mdy") or match.group("iy")
                                          or match.group("ny")):
            try:
                date = date.replace(year=date.year - 1)        # "posted 20 December" read in January
            except ValueError:
                date = None
        if date and date <= today:
            return date.isoformat()
    match = _POSTED_AGO.search(text or "")
    if match:
        if match.group(1):
            return today.isoformat()
        if match.group(2):
            return (today - dt.timedelta(days=1)).isoformat()
        days = int(match.group(3)) * (7 if match.group(4).lower() == "week" else 1)
        return (today - dt.timedelta(days=days)).isoformat()
    return ""


def days_left(closes, today=None) -> int | None:
    try:
        return (dt.date.fromisoformat(str(closes or "")[:10]) - _today(today)).days
    except ValueError:
        return None


def soon(closes, today=None) -> bool:
    left = days_left(closes, today)
    return left is not None and 0 <= left <= SOON_DAYS


def passed(closes, today=None) -> bool:
    left = days_left(closes, today)
    return left is not None and left < 0
