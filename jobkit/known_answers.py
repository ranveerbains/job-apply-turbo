"""Which application-form questions the workspace can already answer.

Used before a form with a short session is opened (`./jk questions ID --missing`): every
question the user must answer is asked first, so the signed-in form is filled in one pass
and never waits on the user while its session runs out.

A question counts as answered when it is
- a profile field the form-filler fills from config.yaml, resume.yaml or facts.md
  (name, contact, links, documents, work rights, salary, availability, demographics, source),
- a consent box, which follows the `forms` settings and the fixed rules,
- free text the doc-writer drafts into answers_draft.md, or
- matched by a `patterns` phrase of a saved answer in answers.yaml.
"""

import re

from .config import load_yaml
from .text import normalize

# (category, pattern on the normalised label). Order matters only for the category shown.
PROFILE = [
    ("consent", r"\b(privacy|consent|acknowledg\w*|terms|agree\w*|i certify|certify that|i confirm|declaration|i declare|true and (complete|correct)|"
                r"accurate|marketing|talent (pool|community)|newsletter|keep me|contact me about)\b"),
    ("demographics", r"\b(gender|sex|race|racial|ethnic\w*|veteran|disabilit\w*|hispanic|latin[oax]|"
                     r"sexual orientation|pronouns?|transgender|caste|religio\w*)\b"),
    ("documents", r"\b(resume|cv|curriculum vitae|cover letter|covering letter|attach\w*|upload\w*|"
                  r"supporting documents?|transcript)\b"),
    ("contact", r"\b(name|e ?mail|phone|mobile|telephone|address|street|city|town|post ?code|zip|"
                r"country|state|province|region|county|location)\b"),
    ("links", r"\b(linkedin|github|portfolio|website|web site|url|homepage|personal site)\b"),
    ("work_rights", r"\b(authori[sz]\w*|right to work|work permit|sponsor\w*|visa|citizen\w*|"
                    r"eligib\w* to work|legally (able|entitled))\b"),
    ("salary", r"\b(salary|compensation|pay|remuneration|wages?|day rate|hourly rate|package)\b"),
    ("availability", r"\b(notice|start date|available|availability|when can you start|relocat\w*|remote|hybrid|"
                     r"office|on site|onsite|travel\w*|shifts?|weekends?|nights?)\b"),
    ("source", r"\b(hear about|how did you (find|learn|hear)|referr\w*|referred|source)\b"),
    ("history", r"\b(employer|current company|job title|current title|education|school|universit\w*|college|"
                r"degree|major|graduat\w*|gpa|grade|qualification\w*|years of experience|work experience|"
                r"languages?)\b"),
]
_PROFILE = [(kind, re.compile(pattern)) for kind, pattern in PROFILE]
FREE_TEXT_LENGTH = 200     # a text field allowing more than this is written, not looked up
SHORT_LABEL_WORDS = 6      # contact words ("name", "state") count only in a short label such as "State / Province"


def saved_patterns(ws) -> list:
    """(answer id, normalised pattern) for every saved question answer in answers.yaml."""
    data = load_yaml(ws.answers, default={}) or {}
    out = []
    for item in data.get("questions") or []:
        if not isinstance(item, dict) or item.get("answer") in (None, ""):
            continue
        for pattern in item.get("patterns") or []:
            key = normalize(pattern)
            if key:
                out.append((str(item.get("id") or pattern), key))
    return out


def drafted_labels(folder) -> set:
    """Normalised '## Q:' labels already drafted in a job's answers_draft.md."""
    if folder is None or not folder.answers_draft.exists():
        return set()
    text = folder.answers_draft.read_text(encoding="utf-8")
    return {normalize(m) for m in re.findall(r"^## Q:\s*(.+)$", text, re.M)}


def classify(question: dict, patterns: list, drafted: set = frozenset()) -> dict:
    """{'state': 'known'|'drafted'|'missing', 'how': '...'} for one form_questions.json entry."""
    label = normalize(question.get("label"))
    for answer_id, pattern in patterns:
        if pattern in label:
            return {"state": "known", "how": f"answers.yaml {answer_id}"}
    kind = str(question.get("type") or "text")
    long_text = kind == "textarea" or (kind == "text" and (question.get("max_length") or 0) > FREE_TEXT_LENGTH)
    if kind == "file":
        return {"state": "known", "how": "documents"}
    for category, regex in _PROFILE:
        if regex.search(label):
            if category == "contact" and len(label.split()) > SHORT_LABEL_WORDS:
                continue                   # "State your reason for leaving", "Name of your manager"
            if long_text and category not in ("consent", "documents"):
                break                      # "Describe your work experience" is an essay, not a field
            return {"state": "known", "how": category}
    if long_text:
        return {"state": "drafted", "how": "answers_draft.md" if label in drafted else "doc-writer drafts it"}
    return {"state": "missing", "how": ""}


def missing_report(questions: list, patterns: list, drafted: set = frozenset()) -> dict:
    """Split questions into known, drafted, missing (required) and optional_unknown."""
    out = {"known": [], "drafted": [], "missing": [], "optional_unknown": []}
    for q in questions:
        if not str(q.get("label") or "").strip():
            continue
        verdict = classify(q, patterns, drafted)
        item = {"label": q.get("label"), "type": q.get("type", "text"), "required": bool(q.get("required")),
                "options": q.get("options") or [], "how": verdict["how"]}
        if verdict["state"] == "missing":
            out["missing" if item["required"] else "optional_unknown"].append(item)
        else:
            out[verdict["state"]].append(item)
    return out
