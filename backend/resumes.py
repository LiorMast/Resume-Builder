"""A job's resume: generated from its posting (or retargeted from a saved version), with the job's hand changes."""
from __future__ import annotations

import logging
import re

from backend import store, themes
from tools.generate import (SKILLS_KEY, add_entries, apply_changes, bullet_text, find_entity, generate_resume, rescore,
                            resume_slots)
from tools.keywords import tag_keywords
from tools.llm import guess_title
from tools.repository import make_record, retarget
from tools.titles import TitleGroup, alternatives, clean_title, resume_title

DEFAULT_OPTIONS = {"allow": [], "max_bullets": 5, "max_projects": 3, "per_cat": 8, "max_cats": 5, "page_goal": 1.0,
                   "shorten_over": 1.5, "theme": themes.DEFAULT}
EXTRA_STATUSES = ("unconfirmed", "unreviewed")
LIMITS = {"max_bullets": (1, 10), "max_projects": (1, 20), "per_cat": (2, 30), "max_cats": (1, 15)}
PAGES = ("page_goal", "shorten_over")  # lengths in pages, in tenths
PAGE_LIMITS = (0.5, 5.0)
log = logging.getLogger(__name__)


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
        for k in PAGES:
            v = raw.get(k)
            if isinstance(v, (int, float)) and not isinstance(v, bool):
                out[k] = round(min(max(float(v), PAGE_LIMITS[0]), PAGE_LIMITS[1]), 1)
        if raw.get("theme") in themes.theme_ids():
            out["theme"] = raw["theme"]
    return out


def options_for(job: dict) -> dict:
    return clean_options({**clean_options(store.get_doc("generate_defaults")), **(job.get("options") or {})})


def allowed_statuses(options: dict) -> set[str]:
    return {"verified", *options["allow"]}


def title_keywords(group: TitleGroup | None) -> frozenset[str]:
    return group.keywords if group else frozenset()


def generate(title: str, posting: str, profile: dict, rows: list[dict], keywords, titles: list[TitleGroup],
             options: dict, headline: str = "") -> dict:
    """A fresh resume for a posting, with the job's generation options. `headline` is the title picked for it."""
    headline, group = resume_title(title, titles, headline)
    return generate_resume(posting, profile, rows, keywords, statuses=allowed_statuses(options),
                           max_bullets=options["max_bullets"], max_projects=options["max_projects"],
                           skills_per_category=options["per_cat"], max_skill_categories=options["max_cats"],
                           job_title=title, headline=headline, title_keywords=title_keywords(group))


def job_resume(job: dict, short=()) -> dict:
    """The resume shown for a job right now, with the short versions of the `short` slots in use."""
    d = store.data()
    if d.profile is None:
        raise NoProfile()
    options = options_for(job)
    title, group = resume_title(job["title"], d.titles, job["headline"])
    if job.get("base_version_id"):
        version = store.get_version(job["base_version_id"])
        resume = retarget(version["resume"], tag_keywords(f"{job['title']}\n{job['posting']}", d.keywords),
                          d.keywords)
        resume["title"] = title or default_title(d.profile)
    else:
        resume = generate(job["title"], job["posting"], d.profile, d.rows, d.keywords, d.titles, options,
                          job["headline"])
    resume["theme"] = options["theme"]
    # `added` holds bullets, and whole entries as just {entity}.
    add_entries(resume, d.profile, d.rows, d.keywords, [a["entity"] for a in job["added"] if "source" not in a],
                statuses=allowed_statuses(options), max_bullets=options["max_bullets"],
                title_keywords=title_keywords(group))
    resume = apply_changes(resume, d.keywords, edits=job["edits"], added=[a for a in job["added"] if "source" in a],
                           removed=job["removed"])
    if not short:
        return resume
    return use_shorts(resume, [s for s in shorts_for(job, resume) if s["slot"] in set(short)], d.keywords)


def default_title(profile: dict | None) -> str:
    """The title of a resume whose posting names none: the profile's Headline."""
    return ((profile or {}).get("basics") or {}).get("label", "")


def title_unclear(job: dict) -> bool:
    """No title was picked and the posting's own says too little to work one out: the AI may be asked."""
    return not resume_title(job["title"], store.data().titles, job["headline"])[0]


def name_title(job: dict, client) -> None:
    """Ask the AI for the resume's title and keep it for the job; the default when it finds none. Sends the posting's
    title and text."""
    d = store.data()
    title, _usage = guess_title(client, job["title"], job["posting"], [t.name for t in d.titles], store.PgCache())
    store.set_guessed_headline(job["id"], job["title"], title or default_title(d.profile))


def title_choices(job: dict, resume: dict) -> dict:
    """What the job page offers as the resume's title: the posting's own ('' when unclear) and similar ones."""
    d = store.data()
    group = resume_title(job["title"], d.titles, job["headline"])[1]
    return {"posting_title": clean_title(job["title"]), "guess_title": title_unclear(job),
            "title_options": alternatives(group, resume["wanted"], d.keywords) if group else []}


def shorts_for(job: dict, resume: dict) -> list[dict]:
    """The job's short versions still linked to their sentence (it reads as when it was shortened), in resume order,
    as [{slot, label, text}]. The page fitter uses them from the last one up."""
    shorts = job.get("shorts") or {}
    return [{"slot": s["slot"], "label": "", "text": shorts[s["slot"]]["text"]} for s in resume_slots(resume)
            if s["slot"] in shorts and shorts[s["slot"]]["before"] == bullet_text(s["item"])]


def use_shorts(resume: dict, items: list[dict], keywords) -> dict:
    """Swap in short versions ({slot, text}) in place; they are AI-written, so marked "llm"."""
    by_slot = {i["slot"]: i["text"] for i in items}
    wanted = set(resume["wanted"])
    for s in resume_slots(resume):
        if s["slot"] in by_slot:
            s["item"].update(label="", text=by_slot[s["slot"]], status="llm")
            if s["kind"] == "bullet":
                s["item"]["matched"] = sorted(wanted & set(tag_keywords(s["item"]["text"], keywords)))
    return rescore(resume, keywords)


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


def save(job: dict, resume: dict) -> dict:
    """Keep a job's resume as a saved version."""
    return store.save_version(job["id"], make_record(job["posting"], resume, store.data().keywords))


def build(job: dict, client) -> dict:
    """The job's resume as it stands, saved as a version, for work with no one at the job page: an unclear title is
    named first (`client` is None when no AI is set up) and every linked short version is used."""
    if client is not None and title_unclear(job):
        try:
            name_title(job, client)
        except Exception:  # the resume is still good with the default title
            log.exception("Naming the resume's title for job %s failed", job["id"])
        job = store.get_job(job["id"])
    resume = job_resume(job, [s["slot"] for s in shorts_for(job, job_resume(job))])
    store.set_coverage(job["id"], coverage(resume))
    return store.get_version(save(job, resume)["id"])


def download_stem(resume: dict, title: str, company: str) -> str:
    """Name_CV_Job_Title_Company, the naming the hand-made resumes use."""
    words = [resume.get("name") or "Resume", "CV", title or resume.get("title", ""), company]
    return "_".join(re.sub(r"\W+", "_", w).strip("_") for w in words if re.sub(r"\W+", "", w))
