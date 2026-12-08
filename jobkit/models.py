"""Data passed between job sources and the sweep."""

from dataclasses import asdict, dataclass, field, fields

EMPLOYMENT_TYPES = ("full_time", "part_time", "contract", "internship", "temporary")


@dataclass
class Job:
    company: str
    title: str
    url: str                      # public posting page
    apply_url: str = ""           # direct application form when known
    location: str = ""            # free text as the source gives it
    country: str = ""             # ISO 3166 alpha-2 when known
    remote: bool | None = None
    source: str = ""              # "greenhouse", "lever", "reed", "linkedin", "link" ...
    source_id: str = ""           # stable id, e.g. "greenhouse:acme:12345"
    posted: str = ""              # YYYY-MM-DD
    employment_type: str = ""     # one of EMPLOYMENT_TYPES or ""
    salary: str = ""
    description: str = ""         # plain text
    closes: str = ""              # YYYY-MM-DD the posting closes, when the source or the ad says

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict) -> "Job":
        names = {f.name for f in fields(cls)}
        return cls(**{k: v for k, v in data.items() if k in names})


@dataclass
class SearchQuery:
    keywords: list = field(default_factory=list)
    locations: list = field(default_factory=list)   # [{"country": "GB", "places": ["London"]}]
    since: str | None = None                        # YYYY-MM-DD
    limit: int = 200
    url: str = ""                                   # for RSS feeds


@dataclass
class BoardCandidate:
    ats: str
    slug: str
    company: str
    jobs_count: int
    url: str
    locations: list = field(default_factory=list)   # the board's most common job locations, most common first
    samples: list = field(default_factory=list)     # two job titles, so a board of the wrong company stands out
