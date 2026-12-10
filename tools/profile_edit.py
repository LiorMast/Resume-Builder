"""Profile validation and the checks before saving."""
from __future__ import annotations

import datetime as dt
import json

REQUIRED_SECTIONS = ("meta", "basics", "work", "military", "education", "certificates", "projects", "skills",
                     "skillInventory", "softSkills", "assessments", "languages", "targetTracks")
ENTITY_SECTIONS = ("work", "military", "education", "certificates", "projects")
FACT_STATUSES = ("verified", "unconfirmed")
SKILL_TIERS = ("evidenced", "listed", "rare", "rejected")

# Fields the generator and the LLM fact sheets read with [] (tools/generate.py, tools/llm.py factsheet and
# verified_facts_sheet). REQUIRED ones are printed as an entry's headline, so they can't be empty; KEYS must exist.
REQUIRED_FIELDS = {
    "work": {"position": "Title", "name": "Company"},
    "military": {"unit": "Unit", "position": "Role"},
    "education": {"institution": "Institution", "studyType": "Degree", "area": "Field of study"},
    "certificates": {"name": "Name"},
    "projects": {"name": "Name"},
    "languages": {"language": "Language", "fluency": "Fluency"},
}
REQUIRED_KEYS = {
    "work": ("startDate", "endDate"),
    "military": ("startDate", "endDate"),
    "education": ("specialization", "score", "honors", "coursesDetailed", "startDate", "endDate"),
    "certificates": ("issuer", "date", "type", "note"),
    "projects": ("type",),
}


def _field_problems(profile: dict) -> list[str]:
    errs = []
    for sec, required in REQUIRED_FIELDS.items():
        entries = profile.get(sec)
        for i, e in enumerate(entries if isinstance(entries, list) else []):
            if not isinstance(e, dict):
                continue
            where = f"'{e['id']}'" if str(e.get("id", "")).strip() else f"{sec}[{i}]"
            errs += [f"{where} needs a {label} ({k})." for k, label in required.items() if not str(e.get(k, "")).strip()]
            errs += [f"{where} is missing the field '{k}'." for k in REQUIRED_KEYS.get(sec, ()) if k not in e]
    return errs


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
    return errs + _field_problems(profile)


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
