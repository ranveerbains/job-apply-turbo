"""The checks between a filled form and the Submit button: reviews, precheck and the gate.

Nothing here trusts what an agent says about its own work. Reviews are bound to
file hashes, the precheck re-reads form_dump.json against config and the job,
and the gate recomputes everything each time it runs.
"""

import re
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from . import caps, own_docx, provenance, repost, runstate, salary, text, writing
from .config import load_config, load_yaml
from .dedupe import TrackerIndex, distinct_ids
from .errors import CheckFailed
from .jobfolder import folder_for, sha256
from .locking import locked
from .salary import CURRENCIES, convert, parse_amounts, period_named
from .tracker import APPLIED_STATUSES, Editor, Tracker, now

RESTRICTED_BOXES = ("arbitration", "nda", "background_check", "signature", "fee")
CHOICE_TYPES = ("select", "multiselect", "radio", "dropdown", "combobox")   # the form offers fixed options
FIXED_OPTION_TYPES = ("select", "multiselect", "radio", "dropdown")    # no typing: a combobox can take free text
STANDARD_BOXES = ("privacy", "accuracy")
BOX_KINDS = RESTRICTED_BOXES + STANDARD_BOXES + ("marketing", "other")
REVIEW_KINDS = ("docs", "answers", "form")

# Wording that decides a checkbox's kind whatever the form-filler called it. Order = strictness.
BOX_PATTERNS = [
    ("arbitration", r"arbitra|schieds|class[- ]action|collective action|representative action|jury|\bwaive|waiver|"
                    r"dispute resolution|right to sue|verzicht|renuncia|renonc"),
    ("nda", r"non-?disclosure|\bnda\b|confidentiality (agreement|undertaking|obligation)|"
            r"\bi (will|shall|agree to) keep\b.{0,40}confidential|agree (not to|to not) disclose|"
            r"geheimhaltung|verschwiegenheit|confidencialidad|accord de confidentialit"),
    ("background_check", r"background (check|screen|investigation|verification)|consumer report|"
                         r"criminal (record|history|background|offen)|convict|credit check|reference check|"
                         r"pre-?employment (screen|check|test)|drug (test|screen)|investigative|"
                         r"(contact|verify) (my )?(references|referees|former employers|previous employers|"
                         r"employment history)|hireright|checkr|führungszeugnis|hintergrundprüfung|antecedentes|"
                         r"casier judiciaire|vérification des antécédents"),
    ("signature", r"signature|e-?sign|electronically sign|sign(ing|ed)? (this )?(application )?electronically|"
                  r"\bsign(ed|ing)? (here|below|this|the)|\bto sign\b|typed name|type (your|my) (full )?name|"
                  r"unterschrift|firma (electr|digital)|assinatura"),
    ("fee", r"\bfees?\b|\bpayment\b|\bpay (a|the|an)\b|\bcharged?\b|deposit|deduct|reimburs|gebühr|\bfrais\b|"
            r"tarifa|cuota|\btassa\b|\btaxa\b"),
    ("marketing", r"marketing|newsletter|promotional|job alerts?|talent (community|pool|network)|"
                  r"future (opportunities|roles|vacancies)|keep me (informed|updated|posted)|send me (news|updates)"),
]
# Things sometimes packed into an NDA box that the user's standing NDA answer never covers.
NDA_EXTRAS = re.compile(r"non-?compet|non-?solicit|restrictive covenant|restraint of trade|intellectual property|"
                        r"assign\w*.{0,40}\b(inventions?|rights|work product)|"
                        r"\b(inventions?|work product)\b.{0,40}assign", re.I)
DECLINE = re.compile(r"decline|prefer not|not (to )?(say|disclose|answer|specify|identify)|don'?t wish|do not wish|"
                     r"choose not|rather not|wish not|not wish|not want to (answer|say)", re.I)
DEMOGRAPHICS = [
    ("transgender", r"transgender|trans\b|gender identity (differ|same)"),
    ("sexual_orientation", r"sexual orientation|lgbt|queer|\bgay\b|lesbian|bisexual"),
    ("gender", r"\bgender\b|\bsex\b"),
    ("race", r"\brace\b|ethnic|hispanic|latin[oax]"),
    ("indigenous", r"indigenous|aboriginal|torres strait|first nations|\bm[aā]ori\b"),
    ("veteran", r"veteran|military status|armed forces"),
    ("disability", r"disab|neurodiver"),
    ("religion", r"religio|spiritual"),
    ("socioeconomic", r"socio-?economic|free school meals|type of school|first (person )?in (your|my|their) family|"
                      r"parents?\b.{0,40}(degree|universit|higher education)|caring responsibilit|\bcarer\b"),
]
SECRET_FIELDS = re.compile(r"password|passcode|social security|\bssn\b|national insurance|\bnino\b|passport (number|no)|"
                           r"\bnric\b|tax file number|\btfn\b|social insurance|credit card|card number|\bcvv\b|"
                           r"bank account|\biban\b|sort code|national id|identity (card|number)", re.I)
SALARY_FIELD = re.compile(r"salary|compensation|pay (expectation|range)|expected (pay|base|ctc|rate)|remuneration|"
                          r"desired (pay|rate)|\bctc\b|hourly rate|wage|rate of pay|pay rate|day rate|daily rate|"
                          r"\bpay\b.{0,20}expect|expect\w*.{0,20}\bpay\b|minimum (acceptable )?(pay|rate)|package|"
                          r"\b(desired|expected|monthly|annual|yearly|weekly|hourly|daily|base|target|minimum) "
                          r"(\w+ )?(pay|rate)\b|"
                          r"gehalt|vergütung|salaire|salario|sueldo|retribuzione", re.I)
SPONSOR = re.compile(r"sponsor", re.I)
AUTHORISED = re.compile(r"authori[sz]ed to work|authori[sz]ation to work|work authori[sz]ation|right to work|"
                        r"legally (permitted|eligible|entitled|able|allowed)|eligible to work|work permit|"
                        r"permission to work|lawfully|work(ing)? rights|right to live and work|employment eligibility|"
                        r"unrestricted (right|permission)", re.I)
# "Can you work without sponsorship?" asks the opposite of "Will you require sponsorship?"
WITHOUT_SPONSOR = re.compile(r"without (\w+ ){0,4}sponsor|\b(not|never) (\w+ ){0,3}(require|need)\w* (\w+ ){0,3}sponsor|"
                             r"no need (for|of) (\w+ )?sponsor", re.I)
# "Do you need a visa / work permit?": yes means the user is not free to work there
NEEDS_PERMIT = re.compile(r"\b(require|need)s?\b[^?]{0,40}\b(visa|work permit|permit to work|work pass|"
                          r"employment pass)", re.I)
CONSENT_VALUE = re.compile(r"^\s*(i )?(agree|accept|consent|acknowledge|authori[sz]e|confirm|understand|certify)|"
                           r"^\s*i do\b", re.I)
INJECTION = re.compile(
    r"ignore (all |any |your |the |of )*(previous|prior|above|earlier|other) (instructions|prompts?)|disregard (the|all|any|your) "
    r"(previous |prior |above )?instructions|system prompt|(ai|llm|language model|automated|bot|agent|assistant)s?"
    r"( applicants?| tools?)?[,:]? (must|should|please|are required to|need to) |if you are an? (ai|llm|language model|"
    r"bot|agent|assistant)|note to (ai|llm|agents?|assistants?|bots?)", re.I)
_AI = r"(?:generative ai|gen ?ai|a\.i\.|ai|artificial intelligence|chatgpt|large language models?|llms?)(?![\w-])"
_NOT = r"(?:do not|don'?t|must not|should not|may not|cannot|can'?t|please avoid|refrain from)"
NO_AI = re.compile(
    rf"{_NOT} (?:use|using|rely on|relying on) (?:any )?{_AI}(?: tools?| assistants?| assistance)?|"
    rf"\b{_AI}(?: tools?| assistants?| assistance)? (?:must|should|may|can) ?not be used|"
    rf"without (?:using |the (?:use|help|assistance) of |help from |assistance from )?(?:any )?{_AI}"
    rf"(?: tools?| assistance| help)|"
    rf"(?:answer|write|respond|complete)[^.\n]{{0,50}}without (?:using )?(?:any )?{_AI}|"
    r"\bno ai[- ](?:generated|written|assisted) (?:answers?|responses?|applications?|content|cover letters?)|"
    r"\bai[- ](?:generated|written|assisted) (?:answers?|responses?|applications?|cover letters?)[^.\n]{0,60}"
    r"(?:rejected|disqualified|not (?:be )?(?:accepted|considered|reviewed))", re.I)
# A statement or answer that says AI was not used. Only the applicant can make it.
AI_DECLARATION = re.compile(
    rf"(?:\bi (?:hereby )?(?:confirm|certify|declare|attest|affirm|agree|acknowledge)|\bmy (?:own )?(?:answers?|"
    rf"responses?|application)|\bthese answers|\bthis application)[^.\n]{{0,100}}?"
    rf"(?:\b(?:without|not|never)\b(?: \w+){{0,4}}? {_AI}|\bno {_AI})|"
    rf"\b(?:did|have) you use[d]? (?:any )?{_AI}[^?\n]{{0,60}}?(?:writ|answer|complet|prepar|draft|application|"
    rf"response|cover letter)", re.I)
MULTI_TENANT_PATH = ("greenhouse.io", "lever.co", "ashbyhq.com", "smartrecruiters.com", "workable.com")
MULTI_TENANT_HOST = ("myworkdayjobs.com", "recruitee.com", "teamtailor.com", "bamboohr.com", "icims.com",
                     "jobvite.com", "breezy.hr", "pinpointhq.com", "personio.de", "personio.com", "taleo.net",
                     "oraclecloud.com", "applytojob.com", "zohorecruit.com", "freshteam.com", "github.io",
                     "notion.site", "webflow.io", "netlify.app", "vercel.app", "herokuapp.com", "wixsite.com")


# ---------------------------------------------------------------- the job

class JobContext:
    def __init__(self, ws, job_id: str, config=None, rows=None):
        self.ws = ws
        self.config = config or load_config(ws)
        self.rows = rows if rows is not None else Tracker(ws).rows()
        self.row = Editor(self.rows).get(job_id)
        self.id = job_id
        self.folder = folder_for(ws, self.row)
        self.meta, self.description = self.folder.read_jd()
        self.company = str(self.row.get("company") or self.meta.get("company") or "")
        self.role = str(self.row.get("role") or self.meta.get("role") or "")
        self.country = text_country(self.row.get("country") or self.meta.get("country"))
        self.names = self.folder.doc_names(self.config, self.company)
        self._salary = None

    def salary_decision(self) -> dict:
        """What `./jk salary` gives for this job, from the files as they are now."""
        if self._salary is None:
            inputs = salary.job_inputs(self.config, self.folder, self.meta, self.company, self.country)
            self._salary = salary.decide(self.config, inputs)
        return self._salary

    def doc_paths(self) -> list:
        """Rendered PDFs for this job, in a fixed order."""
        out = []
        for key in ("resume_pdf", "letter_pdf", "statement_pdf"):
            path = self.folder.path / self.names[key]
            if path.exists():
                out.append(path)
        return out

    def review_doc_paths(self) -> list:
        """Every rendered document that may be uploaded, PDF and DOCX: a docs review covers all of them."""
        return [self.folder.path / name for name in self.names.values() if (self.folder.path / name).exists()]

    def allowed_uploads(self) -> set:
        return {name for name in self.names.values() if (self.folder.path / name).exists()}

    def resume_orgs(self) -> list:
        try:
            data = load_yaml(self.ws.resume, default={}) or {}
        except Exception:
            return []
        return [e.get("org") for s in data.get("sections") or [] for e in s.get("entries") or [] if e.get("org")]

    def own_text(self) -> str:
        """resume.yaml and facts.md as written: names in them are the user's own (an employer, a tool they use)."""
        out = []
        for path in (self.ws.resume, self.ws.facts):
            try:
                out.append(path.read_text(encoding="utf-8"))
            except (OSError, UnicodeDecodeError):
                pass
        return "\n".join(out)


def text_country(value) -> str:
    return "NO" if value is False else str(value or "").upper()


# ---------------------------------------------------------------- reviews

def review_files(ctx: JobContext, kind: str) -> dict:
    folder = ctx.folder
    if kind == "docs":
        paths = ctx.review_doc_paths() + ([folder.spec] if folder.spec.exists() else [])
    elif kind == "answers":
        paths = [folder.answers_draft] if folder.answers_draft.exists() else []
    elif kind == "form":
        paths = [folder.form_dump] if folder.form_dump.exists() else []
    else:
        raise CheckFailed(f"unknown review kind '{kind}'")
    return {p.name: sha256(p) for p in paths}


def load_reviews(ctx: JobContext) -> list:
    data = ctx.folder.read_json(ctx.folder.reviews, default=[])
    return data if isinstance(data, list) else []


def add_review(ctx: JobContext, kind: str, verdict: str, notes: str = "") -> dict:
    files = review_files(ctx, kind)
    if not files:
        what = {"docs": "no rendered documents (run ./jk build)", "answers": "no answers_draft.md",
                "form": "no form_dump.json"}[kind]
        raise CheckFailed(f"{ctx.id}: nothing to review: {what}")
    # The lines of facts, resume, stories and answers the reviewer checked against (jobkit.provenance)
    entry = {"kind": kind, "verdict": verdict, "at": now(), "files": files, "notes": notes or "",
             "sources": provenance.snapshot(ctx.ws)}
    with locked(ctx.folder.reviews):        # two reviewers recording at once must not lose a verdict
        reviews = load_reviews(ctx)
        reviews.append(entry)
        ctx.folder.write_json(ctx.folder.reviews, reviews)
    return entry


def review_state(ctx: JobContext, kind: str) -> tuple:
    """(ok, message). The latest review of a kind counts, and only while its hashes match the files now."""
    latest = None
    for entry in load_reviews(ctx):
        if entry.get("kind") == kind:
            latest = entry
    if not latest:
        return False, f"no {kind} review recorded"
    if latest.get("verdict") != "pass":
        return False, f"latest {kind} review is '{latest.get('verdict')}'"
    current = review_files(ctx, kind)
    reviewed = latest.get("files") or {}
    changed = sorted(n for n in set(current) | set(reviewed) if current.get(n) != reviewed.get(n))
    if changed:
        return False, f"{kind} review is stale: changed since review: {', '.join(changed)}"
    gone = provenance.withdrawn(ctx.ws, latest.get("sources"))    # added lines never count, only lost ones
    if gone:
        return False, (f"{kind} review is stale: since the review, {'; '.join(gone)}. Review again against the "
                       "current files (rebuild first if a document used what was withdrawn)")
    return True, f"{kind} review passed at {latest.get('at')}"


# ---------------------------------------------------------------- helpers

def _norm(value) -> str:
    if isinstance(value, (list, tuple)):
        value = ", ".join(str(v) for v in value)
    return "" if value is None or value is False else str(value).strip()


def _empty(value) -> bool:
    return _norm(value) == ""


def yes_no(value) -> str | None:
    v = text.normalize(_norm(value))
    if not v:
        return None
    if re.match(r"^(yes|y|true)\b", v):
        return "yes"
    if re.match(r"^(no|n|false)\b", v):
        return "no"
    if re.search(r"\b(not|never|dont|don t|cannot|can t|won t|without)\b", v) or "n't" in _norm(value).lower():
        return "no"
    if re.search(r"\b(i am|i will|i do|i have|i require|i need|require|need|authori[sz]ed|eligible|citizen)\b", v):
        return "yes"
    return None


def base_domain(host: str) -> str:
    parts = (host or "").lower().split(".")
    if len(parts) >= 3 and len(parts[-1]) == 2 and parts[-2] in ("co", "com", "org", "net", "ac", "gov", "edu"):
        return ".".join(parts[-3:])
    return ".".join(parts[-2:])


def _tenant(url: str) -> str:
    parts = urlsplit(url if "://" in (url or "") else "https://" + (url or ""))
    query = parse_qs(parts.query)
    if query.get("for"):
        return query["for"][0].lower()
    segments = [s for s in parts.path.split("/") if s]
    if segments and segments[0] in ("embed", "v1", "boards"):
        segments = segments[1:]
    domain = base_domain(parts.hostname or "")
    if domain == "workable.com" and segments[:1] == ["j"]:
        return ""                 # a Workable short link (/j/<code>) names the job, not the company
    if domain == "smartrecruiters.com":
        return _smartrecruiters_company(segments)
    return segments[0].lower() if segments else ""


SR_POSTING_ID = re.compile(r"[0-9a-f]{8}|\d{6,}")


def _smartrecruiters_company(segments: list) -> str:
    """The company in a SmartRecruiters path: /<Company>/<id>-slug, /ni/<Company>/<id>-slug (or another
    two-letter prefix), and the form at /oneclick-ui/company/<Company>/publication/<id>. A two-letter first
    segment is a prefix only when a posting id follows the company: /EY/<id>-slug/apply names the company EY."""
    lowered = [s.lower() for s in segments]
    if lowered[:1] == ["oneclick-ui"]:
        if "company" in lowered and lowered.index("company") + 1 < len(lowered):
            return lowered[lowered.index("company") + 1]
        return ""
    if len(lowered) >= 3 and re.fullmatch(r"[a-z]{2}", lowered[0]) and SR_POSTING_ID.match(lowered[2]):
        return lowered[1]
    return lowered[0] if lowered else ""


def _workable_code(url: str) -> str:
    """The job code in a Workable link: apply.workable.com/j/<code> or /<company>/j/<code>/apply/."""
    segments = [s for s in urlsplit(url if "://" in (url or "") else "https://" + (url or "")).path.split("/") if s]
    for i, segment in enumerate(segments[:-1]):
        if segment == "j" and i <= 1:
            return segments[i + 1].lower()
    return ""


def _same_tenant(form_url: str, job_url: str, domain: str) -> bool:
    mine, theirs = _tenant(form_url), _tenant(job_url)
    if domain == "workable.com" and not (mine and theirs):
        code = _workable_code(job_url)        # a short link has no company: the job code must match instead
        return bool(code) and code == _workable_code(form_url)
    if domain == "smartrecruiters.com":
        return bool(mine) and mine == theirs  # a link with no company proves nothing
    return mine == theirs


def same_site(form_url: str, job_urls) -> bool:
    form = urlsplit(form_url if "://" in (form_url or "") else "https://" + (form_url or ""))
    host = (form.hostname or "").lower()
    if not host:
        return False
    for job_url in job_urls:
        if not job_url:
            continue
        other = urlsplit(job_url if "://" in job_url else "https://" + job_url)
        other_host = (other.hostname or "").lower()
        domain = base_domain(other_host)
        if domain != base_domain(host):
            continue
        if domain in MULTI_TENANT_HOST and other_host != host:
            continue
        if domain in MULTI_TENANT_PATH and not _same_tenant(form_url, job_url, domain):
            continue
        return True
    return False


def company_patterns(name: str):
    """Regex for a company name in free text. Single words are case-sensitive ('Square' not 'square')."""
    words = str(name or "").split()
    while len(words) > 1 and text.normalize(words[-1]) in text.LEGAL_SUFFIXES:
        words.pop()
    if not words or len(" ".join(words)) < 3:
        return None
    body = r"\s+".join(re.escape(w) for w in words)
    flags = re.I if len(words) > 1 else 0
    return re.compile(r"(?<![A-Za-z0-9])" + body + r"(?![A-Za-z0-9])", flags)


def other_companies_in(value: str, ctx: JobContext) -> list:
    """Tracker companies named in `value`, other than this job's company and names from the user's own files."""
    exempt = [ctx.company] + ctx.resume_orgs()
    own = None
    found = []
    for row in ctx.rows:
        name = str(row.get("company") or "")
        if not name or row["id"] == ctx.id or name in found or any(text.same_company(name, e) for e in exempt if e):
            continue
        regex = company_patterns(name)
        if not (regex and regex.search(value or "")):
            continue
        if own is None:
            own = ctx.own_text()
        if regex.search(own):       # their employer or a tool they use, even when the resume has no `org` field
            continue
        found.append(name)
    return found


def classify_box(box: dict) -> str:
    declared = str(box.get("kind") or "other").lower()
    if declared not in BOX_KINDS:
        declared = "other"
    if declared in RESTRICTED_BOXES:
        return declared
    label = str(box.get("text") or "")
    for kind, pattern in BOX_PATTERNS:
        if re.search(pattern, label, re.I):
            return kind
    return declared


def nda_agreed(label: str, config) -> bool:
    """True for a plain NDA when the user said at setup to agree to NDAs. Anything bundled with it still asks."""
    if config.get("forms.nda_boxes") != "agree" or NDA_EXTRAS.search(label):
        return False
    return {k for k, p in BOX_PATTERNS if k in RESTRICTED_BOXES and re.search(p, label, re.I)} == {"nda"}


def _period_factor(label: str, market_period: str, value: str = "") -> float:
    """Multiply a form amount by this to compare it with the market's period."""
    asked = period_named(value, label)
    return convert(1.0, asked, market_period) if asked else 1.0


# ---------------------------------------------------------------- precheck

class Findings:
    def __init__(self):
        self.fails, self.warns, self.asks = [], [], []

    def fail(self, message):
        self.fails.append(message)

    def warn(self, message):
        self.warns.append(message)

    def ask(self, message):
        self.asks.append(message)

    def as_dict(self) -> dict:
        return {"ok": not self.fails, "fails": self.fails, "warns": self.warns, "asks": self.asks}


IDENTITY = [
    ("first_name", r"first name|given name|forename|vorname|prénom|prenom"),
    ("last_name", r"last name|surname|family name|nachname|nom de famille|apellido"),
    ("preferred_name", r"preferred name|nickname|known as"),
    ("full_name", r"^(full |legal |your )?name\*?$|full name|legal name|your name|"
                  r"(applicant|candidate)('?s)? (\w+ ){0,2}name|^name \("),
    ("email", r"e-?mail"),
    ("phone", r"phone|mobile|telephone|cell\b"),
    ("pronouns", r"pronoun"),
    ("linkedin", r"linkedin"),
    ("github", r"github"),
    ("portfolio", r"portfolio"),
    ("website", r"website|personal site|personal url|blog"),
]


def _digits(value) -> str:
    return re.sub(r"\D", "", _norm(value))


def _check_identity(label: str, value: str, ctx: JobContext, out: Findings) -> bool:
    person = ctx.config.get("person") or {}
    links = person.get("links") or {}
    low = label.lower()
    for key, pattern in IDENTITY:
        if not re.search(pattern, low):
            continue
        if re.search(r"emergency|referee|referr|reference|manager|supervisor|company|employer|school|universit|college", low):
            return False
        if key == "phone" and re.search(r"device type|phone code|country code|extension|ext\.", low):
            return False                  # parts of a phone entry (Workday), not the number itself
        if _empty(value):
            return True
        if key in ("first_name", "last_name"):
            allowed = [person.get(key)] + ([person.get("preferred_name")] if key == "first_name" else [])
            ok = any(a and text.normalize(a) == text.normalize(value) for a in allowed)
        elif key == "preferred_name":
            ok = text.normalize(value) in {text.normalize(person.get("preferred_name") or ""),
                                           text.normalize(person.get("first_name") or "")}
        elif key == "full_name":
            ok = text.normalize(value) in {text.normalize(ctx.config.full_name),
                                           text.normalize(f"{person.get('preferred_name') or ''} {person.get('last_name') or ''}")}
        elif key == "email":
            ok = bool(person.get("email")) and value.strip().lower() == str(person.get("email")).strip().lower()
        elif key == "phone":
            mine, theirs = _digits(person.get("phone")), _digits(value)
            ok = bool(mine) and len(theirs) >= 6 and (mine.endswith(theirs) or theirs.endswith(mine))
        elif key == "pronouns":
            ok = DECLINE.search(value) is not None or (
                bool(person.get("pronouns")) and text.normalize(value) == text.normalize(person.get("pronouns")))
        else:
            configured = [links.get(key)] + ([links.get("portfolio"), links.get("github"), links.get("linkedin")]
                                           if key == "website" else [])     # a website row may hold his GitHub or LinkedIn link
            ok = any(c and text.urls_match(c, value) for c in configured)
        if not ok:
            out.fail(f"'{label}' is '{value}', which does not match config.yaml person.{key}")
        return True
    return False


def _check_links(label: str, value: str, ctx: JobContext, out: Findings):
    configured = [v for v in (ctx.config.get("person.links") or {}).values() if v]
    for url in re.findall(r"(?:https?://|www\.)[^\s,;<>\"')]+|\b(?:linkedin|github)\.com/[^\s,;<>\"')]+", value or "", re.I):
        if not any(text.urls_match(url, c) for c in configured):
            out.fail(f"'{label}' contains a link that is not in config.yaml person.links: {url}")


def _check_work_rights(label: str, value: str, ctx: JobContext, out: Findings):
    is_sponsor, is_auth = bool(SPONSOR.search(label)), bool(AUTHORISED.search(label))
    needs_permit = not is_sponsor and bool(NEEDS_PERMIT.search(label))
    if not (is_sponsor or is_auth or needs_permit) or _empty(value):
        return
    if not ctx.country:
        out.warn(f"'{label}': the job has no country, so the work-rights answer cannot be checked")
        return
    rights = (ctx.config.get("work_rights") or {}).get(ctx.country)
    if not isinstance(rights, dict):
        out.ask(f"'{label}' answered '{value}' but config.yaml has no work_rights for {ctx.country}")
        return
    authorised, sponsor = bool(rights.get("authorised")), bool(rights.get("needs_sponsorship"))
    if is_sponsor and WITHOUT_SPONSOR.search(label):
        expected, topic = ("yes" if authorised and not sponsor else "no"), "authorised without sponsorship"
    elif is_sponsor:
        expected, topic = ("yes" if sponsor else "no"), "needs sponsorship"
    elif needs_permit:
        expected, topic = ("yes" if sponsor or not authorised else "no"), "needs a visa or permit"
    else:
        expected, topic = ("yes" if authorised else "no"), "authorised to work"
    answer = yes_no(value)
    if answer is None:
        out.warn(f"'{label}': could not read '{value}' as yes or no ({ctx.country}: {topic} = {expected})")
    elif answer != expected:
        out.fail(f"'{label}' answered '{value}' but config.yaml says {ctx.country} {topic}: {expected}")


def _check_salary(label: str, value: str, ctx: JobContext, out: Findings, approved: bool = False,
                  choice: bool = False):
    if not SALARY_FIELD.search(label) or _empty(value):
        return
    amounts = parse_amounts(value)
    if not amounts:
        return
    market = (ctx.config.get("salary.markets") or {}).get(ctx.country) if ctx.country else None
    if not isinstance(market, dict):
        out.fail(f"'{label}' has a figure ({value}) but config.yaml salary.markets has no entry for "
                 f"{ctx.country or 'this job'}: the number would be invented")
        return
    floor = market.get("floor") or 0
    currency = str(market.get("currency") or "").upper()
    named = {code for code, pattern in CURRENCIES.items() if re.search(pattern, f"{label} {value}", re.I)}
    if currency and named and currency not in named:
        out.ask(f"'{label}' is {value} in {'/'.join(sorted(named))}, but salary.markets.{ctx.country} is in "
                f"{currency}: confirm the figure with the user")
        return
    factor = _period_factor(label, market.get("period") or "year", value)
    lowest, highest = min(amounts) * factor, max(amounts) * factor
    expected = market.get("expected") or floor
    period = market.get("period", "year")
    if floor and lowest < floor / 2:
        out.ask(f"'{label}' is {value}, under half your floor of {floor} {currency} per {period}: "
                f"wrong period or currency?")
    elif floor and lowest < floor:
        out.warn(f"'{label}' is {value}, below your floor of {floor} {currency} per {period}")
    if expected and highest > 3 * expected:
        out.ask(f"'{label}' is {value}, over three times your expected {expected} {currency} per {period}: "
                f"wrong period or currency?")
    if not approved:
        _check_salary_rule(label, amounts, factor, ctx, out, value, choice)


def _check_salary_rule(label: str, amounts: list, factor: float, ctx: JobContext, out: Findings, value: str,
                       choice: bool = False):
    """The figure must be the one `./jk salary` gives from the recorded inputs, unless the user approved it."""
    decision = ctx.salary_decision()
    kind = salary.field_kind(label)
    if str(decision.get("company_type_from") or "").startswith("jd.md"):
        out.warn(f"'{label}': company type '{decision['company_type']}' was recorded by an agent "
                 f"({decision['company_type_from']}): name it in the report")
    if kind != "current" and decision["action"] == "skip":
        out.fail(f"'{label}' is filled but {decision['reason']}: skip the job")
        return
    if kind != "current" and decision["action"] != "enter":
        out.ask(f"'{label}' is {value}, but the salary rule needs the user: {decision['reason']}")
        return
    target = salary.target_for(decision, kind)
    unit = f"{decision['currency']} per {decision['period']}"
    if target is None:
        key = "current" if kind == "current" else "floor"
        out.fail(f"'{label}' is {value}, but config.yaml salary.markets.{ctx.country}.{key} is not set: "
                 f"the figure would be invented (leave it for the user)")
        return
    values = [a * factor for a in amounts]
    top = max(values)
    values = [v for v in values if v >= top / 5]           # drop a bonus %, a year
    slack = max(target * 0.005, factor)                     # whole-unit rounding after a period conversion
    low, high = min(values), max(values)
    if choice and low < high and low >= high / 2:           # a dropdown option that is a range
        ok = low - slack <= target <= high + slack
    elif choice:
        ok = abs(high - target) <= slack
    else:                                                   # typed: the figure itself, never a range around it
        ok = all(abs(v - target) <= slack for v in values)
    if not ok:
        what = {"expected": "the salary rule gives", "minimum": "your floor is", "current": "your current pay is"}[kind]
        how = f" ({decision['reason']})" if kind == "expected" else ""
        out.fail(f"'{label}' is {value}, but {what} {salary.show(target)} {unit}{how}. "
                 f"Enter that (see ./jk salary {ctx.id}), or get the user's approval")


def _check_demographics(label: str, value: str, ctx: JobContext, out: Findings):
    low = label.lower()
    category = next((c for c, p in DEMOGRAPHICS if re.search(p, low)), None)
    if not category or _empty(value):
        return
    policy = ctx.config.get("forms.demographics") or "decline"
    answers = ctx.config.get("forms.demographic_answers") or {}
    if DECLINE.search(value):
        return
    if policy == "decline":
        out.fail(f"'{label}' answered '{value}' but forms.demographics is decline")
        return
    wanted = answers.get(category)
    if category == "race" and not wanted:
        wanted = answers.get("ethnicity")
    # One wording, or a list of wordings the user accepts for the category (option names differ by country)
    wordings = [str(w) for w in (wanted if isinstance(wanted, list) else [wanted]) if w and str(w).strip()]
    if not wordings:
        out.fail(f"'{label}' answered '{value}' but forms.demographic_answers has no '{category}'")
    elif not any(f" {text.normalize(w)} " in f" {text.normalize(value)} " for w in wordings):  # whole words: "Man" is not in "Woman"
        shown = " or ".join(f"'{w}'" for w in wordings)
        out.fail(f"'{label}' answered '{value}' but forms.demographic_answers.{category} is {shown}")


def _check_boxes(dump: dict, ctx: JobContext, out: Findings):
    legal = ctx.config.get("forms.legal_boxes") or "ask"
    marketing_ok = bool(ctx.config.get("forms.marketing_consent"))
    for box in dump.get("checkboxes") or []:
        kind = classify_box(box)
        label = str(box.get("text") or "")[:90]
        checked, required, approved = bool(box.get("checked")), bool(box.get("required")), \
            box.get("approved_by_user") is True
        if AI_DECLARATION.search(str(box.get("text") or "")):
            if checked and not approved:
                out.fail(f"a declaration that AI was not used was ticked by an agent; only the user ticks it: '{label}'")
            elif required and not checked:
                out.ask(f"required declaration that AI was not used: only you can make it: '{label}'")
            continue
        if kind == "nda" and nda_agreed(str(box.get("text") or ""), ctx.config):
            if checked:
                out.warn(f"NDA box ticked under forms.nda_boxes, name it in the report: '{label}'")
            elif required:
                out.fail(f"required NDA box left unticked but forms.nda_boxes is agree: '{label}'")
            continue
        if kind in RESTRICTED_BOXES:
            if checked and not approved:
                out.fail(f"{kind} box ticked without the user's approval: '{label}'")
            elif required and not checked:
                out.ask(f"required {kind} box needs the user's decision: '{label}'")
        elif kind == "marketing":
            if checked and not (marketing_ok or approved):
                out.fail(f"marketing box ticked but forms.marketing_consent is false and the user did not "
                         f"approve it for this job: '{label}'")
            elif required and not checked:
                out.ask(f"required box bundles marketing consent: '{label}'")
        elif kind in STANDARD_BOXES:
            if legal == "ask":
                if checked and not approved:
                    out.fail(f"{kind} box ticked without asking (forms.legal_boxes is ask): '{label}'")
                elif required and not checked:
                    out.ask(f"required {kind} box: ask the user before ticking: '{label}'")
            elif required and not checked:
                out.fail(f"required {kind} box left unticked: '{label}'")
        else:
            if checked and not approved:
                out.warn(f"unclassified box ticked, reviewer must confirm: '{label}'")
            elif required and not checked:
                out.ask(f"required box needs the user's decision: '{label}'")


def _check_consent_field(field: dict, label: str, value: str, ctx: JobContext, out: Findings):
    """Legal consent and signatures asked as a dropdown, radio or text field instead of a checkbox."""
    kind = next((k for k, p in BOX_PATTERNS if re.search(p, label, re.I)), None)
    if not kind:
        return
    approved = field.get("approved_by_user") is True
    standing = kind == "nda" and nda_agreed(label, ctx.config)
    if kind in RESTRICTED_BOXES and re.search(dict(BOX_PATTERNS)["signature"], label, re.I):
        kind = "signature"  # "type your name to sign the NDA" is a signature first
    if _empty(value):
        if field.get("required") and kind in RESTRICTED_BOXES:
            out.ask(f"required {kind} question needs the user's decision: '{label[:90]}'")
        return
    answer = yes_no(value)
    agreed = answer != "no" and (answer == "yes" or bool(CONSENT_VALUE.search(value)))
    if kind == "signature" and not approved:
        out.fail(f"'{label[:90]}' is a signature: only the user signs")
    elif kind in RESTRICTED_BOXES and agreed and not approved and not standing:
        out.fail(f"{kind} accepted in '{label[:90]}' without the user's approval")
    elif kind == "marketing" and agreed and not approved and not ctx.config.get("forms.marketing_consent"):
        out.fail(f"marketing accepted in '{label[:90]}' but forms.marketing_consent is false")


def _check_upload_path(raw: str, ctx: JobContext, out: Findings, label) -> None:
    """A filename with folders must point inside this job's folder, not at another application's resume."""
    if "/" not in raw and "\\" not in raw:
        return
    path = Path(raw.replace("\\", "/")).expanduser()
    path = (path if path.is_absolute() else ctx.folder.path / path).resolve()
    if path.parent != ctx.folder.path.resolve():
        out.fail(f"upload '{raw}' for '{label}' is outside this job's folder")


def precheck(ctx: JobContext, dump: dict | None = None) -> Findings:
    out = Findings()
    if dump is None:
        dump = ctx.folder.read_json(ctx.folder.form_dump)
        if dump is None:
            out.fail("form_dump.json is missing")
            return out
    if not isinstance(dump, dict):
        out.fail("form_dump.json must be an object")
        return out
    if dump.get("job_id") != ctx.id:
        out.fail(f"form_dump.json is for '{dump.get('job_id')}', not {ctx.id}")

    # Right job
    job_urls = [ctx.row.get("apply_url"), ctx.meta.get("apply_url"), ctx.meta.get("source_url")]
    if not dump.get("url"):
        out.fail("form_dump.json has no url")
    elif not same_site(dump["url"], job_urls):
        out.fail(f"the form is at {urlsplit(dump['url']).hostname}, not the job's site ({ctx.row.get('apply_url')})")
    shown_company = _norm(dump.get("company_shown"))
    if not shown_company:
        out.fail("company_shown is empty: read the company name off the form")
    elif not (text.same_company(shown_company, ctx.company)
              or text.company_key(ctx.company) in text.normalize(shown_company)):
        out.fail(f"the form shows company '{shown_company}', but this job is at '{ctx.company}'. If the tracker"
                 f" holds a job-board or legal-entity name, run ./jk tracker set {ctx.row.get('id')}"
                 " company=<employer>; never edit form_dump.json labels or values to pass")
    shown_role = _norm(dump.get("role_shown"))
    if not shown_role:
        out.fail("role_shown is empty: read the job title off the form")
    else:
        a, b = text.title_key(shown_role), text.title_key(ctx.role)
        if not (text.title_similarity(shown_role, ctx.role) or (a and b and (a in b or b in a))):
            out.fail(f"the form shows role '{shown_role}', but this job is '{ctx.role}'")

    # Uploads are this job's documents
    allowed = ctx.allowed_uploads()
    uploads = dump.get("uploads") or []
    for upload in uploads:
        _check_upload_path(str(upload.get("filename") or ""), ctx, out, upload.get("label"))
        name = str(upload.get("filename") or "").replace("\\", "/").split("/")[-1]
        if name not in allowed:
            out.fail(f"upload '{name}' for '{upload.get('label')}' is not one of this job's documents "
                     f"({', '.join(sorted(allowed)) or 'none built'})")
    upload_labels = {text.normalize(u.get("label")) for u in uploads if u.get("filename")}

    guard = ctx.config.get("guard") or {}
    for field in dump.get("fields") or []:
        label = _norm(field.get("label")) or "(no label)"
        value = _norm(field.get("value"))
        ftype = str(field.get("type") or "text").lower()
        if value and field.get("approved_by_user") is not True and AI_DECLARATION.search(label):
            out.fail(f"'{label}' asks the applicant to state whether AI was used: leave it for the user")
        if field.get("required") and _empty(field.get("value")):
            if not (ftype == "file" and text.normalize(label) in upload_labels):
                out.fail(f"required field '{label}' is empty")
        if ftype != "file":
            _check_consent_field(field, label, value, ctx, out)
        if _empty(value):
            continue
        if SECRET_FIELDS.search(label):
            out.fail(f"'{label}' must be typed by the user, never by Claude")
            continue
        for kind, term in writing.guard_hits(value, guard):
            out.fail(f"'{label}' contains a {'never-claim' if kind == 'never_claim' else 'confidential'} term: '{term}'")
        if writing.hidden_hits(value):
            out.fail(f"'{label}' contains hidden characters")
        identity = _check_identity(label, value, ctx, out)
        _check_links(label, value, ctx, out)
        if not identity and ftype not in FIXED_OPTION_TYPES:    # an option picked from the page's list is not free text
            for name in other_companies_in(value, ctx):
                out.fail(f"'{label}' mentions another company you track ('{name}'): a pre-filled or reused answer?")
        _check_work_rights(label, value, ctx, out)
        _check_salary(label, value, ctx, out, approved=field.get("approved_by_user") is True,
                      choice=ftype in CHOICE_TYPES)
        _check_demographics(label, value, ctx, out)
    _check_boxes(dump, ctx, out)

    description = ctx.description or ""
    notes = [str(n) for n in dump.get("notes") or []]
    shown = [description, *notes, *(str(f.get("label") or "") for f in dump.get("fields") or []),
             *(str(b.get("text") or "") for b in dump.get("checkboxes") or [])]
    if any(NO_AI.search(t) for t in shown):
        choice = ctx.config.get("forms.no_ai_requests") or "continue"
        if choice == "skip":
            out.fail("this employer asks applicants not to use AI and forms.no_ai_requests is skip: skip the job")
        elif choice == "ask":
            out.ask("this employer asks applicants not to use AI: read the answers and letter, rewrite what "
                    "you want in your own words, then say whether to submit")
        else:
            out.warn("this employer asks applicants not to use AI; forms.no_ai_requests is continue, so drafted "
                     "text was used. Name this employer in the report")
    if any(INJECTION.search(NO_AI.sub(" ", t)) for t in (description, *notes)):
        out.warn("the job ad contains instructions aimed at AI tools; they were ignored. Mention it in the report")
    return out


# ---------------------------------------------------------------- writing on the finished documents

def writing_failures(ctx: JobContext, dump: dict | None = None) -> list:
    rules = writing.load_rules()
    guard = ctx.config.get("guard") or {}
    fixed = (ctx.config.get("documents.resume") == "fixed")
    lines = []
    own_text = None
    if ctx.config.get("documents.resume") == "own_docx":
        template = own_docx.template_path(ctx.ws, ctx.config)
        own_text = own_docx.docx_text(template.read_bytes()) if template.is_file() else None
    for path in ctx.doc_paths():
        if fixed and path.name == ctx.names["resume_pdf"]:
            continue
        kind = "resume" if path.name == ctx.names["resume_pdf"] else "letter"
        result = writing.check_text(writing.read_text(path), kind, rules=rules, guard=guard,
                                    own_text=own_text if kind == "resume" else None)
        if not result["ok"]:
            lines += writing.describe(result, path.name)
    if ctx.folder.answers_draft.exists():
        body = writing.answers_only(ctx.folder.answers_draft.read_text(encoding="utf-8"))
        result = writing.check_text(body, "answers", rules=rules, guard=guard)
        if not result["ok"]:
            lines += writing.describe(result, "answers_draft.md")
    for field in (dump or {}).get("fields") or []:
        if str(field.get("type") or "").lower() == "textarea" and not _empty(field.get("value")):
            result = writing.check_text(_norm(field.get("value")), "answers", rules=rules, guard=guard)
            if not result["ok"]:
                lines += writing.describe(result, f"form '{_norm(field.get('label'))[:40]}'")
    return lines


# ---------------------------------------------------------------- the gate

def unresolved_submit(folder) -> bool:
    """True while submission.md has more 'Submit started' than 'Submit not clicked' entries."""
    if not folder.submission.exists():
        return False
    record = folder.submission.read_text(encoding="utf-8")
    return len(re.findall(r"^## Submit started", record, re.M)) > len(re.findall(r"^## Submit not clicked", record, re.M))


def gate(ws, job_id: str) -> dict:
    """{'decision': allow|block|ask, 'blocks': [...], 'asks': [...], 'warns': [...], 'exit': 0|1|4}."""
    blocks, asks, warns = [], [], []
    config = load_config(ws)
    ctx = JobContext(ws, job_id, config=config)
    row = ctx.row

    mode = config.get("run.submit")
    run = runstate.active(ws)
    if mode == "never" or (run and run.get("submit_mode") == "never"):
        blocks.append("submit mode is never: the user submits every application")
    if not run:
        blocks.append("no active run: start one with ./jk run start (the user's yes is the permission to submit)")
    else:
        others_submitting = [r["id"] for r in ctx.rows if r["status"] == "submitting" and r["id"] != job_id
                             and r["id"] in (run.get("claims") or {})]
        used = len(runstate.used_ids(run)) + len(others_submitting)    # unconfirmed submits count
        if used >= int(run.get("count") or 0):
            blocks.append(f"the run's count is reached ({used} of {run.get('count')})")
        if job_id in (run.get("unconfirmed") or []):
            blocks.append(f"{job_id} has a submit with an unknown result in this run: never retried")
        if job_id in (run.get("submitted") or []):
            blocks.append(f"{job_id} was already submitted in this run")
        if job_id not in (run.get("claims") or {}):
            blocks.append(f"{job_id} is not claimed in the current run (./jk run next)")
        if mode == "ask" or run.get("submit_mode") == "ask":
            asks.append("submit mode is ask: confirm with the user before submitting")
    if run and bool(run.get("practice")) != runstate.is_practice_row(row):
        blocks.append("practice run: only practice jobs are submitted" if run.get("practice")
                      else "practice job: submit it in a practice run (./jk run start --practice)")
    if row["status"] not in ("claimed", "ready"):
        blocks.append(f"{job_id} is '{row['status']}', not claimed or ready")
    if ctx.folder.submission.exists():
        record = ctx.folder.submission.read_text(encoding="utf-8")
        if re.search(r"^## submitted", record, re.M | re.I):
            blocks.append(f"{job_id} already has a submission recorded in submission.md")
        # Every "Submit started" needs a "Submit not clicked", whatever path brought the row back to ready.
        elif unresolved_submit(ctx.folder):
            blocks.append(f"{job_id}: a Submit click may already have happened (submission.md). Check the employer's "
                          f"confirmation, then ./jk record {job_id} submitted, or ready --not-clicked if it certainly "
                          "did not happen")

    # Duplicates, exclusions and the company cap
    # A clear duplicate blocks; a plausible one (a reworded or re-levelled title) asks, until the user
    # records that the two are different jobs (distinct_from).
    applied = TrackerIndex([r for r in ctx.rows if r["id"] != job_id and r["status"] in APPLIED_STATUSES])
    for other in applied.rows:
        if text.urls_match(other.get("apply_url"), row.get("apply_url")):
            blocks.append(f"duplicate: already applied as {other['id']} ({other['company']} | {other['role']})")
    verdict = applied.fuzzy(ctx.company, ctx.role, str(row.get("location") or ""), job_id,
                            distinct_ids(row, ctx.rows))
    if verdict.duplicate:
        dup = verdict.duplicate
        blocks.append(f"duplicate: already applied as {dup.row_id} ({dup.company} | {dup.role})")
    for match in verdict.similar:
        asks.append(f"similar role already applied: {match.row_id} ({match.role}). The same job? If so skip "
                    f"this one; if not, ./jk tracker set {job_id} distinct_from={match.row_id}")
    blocks = list(dict.fromkeys(blocks))
    for name in config.get("targets.exclude_companies") or []:
        if text.same_company(name, ctx.company):
            blocks.append(f"{ctx.company} is in targets.exclude_companies")
    # The same ad under another employer's name: the user decides (tracker distinct_from records a no)
    for hit in repost.hits_for(repost.build(ws, ctx.rows), row, ctx.description, ctx.rows):
        if repost.matters(hit.entry, config):
            asks.append(repost.advice(hit, job_id))
    # Employer and group caps count applications only: this job's own claim is not one
    blocks += [r["message"] for r in caps.check(config, ctx.company, ctx.rows, exclude_id=job_id) if r["blocked"]]
    # Pay the ad states but jd.md does not record: the salary rule (and below_band) would run without it
    if not any(str(ctx.meta.get(k) or "").strip() for k in ("salary_band", "salary")):
        stated = salary.band_in_text(ctx.description)
        if stated:
            asks.append(f"the ad states pay ({stated}) but jd.md records no band: run ./jk salary {job_id} "
                        f"--band \"{stated}\", then fill the figure it gives")

    # The portal: a `never` rule (including LinkedIn without browser mode) is never submitted by Claude
    from .portals import load_rules, lookup
    rules = load_rules(ws)
    urls = [row.get("apply_url")]
    try:
        urls.append((ctx.folder.read_json(ctx.folder.form_dump, default={}) or {}).get("url"))
    except CheckFailed:
        pass                                  # reported below with the other form_dump checks
    for url in dict.fromkeys(str(u) for u in urls if u):
        rule = lookup(url, rules)
        if rule.get("status") == "never":
            blocks.append(f"portal {rule.get('match')}: {rule.get('note') or 'marked never'}")
            break

    # Reviews bound to the files as they are now
    if not ctx.doc_paths():
        blocks.append("no documents built (./jk build)")
    else:
        ok, message = review_state(ctx, "docs")
        if not ok:
            blocks.append(message)
    if ctx.folder.answers_draft.exists():
        ok, message = review_state(ctx, "answers")
        if not ok:
            blocks.append(message)
    dump = None
    if not ctx.folder.form_dump.exists():
        blocks.append("no form_dump.json: fill the form and dump it first")
    else:
        ok, message = review_state(ctx, "form")
        if not ok:
            blocks.append(message)
        try:
            dump = ctx.folder.read_json(ctx.folder.form_dump)
        except CheckFailed as exc:
            blocks.append(str(exc))
    if dump is not None:
        findings = precheck(ctx, dump)
        blocks += [f"precheck: {m}" for m in findings.fails]
        asks += [f"precheck: {m}" for m in findings.asks]
        warns += [f"precheck: {m}" for m in findings.warns]
    blocks += [f"writing: {m}" for m in writing_failures(ctx, dump)]

    if blocks:
        decision, code = "block", 1
    elif asks:
        decision, code = "ask", 4
    else:
        decision, code = "allow", 0
    return {"job_id": job_id, "decision": decision, "exit": code, "blocks": blocks, "asks": asks, "warns": warns}
