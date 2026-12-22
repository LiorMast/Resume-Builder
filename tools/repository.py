"""Saved resumes: record shape, ranking saved resumes against a new posting, retargeting one to it.

The records are stored in Postgres (backend/store.py); `load_repository` reads the older one-JSON-file-per-resume
folder for the one-time import."""
from __future__ import annotations

import copy
import hashlib
import json
from datetime import datetime
from pathlib import Path

from tools.generate import bullet_text, rescore, to_markdown
from tools.keywords import tag_keywords


def _json_default(o):
    if isinstance(o, (set, frozenset)):
        return sorted(o)
    raise TypeError(f"{type(o).__name__} is not JSON serializable")


def resume_id(posting: str, resume: dict) -> str:
    """Same posting, resume text and theme give the same id, so saving twice keeps one entry."""
    theme = resume.get("theme", "classic")
    themed = "" if theme == "classic" else f"\n\0\n{theme}"  # ids from before there were themes stay the same
    return hashlib.sha1(f"{posting}\n\0\n{to_markdown(resume)}{themed}".encode()).hexdigest()[:12]


def make_record(posting: str, resume: dict, keywords, *, saved_at: str | None = None) -> dict:
    """The stored form of a saved resume, as JSON-safe data (sets become sorted lists)."""
    record = {"id": resume_id(posting, resume),
              "saved_at": saved_at or datetime.now().isoformat(timespec="seconds"),
              "title": resume.get("title", ""), "posting": posting,
              "posting_keywords": tag_keywords(posting, keywords), "resume": resume}
    return json.loads(json.dumps(record, default=_json_default))


def load_repository(directory) -> list[dict]:
    """Every saved resume, newest first. Unreadable or malformed files are skipped."""
    directory = Path(directory)
    out = []
    for path in directory.glob("*.json") if directory.is_dir() else []:
        try:
            rec = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if isinstance(rec, dict) and isinstance(rec.get("resume"), dict) and rec.get("id") == path.stem:
            out.append(rec)
    out.sort(key=lambda r: (str(r.get("saved_at", "")), r["id"]), reverse=True)
    return out


def resume_keywords(rec: dict, keywords) -> set[str]:
    """Keywords the saved resume's text covers, by the current dictionary."""
    try:
        return set(tag_keywords(to_markdown(rec["resume"]), keywords))
    except (KeyError, TypeError):
        return set()


def suggest(entries: list[dict], wanted: set[str], keywords, *, limit: int = 5) -> list[dict]:
    """Saved resumes that fit a posting's keywords, best first.

    Ranked by how many of the posting's keywords the saved resume covers, then by how alike the two postings are
    (Jaccard over their keywords), then newest. Entries sharing no keyword with the posting are left out.
    Each result is the entry plus `matched`, `missing` and `similarity`.
    """
    wanted = set(wanted)
    if not wanted:
        return []
    scored = []
    for rec in entries:
        matched = wanted & resume_keywords(rec, keywords)
        theirs = set(rec.get("posting_keywords", []))
        similarity = len(wanted & theirs) / max(1, len(wanted | theirs))
        if matched or similarity:
            scored.append({**rec, "matched": sorted(matched), "missing": sorted(wanted - matched),
                           "similarity": round(similarity, 3)})
    scored.sort(key=lambda r: str(r.get("saved_at", "")), reverse=True)  # newest wins the final tie (stable sort)
    scored.sort(key=lambda r: (-len(r["matched"]), -r["similarity"]))
    return scored[:limit]


def retarget(resume: dict, wanted, keywords) -> dict:
    """A copy of a saved resume scored against another posting's keywords."""
    out = copy.deepcopy(resume)
    out["wanted"] = sorted(set(wanted))
    for sec in out.get("sections", []):
        for e in sec.get("entries", []):
            for b in e.get("bullets", []):
                b["matched"] = sorted(set(wanted) & set(tag_keywords(bullet_text(b), keywords)))
    return rescore(out, keywords)
