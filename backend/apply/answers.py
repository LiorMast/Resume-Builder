"""Answers to a form's questions from the field bank, without AI.

For each question, in order: a past question with the same wording and options, the control's standard name
(Greenhouse, Ashby, Lever), the label equal to a field's label or alias, then a guess by shared words. Only a
confirmed field matched by one of the first three is *known*: Automatic mode submits known answers without asking.
A box opting in to marketing is never ticked.
"""
from __future__ import annotations

import re

from backend.apply.bank import value_of
from backend.apply.model import normalize

__all__ = ["GUESS_THRESHOLD", "STANDARD_NAMES", "match_option", "normalize", "resolve", "unknown"]

STANDARD_NAMES = {
    "first_name": "first_name", "last_name": "last_name", "preferred_name": "preferred_name", "email": "email",
    "phone": "phone", "resume": "resume", "cover_letter_text": "cover_letter", "location": "city",
    "_systemfield_name": "full_name", "_systemfield_email": "email", "_systemfield_phone": "phone",
    "_systemfield_resume": "resume", "_systemfield_location": "city",
    "name": "full_name", "org": "current_company", "urls[LinkedIn]": "linkedin", "urls[GitHub]": "github",
    "urls[Portfolio]": "website", "urls[Other]": "website",
    "firstName": "first_name", "lastName": "last_name", "cv": "resume", "websiteUrl": "website",  # Comeet
    "confirm-email-input": "email",  # SmartRecruiters (its controls' ids)
    "legalName--firstName": "first_name", "legalName--lastName": "last_name", "phoneNumber": "phone",  # Workday
    "linkedInAccount": "linkedin", "source": "how_heard", "attachments": "resume", "gender": "gender",
    "ethnicity": "race", "veteranStatus": "veteran", "disabilityStatus": "disability",
}
# a box opting in to newsletters, marketing or job alerts: unticked (a site's own tick too), and not a question to ask
MARKETING = re.compile(r"newsletter|marketing|promotion|career opportunities|future (job )?opportunities"
                       r"|talent (pool|community)|דיוור|שיווק|פרסומ|ניוזלטר", re.I)
# a box agreeing to the privacy policy, in any wording, is a guess at the privacy consent (Elbit's Submit waits for it)
PRIVACY = re.compile(r"privacy|פרטיות", re.I)
GUESS_THRESHOLD = 0.6  # share of words in common (Jaccard), with at least two words shared

YES = {"yes", "y", "true", "כן", "agree", "i agree", "i accept", "i consent", "מסכים", "מסכימה", "אני מסכים",
       "אני מסכימה", "אני מאשר", "אני מאשרת"}  # consent dropdowns offer "I agree" where the bank says Yes
NO = {"no", "n", "false", "לא"}
DECLINE = ("decline", "prefer not", "don t wish", "dont wish", "do not wish", "don t want", "do not want",
           "not to answer", "not to disclose")
CHOICES = ("choice", "multi_choice", "yes_no")


def _only(options: list[str]) -> str | None:
    return options[0] if len(options) == 1 else None


def match_option(value: str, options: list[str]) -> str | None:
    """The option a bank value stands for: the same text, the only yes (or no) among the options, or any "decline to
    answer" wording. Two options that both say yes ("Yes, I am a citizen", "Yes, I have a permit") match neither."""
    v = normalize(value)
    for o in options:
        if normalize(o) == v:
            return o
    family = YES if v in YES else NO if v in NO else None
    if family:
        said = {o: normalize(o).split() for o in options}
        whole = [o for o, words in said.items() if " ".join(words) in family]
        first = [o for o, words in said.items() if words and len(words[0]) > 1 and words[0] in family]
        return _only(whole) if whole else _only(first)
    if any(d in v for d in DECLINE):
        for o in options:
            if any(d in normalize(o) for d in DECLINE):
                return o
    return None


def national_number(value: str, country: str) -> str:
    """A phone number's digits, without the country code the form holds beside it (+972 52… with "Israel (+972)" → 52…)."""
    digits, code = re.sub(r"\D", "", value), re.search(r"\(\+(\d+)\)", country)
    return digits.removeprefix(code.group(1)) if code and value.strip().startswith("+") else digits


def israeli_number(value: str) -> str:
    """A phone number's digits as dialled in Israel (+972 52… → 052…); another country's number keeps its code."""
    return re.sub(r"\D", "", re.sub(r"^\s*\+972[\s()-]*0?", "0", value))


def _wordings(field: dict) -> list[str]:
    return [normalize(field["label"]), *(normalize(a) for a in field["aliases"])]


def _guess_score(label: str, wording: str) -> float:
    a, b = set(label.split()), set(wording.split())
    if len(b) >= 2 and f" {wording} " in f" {label} ":  # the whole wording appears in the label
        return 1.0
    shared = a & b
    return len(shared) / len(a | b) if len(shared) >= 2 else 0.0


def _match(question: dict, fields: list[dict]) -> tuple[dict | None, str, object]:
    """(field, how, past value): how is "past", "standard", "exact", "guess" or ""."""
    label = normalize(question.get("label", ""))
    options = [normalize(o) for o in question.get("options") or []]
    for f in fields:
        for past in f.get("questions") or []:
            if past["text"] == label and past["options"] == options:
                return f, "past", past["value"]
    by_key = {f["key"]: f for f in fields}
    standard = by_key.get(STANDARD_NAMES.get(question.get("name", ""), ""))
    if standard:
        return standard, "standard", None
    for f in fields:
        if label and label in _wordings(f):
            return f, "exact", None
    if question.get("kind") == "checkbox" and PRIVACY.search(label) and "privacy_consent" in by_key:
        return by_key["privacy_consent"], "guess", None
    best, score = None, 0.0
    for f in fields:
        s = max((_guess_score(label, w) for w in _wordings(f) if w), default=0.0)
        if s > score:
            best, score = f, s
    return (best, "guess", None) if score >= GUESS_THRESHOLD else (None, "", None)


def _empty(question: dict, field: str) -> dict:
    return {"qid": question["id"], "value": "", "field": field, "source": "missing" if question.get("required")
            else "blank", "known": False, "save": ""}


def _value_for(question: dict, value: str, how: str):
    """The bank value as this question takes it (an option for choices), or None when no option fits."""
    kind, options = question.get("kind"), question.get("options") or []
    if kind == "checkbox":
        return "Yes" if normalize(value) in YES else "No"
    if kind in CHOICES and options:
        if kind == "multi_choice" and not isinstance(value, list):
            value = [v for v in str(value).split(",") if v.strip()]
        if isinstance(value, list):
            picked = [match_option(v, options) for v in value]
            return picked if picked and all(picked) else None
        return value if how == "past" and value in options else match_option(value, options)
    return value


def _matches(questions: list[dict], fields: list[dict]) -> list[tuple[dict | None, str, object]]:
    """Each question's match; a form that asks for the last name on its own means the first name by "Name"."""
    matches = [_match(q, fields) for q in questions]
    first = next((f for f in fields if f["key"] == "first_name"), None)
    if first and any(f and f["key"] == "last_name" for f, _, _ in matches):
        matches = [(first, how, None) if f and f["key"] == "full_name" and how != "past" else (f, how, past)
                   for f, how, past in matches]
    return matches


def resolve(questions: list[dict], fields: list[dict], profile: dict) -> list[dict]:
    """One answer per question, in order (see the module docstring for the matching order)."""
    out = []
    for q, (field, how, past) in zip(questions, _matches(questions, fields)):
        if q.get("kind") == "checkbox" and MARKETING.search(q.get("label", "")):
            out.append({"qid": q["id"], "value": "No", "field": "", "source": "blank", "known": True, "save": ""})
            continue
        if field is None:
            out.append(_empty(q, ""))
            continue
        if q.get("kind") == "file" or field["kind"] == "file":
            if q.get("kind") == "file" and field["key"] == "resume":
                out.append({"qid": q["id"], "value": "{{resume}}", "field": "resume", "source": "file",
                            "known": how != "guess", "save": ""})
            else:
                out.append(_empty(q, field["key"]))
            continue
        raw = past if how == "past" else value_of(field, profile)
        value = _value_for(q, raw, how) if raw else None
        if not value:
            out.append(_empty(q, field["key"]))
            continue
        source = "guessed" if how == "guess" else "profile" if field["source"].startswith("profile:") else "bank"
        out.append({"qid": q["id"], "value": value, "field": field["key"], "source": source,
                    "known": bool(field.get("confirmed")) and how != "guess", "save": ""})
    return out


def unknown(answers: list[dict]) -> list[dict]:
    """Answers the user hasn't approved before (new or missing); optional questions left blank don't count."""
    return [a for a in answers if not a["known"] and a["source"] != "blank"]
