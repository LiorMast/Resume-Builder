"""AI help with form questions the bank didn't answer: which bank field fits (by meaning, any language), which option
a bank value stands for, and drafts for the rest from verified facts.

Privacy: the AI sees questions, the bank's keys and labels, non-sensitive values (to pick an option), verified facts
and the job's title, company and (for long answers only) posting. Never sensitive values, and never the profile's
name, email, phone or links: every text passes through strip_contacts. Everything the AI fills in is new (`known`
False), so the application stops for review.
"""
from __future__ import annotations

import copy
import json

from backend.apply.answers import CHOICES, match_option
from backend.apply.bank import value_of
from backend.apply.timing import step
from tools.llm import call_json, client_model, strip_contacts, verified_facts_sheet

NOT_SET_UP = "The AI provider is not set up, so new questions were left for you."


def _schema(key: str, value: str) -> dict:
    return {"type": "object", "additionalProperties": False, "required": [key], "properties": {key: {
        "type": "array", "items": {"type": "object", "additionalProperties": False, "required": ["qid", value],
                                   "properties": {"qid": {"type": "string"}, value: {"type": "string"}}}}}}


_MAP_SYSTEM = """You match the questions of a job application form to the fields of a person's answer bank.
For each question return the key of the bank field whose value answers that question as asked, or "none" when no
field does. Match by meaning, in any language (questions are often in Hebrew). Do not stretch: a field about one
thing does not answer a question about another."""

_PICK_SYSTEM = """For each job application question, choose the option that says the same as the person's answer.
Return the option exactly as written, or "" when no option fits."""

_DRAFT_SYSTEM = """You fill in job application questions for a candidate, in the first person and in the language of
the question. Everything you say about the candidate comes from the VERIFIED FACTS: never invent employers, dates,
degrees, numbers or skills. Short questions: one sentence, or just the number or word asked for. Long questions (kind
long_text), such as why this company or this role: at most 120 words, specific to the job; what draws the candidate
comes from the JOB POSTING (what the company does, what the role needs), tied to what the VERIFIED FACTS show they
have done. For a question with options, return one option exactly as written.
When the facts do not support an answer about the candidate, return an empty string."""


def _call(client, what: str, count: int, system: str, user: str, key: str, value: str) -> dict[str, str]:
    with step(what, f"{count} question{'' if count == 1 else 's'}, {client_model(client)}"):
        reply, _usage = call_json(client, system=system, user=user, schema=_schema(key, value), max_tokens=4000)
    return {item["qid"]: item[value] for item in reply.get(key) or [] if isinstance(item, dict) and "qid" in item}


def _lines(items: list[dict]) -> str:
    return "\n".join(json.dumps(i, ensure_ascii=False) for i in items)


def _choice(question: dict) -> bool:
    return question.get("kind") in CHOICES and bool(question.get("options"))


def _take_field(answer: dict, question: dict, field: dict, profile: dict) -> None:
    """Fill an answer from a field the AI matched (an option for choices; empty when none fits)."""
    answer["field"] = field["key"]
    if question.get("kind") == "file":
        if field["key"] == "resume":
            answer.update(value="{{resume}}", source="ai_mapped")
        return
    value = value_of(field, profile)
    if value and _choice(question):
        value = match_option(value, question["options"]) or ""
    if value:
        answer.update(value=value, source="ai_mapped")


def complete(client, questions: list[dict], answers: list[dict], fields: list[dict], profile: dict,
             job: dict) -> tuple[list[dict], str]:
    """The answers with what the AI could add, and a message for the user ('' when all went well)."""
    qs = {q["id"]: q for q in questions}
    by_key = {f["key"]: f for f in fields}
    answers = copy.deepcopy(answers)

    def unmatched():
        return [a for a in answers if a["source"] == "missing" and not a["field"]]

    def to_pick():
        return [a for a in answers if a["source"] == "missing" and a["field"] in by_key and _choice(qs[a["qid"]])
                and not by_key[a["field"]].get("sensitive") and value_of(by_key[a["field"]], profile)]

    def to_draft():
        return [a for a in answers if a["source"] == "missing" and qs[a["qid"]].get("kind") != "file"
                and (not a["field"] or a["field"] == "cover_letter")]

    if not (unmatched() or to_pick() or to_draft()):
        return answers, ""
    if client is None:
        return answers, NOT_SET_UP
    before = copy.deepcopy(answers)
    try:
        if todo := unmatched():
            bank_lines = _lines([{"key": f["key"], "label": f["label"], "kind": f["kind"]} for f in fields])
            question_lines = _lines([{"qid": a["qid"], "label": qs[a["qid"]]["label"], "kind": qs[a["qid"]]["kind"],
                                      "options": qs[a["qid"]].get("options") or []} for a in todo])
            matches = _call(client, "AI match", len(todo), _MAP_SYSTEM,
                            f"BANK FIELDS:\n{bank_lines}\n\nQUESTIONS:\n{question_lines}", "matches", "field")
            for a in todo:
                if matches.get(a["qid"]) in by_key:
                    _take_field(a, qs[a["qid"]], by_key[matches[a["qid"]]], profile)
        before = copy.deepcopy(answers)
        if todo := to_pick():
            items = [{"qid": a["qid"], "label": qs[a["qid"]]["label"], "answer": value_of(by_key[a["field"]], profile),
                      "options": qs[a["qid"]]["options"]} for a in todo]
            picks = _call(client, "AI pick", len(todo), _PICK_SYSTEM, f"QUESTIONS:\n{_lines(items)}", "picks", "option")
            for a in todo:
                if picks.get(a["qid"]) in qs[a["qid"]]["options"]:
                    a.update(value=picks[a["qid"]], source="ai_option")
        before = copy.deepcopy(answers)
        if todo := to_draft():
            drafts = [qs[a["qid"]] for a in todo]
            items = [{"qid": d["id"], "label": d["label"], "kind": d["kind"], "options": d.get("options") or []}
                     for d in drafts]
            parts = [f"QUESTIONS:\n{_lines(items)}", f"JOB: {job.get('title', '')} at {job.get('company', '')}",
                     f"VERIFIED FACTS:\n{strip_contacts(profile, verified_facts_sheet(profile))}"]
            if any(d["kind"] == "long_text" for d in drafts):
                parts.append(f"JOB POSTING:\n{strip_contacts(profile, job.get('posting', ''))}")
            written = _call(client, "AI draft", len(todo), _DRAFT_SYSTEM, "\n\n".join(parts), "answers", "value")
            for a in todo:
                q, value = qs[a["qid"]], (written.get(a["qid"]) or "").strip()
                if value and (not _choice(q) or value in q["options"]):
                    a.update(value=value, source="ai_drafted")
    except Exception as e:  # network, quota, a malformed reply: keep what we had, tell the user
        return before, f"The AI could not help with new questions: {e}"
    return answers, ""
