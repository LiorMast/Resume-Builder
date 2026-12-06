"""A job's resume: generated from its posting (or retargeted from a saved version), with the job's hand changes."""
from __future__ import annotations

from backend import store
from tools.generate import SKILLS_KEY, apply_changes, find_entity, generate_resume, resume_slots
from tools.keywords import tag_keywords
from tools.repository import retarget

DEFAULT_OPTIONS = {"allow": [], "max_bullets": 5, "max_projects": 3, "per_cat": 8, "max_cats": 5, "page_goal": 1.0}
EXTRA_STATUSES = ("unconfirmed", "unreviewed")
LIMITS = {"max_bullets": (1, 10), "max_projects": (1, 20), "per_cat": (2, 30), "max_cats": (1, 15)}
PAGE_GOAL = (0.5, 5.0)  # pages, in tenths


class NoProfile(Exception):
    pass


def clean_options(raw) -> dict:
    """Generation options with defaults filled in and values clamped to their limits."""
    out = dict(DEFAULT_OPTIONS)
    if isinstance(raw, dict):
        if isinstance(raw.get("allow"), list):
            out["allow"] = sorted({s for s in raw["allow"] if s in EXTRA_STATUSES})
        for k, (lo, hi) in LIMITS.items():
            v = raw.get(k)
            if isinstance(v, int) and not isinstance(v, bool):
                out[k] = min(max(v, lo), hi)
        v = raw.get("page_goal")
        if isinstance(v, (int, float)) and not isinstance(v, bool):
            out["page_goal"] = round(min(max(float(v), PAGE_GOAL[0]), PAGE_GOAL[1]), 1)
    return out


def options_for(job: dict) -> dict:
    return clean_options({**clean_options(store.get_doc("generate_defaults")), **(job.get("options") or {})})


def allowed_statuses(options: dict) -> set[str]:
    return {"verified", *options["allow"]}


def generate(title: str, posting: str, profile: dict, rows: list[dict], keywords, options: dict) -> dict:
    """A fresh resume for a posting, with the job's generation options."""
    return generate_resume(posting, profile, rows, keywords, statuses=allowed_statuses(options),
                           max_bullets=options["max_bullets"], max_projects=options["max_projects"],
                           skills_per_category=options["per_cat"], max_skill_categories=options["max_cats"],
                           job_title=title)


def job_resume(job: dict) -> dict:
    """The resume shown for a job right now."""
    d = store.data()
    if d.profile is None:
        raise NoProfile()
    if job.get("base_version_id"):
        version = store.get_version(job["base_version_id"])
        resume = retarget(version["resume"], tag_keywords(f"{job['title']}\n{job['posting']}", d.keywords),
                          d.keywords)
    else:
        resume = generate(job["title"], job["posting"], d.profile, d.rows, d.keywords, options_for(job))
    return apply_changes(resume, d.keywords, edits=job["edits"], added=job["added"], removed=job["removed"])


def stale_edits(job: dict, resume: dict) -> list[str]:
    """Edited slots that are no longer in the resume (the library or profile changed under them).

    Edits inside an entry the user removed are kept for when it comes back, so they are not stale."""
    present = {s["slot"] for s in resume_slots(resume)}
    removed = set(job["removed"])
    return sorted(slot for slot in job["edits"] if slot not in present and slot.split("|")[0] not in removed)


def hidden(job: dict) -> list[dict]:
    """Whole entries and skill categories removed from this resume, named for a restore list."""
    profile = store.data().profile or {}
    out = []
    for key in job["removed"]:
        if "|" in key:  # a single bullet: brought back from the library instead
            continue
        if key.startswith(SKILLS_KEY):
            label = f"Skills: {key.removeprefix(SKILLS_KEY)}"
        else:
            entry = find_entity(profile, key)[1] or {}
            label = entry.get("name") or entry.get("unit") or key
        out.append({"key": key, "label": label})
    return out


def coverage(resume: dict) -> dict:
    return {"matched": len(resume["matched"]), "wanted": len(resume["wanted"])}
