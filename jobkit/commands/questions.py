"""jk questions ID|URL: list an application form's questions without a browser.

Greenhouse: the public job board API with ?questions=true.
Ashby: the public job posting GraphQL endpoint its own job pages use.
Lever: the public apply page, parsed as HTML (Lever has no public questions API).
Anything else exits 4: read the form in the browser.
"""

from __future__ import annotations

import html
import re
from html.parser import HTMLParser
from urllib.parse import parse_qs, urlsplit

from .. import net
from ..cli import emit
from ..errors import EXIT_HUMAN, EXIT_OK, SourceError
from ..safety import JobContext

GREENHOUSE_TYPES = {"input_text": "text", "textarea": "textarea", "input_file": "file",
                    "multi_value_single_select": "select", "multi_value_multi_select": "multiselect",
                    "input_hidden": None}
ASHBY_TYPES = {"String": "text", "Email": "text", "Phone": "text", "Number": "text", "Date": "text",
               "Location": "text", "SocialLink": "text", "LongText": "textarea", "File": "file",
               "ValueSelect": "select", "MultiValueSelect": "multiselect", "Boolean": "boolean"}
ASHBY_QUERY = """query ApiJobPosting($organizationHostedJobsPageName: String!, $jobPostingId: String!) {
  jobPosting(organizationHostedJobsPageName: $organizationHostedJobsPageName, jobPostingId: $jobPostingId) {
    title
    applicationForm { sections { title fieldEntries { ... on FormFieldEntry { isRequired field } } } }
  }
}"""


def _clean(value) -> str:
    return " ".join(html.unescape(re.sub(r"<[^>]+>", " ", str(value or ""))).split())


def greenhouse_ids(url: str):
    parts = urlsplit(url)
    host = (parts.hostname or "").lower()
    query = parse_qs(parts.query)
    if "greenhouse.io" in host:
        if query.get("for") and query.get("token"):
            return query["for"][0], query["token"][0]
        match = re.search(r"^/([\w-]+)/jobs/(\d+)", parts.path)
        if match:
            return match.group(1), match.group(2)
    return None


def greenhouse(url: str):
    ids = greenhouse_ids(url)
    if not ids:
        return None
    board, job_id = ids
    data = net.get_json(f"https://boards-api.greenhouse.io/v1/boards/{board}/jobs/{job_id}?questions=true")
    if not isinstance(data, dict) or "questions" not in data:
        return None
    groups = [data.get("questions") or []]
    groups += [c.get("questions") or [] for c in data.get("compliance") or []]
    groups.append((data.get("demographic_questions") or {}).get("questions") or [])
    out = []
    for group in groups:
        for q in group:
            fields = q.get("fields") or [q]
            kinds = [GREENHOUSE_TYPES.get(f.get("type"), "text") for f in fields]
            kinds = [k for k in kinds if k]
            if not kinds:
                continue
            kind = "file" if "file" in kinds else kinds[0]
            options = [_clean(o.get("label")) for f in fields for o in (f.get("values") or f.get("answer_options") or [])]
            out.append({"label": _clean(q.get("label") or q.get("description")), "type": kind,
                        "required": bool(q.get("required")), "options": options, "max_length": None})
    return {"ats": "greenhouse", "title": data.get("title", ""), "questions": out}


def ashby(url: str):
    match = re.search(r"jobs\.ashbyhq\.com/([^/?#]+)/([0-9a-f-]{36})", url)
    if not match:
        return None
    payload = {"operationName": "ApiJobPosting", "query": ASHBY_QUERY,
               "variables": {"organizationHostedJobsPageName": match.group(1), "jobPostingId": match.group(2)}}
    data = net.post_json("https://jobs.ashbyhq.com/api/non-user-graphql?op=ApiJobPosting", payload)
    posting = ((data or {}).get("data") or {}).get("jobPosting")
    if not posting:
        return None
    out = []
    for section in (posting.get("applicationForm") or {}).get("sections") or []:
        for entry in section.get("fieldEntries") or []:
            field = entry.get("field") or {}
            kind = ASHBY_TYPES.get(field.get("type"), "text")
            options = [_clean(o.get("label")) for o in field.get("selectableValues") or []]
            out.append({"label": _clean(field.get("title")), "type": kind, "required": bool(entry.get("isRequired")),
                        "options": options, "max_length": None})
    return {"ats": "ashby", "title": posting.get("title", ""), "questions": out}


class _LeverForm(HTMLParser):
    """Collects Lever's application questions: each sits in an <li class="application-question">."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.questions, self.current, self.in_label, self.in_option = [], None, False, False

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        classes = (a.get("class") or "").split()
        if tag == "li" and "application-question" in classes:
            self.current = {"label": "", "type": "text", "required": False, "options": [], "max_length": None}
            self.questions.append(self.current)
        if self.current is None:
            return
        if "application-label" in classes:
            self.in_label = True
        if tag == "textarea":
            self.current["type"] = "textarea"
        elif tag == "select":
            self.current["type"] = "select"
        elif tag == "input":
            kind = (a.get("type") or "text").lower()
            if kind == "file":
                self.current["type"] = "file"
            elif kind in ("radio", "checkbox"):
                self.current["type"] = "select" if kind == "radio" else "multiselect"
                if a.get("value"):
                    self.current["options"].append(a["value"])
            if a.get("maxlength", "").isdigit():
                self.current["max_length"] = int(a["maxlength"])
        if tag in ("input", "textarea", "select") and "required" in a:
            self.current["required"] = True
        if tag == "option":
            self.in_option = True
        if tag == "span" and "required" in classes:
            self.current["required"] = True

    def handle_endtag(self, tag):
        if tag == "div":
            self.in_label = False
        if tag == "option":
            self.in_option = False

    def handle_data(self, data):
        if self.current is None:
            return
        if self.in_label:
            self.current["label"] += data
        elif self.in_option and data.strip() and data.strip().lower() not in ("select...", "select"):
            self.current["options"].append(data.strip())


def lever(url: str):
    match = re.search(r"jobs\.(?:eu\.)?lever\.co/([^/?#]+)/([0-9a-f-]{36})", url)
    if not match:
        return None
    host = "jobs.eu.lever.co" if "jobs.eu.lever.co" in url else "jobs.lever.co"
    page = net.get_text(f"https://{host}/{match.group(1)}/{match.group(2)}/apply")
    parser = _LeverForm()
    parser.feed(page)
    questions = []
    for q in parser.questions:
        q["label"] = " ".join(q["label"].replace("✱", "").split())
        if q["label"]:
            questions.append(q)
    if not questions:
        return None
    return {"ats": "lever", "title": "", "questions": questions}


def fetch(url: str):
    for reader in (greenhouse, ashby, lever):
        try:
            result = reader(url)
        except SourceError:
            result = None
        if result:
            result["url"] = url
            return result
    return None


def run(args, ws) -> int:
    target, ctx = args.target, None
    if re.fullmatch(r"J\d+", target):
        ctx = JobContext(ws, target)
        target = str(ctx.row.get("apply_url") or ctx.meta.get("apply_url") or "")
    result = fetch(target) if target else None
    if not result:
        emit(args, {"url": target, "supported": False},
             "this form's questions cannot be read without a browser: open it in Chrome")
        return EXIT_HUMAN
    record = {"url": result["url"], "ats": result["ats"], "questions": result["questions"]}
    if ctx:
        ctx.folder.write_json(ctx.folder.form_questions, record)
    lines = [f"{'REQ' if q['required'] else 'opt'}  {q['label']} | {q['type']}"
             + (f" | {'; '.join(q['options'])[:160]}" if q["options"] else "") for q in record["questions"]]
    emit(args, record, "\n".join(lines))
    return EXIT_OK


def register(subparsers, common):
    parser = subparsers.add_parser("questions", parents=[common], help="list a form's questions without a browser")
    parser.add_argument("target", metavar="ID|URL")
    parser.set_defaults(func=run)
