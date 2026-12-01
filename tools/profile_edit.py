"""Profile helpers for the editor: blank entries, entry titles, validation and the checks before saving."""
from __future__ import annotations

import datetime as dt
import json

REQUIRED_SECTIONS = ("meta", "basics", "work", "military", "education", "certificates", "projects", "skills",
                     "skillInventory", "softSkills", "assessments", "languages", "targetTracks")
ENTITY_SECTIONS = ("work", "military", "education", "certificates", "projects")
FACT_STATUSES = ("verified", "unconfirmed")
SKILL_TIERS = ("evidenced", "listed", "rare", "rejected")


def blank_like(value):
    """An empty value with the same shape, used as the template for a new entry."""
    if isinstance(value, dict):
        return {k: blank_like(v) for k, v in value.items()}
    if isinstance(value, list):
        return []
    if isinstance(value, bool):
        return False
    if isinstance(value, (int, float)):
        return type(value)(0)
    return "" if isinstance(value, str) else None


def entry_title(entry: dict, fallback: str) -> str:
    for k in ("name", "position", "institution", "unit", "language", "id"):
        if isinstance(entry.get(k), str) and entry[k].strip():
            return entry[k]
    return fallback


def validate_profile(profile) -> list[str]:
    """Problems that would break the generator or the build. An empty list means the profile can be saved."""
    if not isinstance(profile, dict):
        return ["The profile must be a JSON object."]
    errs = [f"Missing section '{k}'." for k in REQUIRED_SECTIONS if k not in profile]
    basics = profile.get("basics")
    if not isinstance(basics, dict) or not str(basics.get("name", "")).strip():
        errs.append("basics.name is empty.")
    ids: set[str] = set()
    fact_ids: set[str] = set()
    for sec in ENTITY_SECTIONS:
        entries = profile.get(sec, [])
        if not isinstance(entries, list):
            errs.append(f"'{sec}' must be a list.")
            continue
        for i, e in enumerate(entries):
            where = f"{sec}[{i}]"
            if not isinstance(e, dict):
                errs.append(f"{where} must be an object.")
                continue
            eid = str(e.get("id", "")).strip()
            if not eid:
                errs.append(f"{where} has no id.")
            elif eid in ids:
                errs.append(f"Duplicate entry id '{eid}'.")
            ids.add(eid)
            for f in e.get("facts", []):
                fid = str(f.get("id", "")).strip() if isinstance(f, dict) else ""
                if not fid:
                    errs.append(f"A fact in {eid or where} has no id.")
                    continue
                if eid and not fid.startswith(eid + "."):
                    errs.append(f"Fact id '{fid}' must start with '{eid}.'.")
                if fid in fact_ids:
                    errs.append(f"Duplicate fact id '{fid}'.")
                fact_ids.add(fid)
                if not str(f.get("text", "")).strip():
                    errs.append(f"Fact '{fid}' has no text.")
                if f.get("status") not in FACT_STATUSES:
                    errs.append(f"Fact '{fid}' status must be one of {', '.join(FACT_STATUSES)}.")
    names: set[str] = set()
    for s in profile.get("skillInventory", []) if isinstance(profile.get("skillInventory"), list) else []:
        name = str(s.get("name", "")).strip() if isinstance(s, dict) else ""
        if not name:
            errs.append("A skillInventory row has no name.")
            continue
        if name in names:
            errs.append(f"Duplicate skill '{name}' in skillInventory.")
        names.add(name)
        if s.get("tier") not in SKILL_TIERS:
            errs.append(f"Skill '{name}' tier must be one of {', '.join(SKILL_TIERS)}.")
    return errs


def dump_profile(profile: dict) -> str:
    return json.dumps(profile, indent=2, ensure_ascii=False) + "\n"


def prepare_profile(profile: dict, today: dt.date | None = None) -> dict:
    """Check a profile before it is saved and stamp meta.lastModified. Raises ValueError listing the problems."""
    errs = validate_profile(profile)
    if errs:
        raise ValueError("; ".join(errs))
    if isinstance(profile.get("meta"), dict):
        profile["meta"]["lastModified"] = (today or dt.date.today()).isoformat()
    return profile
