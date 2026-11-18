"""Final part status from an LLM verdict, the profile's fact statuses and skill tiers, guards and overrides."""
from __future__ import annotations

import re

SEVERITY = {"unreviewed": -1, "verified": 0, "unconfirmed": 1, "embellished": 2, "unsupported": 3, "incorrect": 4}
PROBLEM_STATUS = {"overstated": "embellished", "no_basis": "unsupported", "contradicts": "incorrect"}


def _fact_status(profile: dict) -> dict[str, str]:
    return {f["id"]: f["status"] for key in ("work", "military", "education", "certificates", "projects")
            for e in profile.get(key, []) for f in e.get("facts", [])}


def _tiers(profile: dict) -> dict[str, str]:
    return {s["name"]: s["tier"] for s in profile.get("skillInventory", [])}


def slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.casefold()).strip("-")


def compute_status(row, verdict, profile: dict, guards: list[dict], overrides: dict) -> tuple[str, str, list[str], str]:
    facts = list(verdict.facts) if verdict else []
    claim_group = ""
    if verdict:
        claim_group = facts[0] if facts else (f"{row.entity or 'gen'}:{slug(verdict.claim)}" if verdict.claim else "")
    if row.part_id in overrides:
        o = overrides[row.part_id]
        return o["status"], o.get("note", "manual override"), list(o.get("profile_facts", facts)), claim_group
    if verdict is None:
        status, note = "unreviewed", "no cached LLM verdict yet"
    elif verdict.problem != "none":
        status, note = PROBLEM_STATUS[verdict.problem], verdict.note
    else:
        fact_status, tiers = _fact_status(profile), _tiers(profile)
        unconfirmed_facts = [f for f in facts if fact_status.get(f) == "unconfirmed"]
        keywords = sorted(set(row.keywords) | set(verdict.keywords))
        unconfirmed_skills = [k for k in keywords if tiers.get(k) in ("listed", "rare")]
        rejected_skills = [k for k in keywords if tiers.get(k) == "rejected"]
        reasons = []
        if unconfirmed_facts:
            reasons.append("relies on unconfirmed facts: " + ", ".join(unconfirmed_facts))
        if unconfirmed_skills:
            reasons.append("mentions unconfirmed skills: " + ", ".join(unconfirmed_skills))
        status, note = ("unconfirmed", "; ".join(reasons)) if reasons else ("verified", "")
        if rejected_skills:
            status, note = "unsupported", "names skills Lior has not used: " + ", ".join(rejected_skills)
    text = f"{row.label}: {row.text}" if row.label else row.text
    for g in guards:
        if (g.get("sections") and row.section not in g["sections"]) or (g.get("entity") and row.entity != g["entity"]):
            continue
        if re.search(g["regex"], text) and SEVERITY[g["status"]] > SEVERITY[status]:
            status, note = g["status"], g["note"]
    return status, note, facts, claim_group
