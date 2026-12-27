"""Jobs: the tracker list, a job's workspace (its resume and edits), links, the sent version, AI rewrites."""
from __future__ import annotations

import copy
import datetime as dt
from concurrent.futures import ThreadPoolExecutor

from flask import jsonify, request

from backend import resumes, store
from backend.api import ApiError, body, bp, found, llm_call, text_field
from backend.postings import PostingError, normalize_url
from tools.generate import (BULLET_SECTIONS, ENTITY_KINDS, SUMMARY_SECTIONS, alternatives, bullet_text, by_source,
                            find_entity, profile_entries, resume_entities, resume_slots, slot_id)
from tools.keywords import tag_keywords
from tools.library import add_part, new_part, replace_part
from tools.llm import SHORTEN_INSTRUCTION, guess_title, rewrite_part, write_summary
from tools.matching import coverage_gaps, rank_parts
from tools.repository import suggest

INDEX_FIELDS = ("keyword", "category", "aliases", "profile_tier", "n_verified", "n_parts")
CONTACT_FIELDS = ("name", "role", "email", "phone")
PARTS_LIMIT = 60


# ---------------------------------------------------------------- shared helpers
def get_job(job_id: int) -> dict:
    return found(store.get_job(job_id), "That job")


def job_resume(job: dict, short=()) -> dict:
    try:
        return resumes.job_resume(job, short)
    except resumes.NoProfile:
        raise ApiError(409, "There is no profile yet: import your files first (flask import-files).") from None


def job_view(job: dict) -> dict:
    """Everything the workspace shows: the job, its resume, options, coverage rows and edits that no longer apply."""
    resume = job_resume(job)
    cov = resumes.coverage(resume)
    if job.get("coverage") != cov:
        store.set_coverage(job["id"], cov)
    wanted = set(resume["wanted"])
    index = [{k: row[k] for k in INDEX_FIELDS} for row in store.data().index if row["keyword"] in wanted]
    return {"job": {**job, "coverage": cov}, "resume": resume, "options": resumes.options_for(job),
            "stale_edits": resumes.stale_edits(job, resume), "hidden": resumes.hidden(job), "keywords": index,
            "shorts": resumes.shorts_for(job, resume), **resumes.title_choices(job, resume)}


def _view(job_id: int):
    return jsonify(job_view(get_job(job_id)))


def _apply_url(data: dict) -> str:
    """The application form link from a request: '' or an http(s) address."""
    url = text_field(data, "apply_url")
    if url and not url.lower().startswith(("http://", "https://")):
        raise ApiError(400, "The application form link must start with http:// or https://.")
    return url


def _link(url: str) -> dict:
    try:
        normalized, host = normalize_url(url)
    except PostingError as e:
        raise ApiError(400, str(e)) from None
    return {"url": url, "normalized_url": normalized, "host": host}


def _link_taken(e: store.LinkTaken) -> ApiError:
    other = store.get_job(e.job_id) or {}
    return ApiError(409, "You already have a job with this link.", job_id=e.job_id, title=other.get("title", ""),
                    company=other.get("company", ""))


def _slot(resume: dict, slot: str) -> dict:
    return found(next((s for s in resume_slots(resume) if s["slot"] == slot), None), "That part of the resume")


def _library_target(source: str) -> tuple[str, dict | None]:
    """What "replace the original" would overwrite: ("part", row), ("fact", fact) or ("", None)."""
    d = store.data()
    if source.startswith("part:"):
        row = by_source(d.rows, source)
        return ("part", row) if row else ("", None)
    if source.startswith("fact:"):
        fid = source.removeprefix("fact:")
        for kind in ENTITY_KINDS:
            for e in (d.profile or {}).get(kind, []):
                for f in e.get("facts", []):
                    if f["id"] == fid:
                        return "fact", f
    return "", None


def _target_for(job: dict, slot: str, item: dict) -> tuple[str, dict | None]:
    """The original a slot's edit would replace: what it shows now if that came from the library or profile,
    otherwise what was generated there."""
    orig = job["edits"].get(slot, {}).get("orig") or item["source"]
    return _library_target(item["source"] if item["source"].startswith(("part:", "fact:")) else orig)


def _edit_record(job: dict, slot: str, item: dict, label: str, text: str, source: str, status: str) -> dict:
    """A job's edit of one slot; `orig` remembers what was generated there before the first edit."""
    return {"label": label, "text": text, "source": source, "status": status,
            "orig": job["edits"].get(slot, {}).get("orig") or item["source"]}


# ---------------------------------------------------------------- the jobs list and one job
@bp.get("/jobs")
def list_jobs():
    return jsonify(store.list_jobs())


@bp.post("/jobs")
def create_job():
    data = body()
    title = text_field(data, "title")
    if not title:
        raise ApiError(400, "Give the job a title.")
    url = text_field(data, "url")
    try:
        job_id = store.create_job(_link(url) if url else None, title=title, company=text_field(data, "company"),
                                  location=text_field(data, "location"), posting=text_field(data, "posting"),
                                  apply_url=_apply_url(data))
    except store.LinkTaken as e:
        raise _link_taken(e) from None
    return jsonify(job_view(store.get_job(job_id))), 201


@bp.get("/jobs/<int:job_id>")
def get_one(job_id: int):
    return _view(job_id)


def _contacts(value) -> list[dict]:
    if not isinstance(value, list) or not all(isinstance(c, dict) for c in value):
        raise ApiError(400, "'contacts' must be a list of objects.")
    return [{k: str(c.get(k) or "").strip() for k in CONTACT_FIELDS} for c in value]


@bp.patch("/jobs/<int:job_id>")
def update_one(job_id: int):
    """Change a job's details. Its resume's title (`headline`, '' to take the posting's) goes when the job's title
    changes."""
    job = get_job(job_id)
    data = body()
    fields = {k: text_field(data, k) for k in ("title", "company", "location", "posting", "notes") if k in data}
    if "title" in fields and not fields["title"]:
        raise ApiError(400, "Give the job a title.")
    if "headline" in data:
        fields["headline"] = " ".join(text_field(data, "headline").split())
    elif fields.get("title", job["title"]) != job["title"]:
        fields["headline"] = ""
    if "apply_url" in data:
        fields["apply_url"] = _apply_url(data)
    if "contacts" in data:
        fields["contacts"] = _contacts(data["contacts"])
    if "options" in data:
        fields["options"] = None if data["options"] is None else resumes.clean_options(data["options"])
    if "removed" in data:
        if not isinstance(data["removed"], list):
            raise ApiError(400, "'removed' must be a list.")
        fields["removed"] = [str(s) for s in data["removed"]]
    store.update_job(job_id, **fields)
    return _view(job_id)


@bp.post("/jobs/<int:job_id>/title")
def name_title(job_id: int):
    """Ask the AI for the resume's title when the posting's own is unclear, and keep it for the job; the default when
    it finds none. Sends the posting's title and text."""
    job = get_job(job_id)
    if resumes.title_unclear(job):
        d = store.data()
        title, _usage = llm_call("", lambda client: guess_title(client, job["title"], job["posting"],
                                                                [t.name for t in d.titles], store.PgCache()))
        store.set_guessed_headline(job_id, job["title"], title or resumes.default_title(d.profile))
    return _view(job_id)


@bp.delete("/jobs/<int:job_id>")
def delete_one(job_id: int):
    get_job(job_id)
    store.delete_job(job_id)
    return "", 204


@bp.post("/jobs/<int:job_id>/links")
def add_link(job_id: int):
    get_job(job_id)
    link = _link(text_field(body(), "url"))
    try:
        store.add_link(job_id, **link)
    except store.LinkTaken as e:
        raise _link_taken(e) from None
    return _view(job_id)


@bp.delete("/jobs/<int:job_id>/links/<int:link_id>")
def delete_link(job_id: int, link_id: int):
    store.delete_link(job_id, link_id)
    return _view(job_id)


@bp.put("/jobs/<int:job_id>/sent")
def set_sent(job_id: int):
    get_job(job_id)
    version_id = body().get("version_id")
    if version_id is not None:
        version = found(store.get_version(int(version_id)), "That version")
        if version["job_id"] != job_id:
            raise ApiError(400, "That version belongs to another job.")
    store.update_job(job_id, sent_version_id=version_id,
                     sent_at=dt.datetime.now(dt.UTC) if version_id is not None else None)
    return _view(job_id)


@bp.post("/jobs/<int:job_id>/base")
def set_base(job_id: int):
    """Start from a saved version (any job's) or go back to the generated resume. Clears the hand changes."""
    get_job(job_id)
    version_id = body().get("version_id")
    if version_id is not None:
        found(store.get_version(int(version_id)), "That version")
    store.update_job(job_id, base_version_id=version_id, edits={}, added=[], removed=[])
    return _view(job_id)


# ---------------------------------------------------------------- editing the resume
@bp.get("/jobs/<int:job_id>/slots/<slot>")
def slot_detail(job_id: int, slot: str):
    """One summary or bullet: where it sits, what "replace the original" would overwrite, and alternatives."""
    job = get_job(job_id)
    resume = job_resume(job)
    s = _slot(resume, slot)
    d = store.data()
    statuses = resumes.allowed_statuses(resumes.options_for(job))
    if request.args.get("wide") == "1":
        statuses |= set(resumes.EXTRA_STATUSES)
    same, other = alternatives(resume, slot, d.rows, d.profile, d.keywords, statuses=statuses, limit=6)
    kind, target = _target_for(job, slot, s["item"])
    return jsonify({"slot": {k: s[k] for k in ("slot", "kind", "entity", "heading", "entry")}, "item": s["item"],
                    "edited": slot in job["edits"],
                    "target": {"kind": kind, "id": target.get("part_id") or target.get("id"),
                               "text": bullet_text(target)} if target else None,
                    "same": same, "other": other})


@bp.put("/jobs/<int:job_id>/slots/<slot>")
def save_slot(job_id: int, slot: str):
    """Put new text in a slot, for this resume only, as a new library part, or replacing the original."""
    job = get_job(job_id)
    resume = job_resume(job)
    s = _slot(resume, slot)
    data = body()
    is_summary = s["kind"] == "summary"
    label, text = ("" if is_summary else text_field(data, "label")), text_field(data, "text")
    if not text:
        raise ApiError(400, "The text is empty.")
    save = data.get("save", "resume")
    if save not in ("resume", "library", "replace"):
        raise ApiError(400, "'save' must be resume, library or replace.")
    record = _edit_record(job, slot, s["item"], label, text, text_field(data, "source") or "edited",
                          text_field(data, "status") or "edited")
    kind, target = _target_for(job, slot, s["item"])
    if save == "replace" and (target is None or bullet_text(target) == bullet_text(record)):
        raise ApiError(400, "There is no original to replace with this text.")
    d = store.data()
    if save == "library" or (save == "replace" and kind == "part"):
        section = target["section"] if kind == "part" else "summary" if is_summary else \
            ENTITY_KINDS.get(find_entity(d.profile, s["entity"])[0], "exp_bullet")
        part = new_part(section or "exp_bullet", "" if is_summary else s["entity"], label, text,
                        tag_keywords(f"{label} {text}", d.keywords),
                        status="verified" if data.get("verified", True) else None,
                        profile_facts=[target["id"]] if kind == "fact" else list((target or {}).get("profile_facts", [])),
                        claim_group=target["id"] if kind == "fact" else (target or {}).get("claim_group", ""))
        custom = store.get_doc("custom_parts", {})
        if save == "replace":
            custom, rows = replace_part(custom, d.rows, target["part_id"], part)
        else:
            custom, rows = add_part(custom, d.rows, part)
        store.save_library(custom, rows)
        record.update(source=f"part:{part['part_id']}", status=part["status"])
    elif save == "replace":  # a profile fact: rewrite its text, keep its id and status
        profile = copy.deepcopy(d.profile)
        fact = next(f for k in ENTITY_KINDS for e in profile.get(k, []) for f in e.get("facts", [])
                    if f["id"] == target["id"])
        fact["text"] = bullet_text(record)
        try:
            store.save_profile(profile, d.profile_version)
        except (ValueError, store.StaleProfile) as e:
            raise ApiError(409, f"Could not change the profile: {e}") from None
        record.update(source=f"fact:{fact['id']}", status=fact["status"])
    if save == "replace" and kind == "part" and s["kind"] == "bullet" and not s["item"].get("added"):
        _follow_replacement(job, slot, s["entity"], record)
    else:
        store.update_job(job_id, edits={**job["edits"], slot: record})
    return _view(job_id)


def _follow_replacement(job: dict, slot: str, entity: str, record: dict) -> None:
    """A generated bullet's slot names its library part, so once that part is replaced the slot is gone and an edit
    there would go stale. Drop the edit, and pin the new part to the entry unless the generator picks it anyway."""
    edits = {k: v for k, v in job["edits"].items() if k != slot}
    added = job["added"]
    new_slot = slot_id(entity, record["source"])
    if all(x["slot"] != new_slot for x in resume_slots(job_resume({**job, "edits": edits}))):
        added = [*added, {"entity": entity, "label": record["label"], "text": record["text"],
                          "source": record["source"], "status": record["status"]}]
    store.update_job(job["id"], edits=edits, added=added)


@bp.post("/jobs/<int:job_id>/shorts")
def link_shorts(job_id: int):
    """Link short versions to their sentences (the shorten review). The sentence stays; its short version is used
    when the resume runs past the `shorten_over` length, and the link lapses once the sentence is changed."""
    job = get_job(job_id)
    resume = job_resume(job)
    items = body().get("items")
    if not isinstance(items, list) or not items or not all(isinstance(i, dict) for i in items):
        raise ApiError(400, "'items' must be a list of {slot, text}.")
    shorts = dict(job["shorts"])
    for item in items:
        slot = text_field(item, "slot")
        text = text_field(item, "text")
        if not text:
            raise ApiError(400, "The text is empty.")
        shorts[slot] = {"before": bullet_text(_slot(resume, slot)["item"]), "text": text}
    store.update_job(job_id, shorts=shorts)
    return _view(job_id)


@bp.delete("/jobs/<int:job_id>/shorts/<slot>")
def unlink_short(job_id: int, slot: str):
    job = get_job(job_id)
    store.update_job(job_id, shorts={k: v for k, v in job["shorts"].items() if k != slot})
    return _view(job_id)


@bp.delete("/jobs/<int:job_id>/slots/<slot>")
def revert_slot(job_id: int, slot: str):
    job = get_job(job_id)
    store.update_job(job_id, edits={k: v for k, v in job["edits"].items() if k != slot})
    return _view(job_id)


@bp.post("/jobs/<int:job_id>/slots/<slot>/remove")
def remove_slot(job_id: int, slot: str):
    """Take a bullet off the resume. One added by hand stays in `added`, so taking it out of `removed` undoes this."""
    job = get_job(job_id)
    removed = job["removed"] if slot in job["removed"] else [*job["removed"], slot]
    store.update_job(job_id, removed=removed, edits={k: v for k, v in job["edits"].items() if k != slot})
    return _view(job_id)


@bp.get("/jobs/<int:job_id>/profile-entries")
def list_profile_entries(job_id: int):
    """The profile's jobs, projects and services with their facts, and which of them this resume has."""
    resume = job_resume(get_job(job_id))
    d = store.data()
    return jsonify(profile_entries(resume, d.profile, d.rows, d.keywords))


def _with_entry(job: dict, entity: str) -> dict:
    """The job with a profile entry on its resume: put back when it was removed, added when it was left out."""
    job = {**job, "removed": [r for r in job["removed"] if r != entity]}
    if entity not in resume_entities(job_resume(job)):
        job["added"] = [*job["added"], {"entity": entity}]
    return job


def _with_bullet(job: dict, bullet: dict) -> dict:
    """The job with a bullet added to its entry: there once, and put back when it was removed."""
    slot = slot_id(bullet["entity"], bullet["source"])
    others = [a for a in job["added"] if (a["entity"], a.get("source")) != (bullet["entity"], bullet["source"])]
    return {**job, "added": [*others, bullet], "removed": [r for r in job["removed"] if r != slot]}


def _with_all_facts(job: dict, entity: str) -> dict:
    """The job with every verified fact of an entry of its resume that no bullet says yet."""
    d = store.data()
    entry = next(e for e in profile_entries(job_resume(job), d.profile, d.rows, d.keywords) if e["entity"] == entity)
    for f in entry["facts"]:
        if f["status"] == "verified" and not f["in_resume"] and not f["covered"]:
            job = _with_bullet(job, _fact_bullet(f["id"]))
    return job


@bp.post("/jobs/<int:job_id>/entries")
def add_entry(job_id: int):
    """Add a whole job, project or service from the profile with its best facts, or with `all_facts`; the entry may
    be on the resume already, and then gets the facts it lacks."""
    job = get_job(job_id)
    data = body()
    entity = text_field(data, "entity")
    if find_entity(store.data().profile or {}, entity)[0] not in ENTITY_KINDS:
        raise ApiError(404, "That entry is not in your profile.")
    job = _with_entry(job, entity)
    if data.get("all_facts") is True:
        job = _with_all_facts(job, entity)
    store.update_job(job_id, added=job["added"], removed=job["removed"])
    return _view(job_id)


def _fact_bullet(fact_id: str) -> dict:
    """A profile fact as a bullet of its entry."""
    for kind in ENTITY_KINDS:
        for e in (store.data().profile or {}).get(kind, []):
            for f in e.get("facts", []):
                if f["id"] == fact_id:
                    return {"entity": e["id"], "label": "", "text": f["text"], "source": f"fact:{f['id']}",
                            "status": f["status"]}
    raise ApiError(404, "That fact is not in your profile.")


@bp.post("/jobs/<int:job_id>/bullets")
def add_bullet(job_id: int):
    """Add a library part to an entry of the resume, or a profile fact to its own entry (brought in when missing)."""
    job = get_job(job_id)
    data = body()
    if "fact_id" in data:
        bullet = _fact_bullet(text_field(data, "fact_id"))
        job = _with_entry(job, bullet["entity"])
    else:
        row = found(store.data().by_id.get(text_field(data, "part_id")), "That part")
        entity = text_field(data, "entity") or row["entity"]
        if entity not in resume_entities(job_resume(job)):
            raise ApiError(400, "That entry is not in this resume.")
        bullet = {"entity": entity, "label": row["label"], "text": row["text"], "source": f"part:{row['part_id']}",
                  "status": row["status"]}
    job = _with_bullet(job, bullet)
    store.update_job(job_id, added=job["added"], removed=job["removed"])
    return _view(job_id)


@bp.post("/jobs/<int:job_id>/slots/<slot>/rewrite")
def rewrite(job_id: int, slot: str):
    """Three rewrites of a slot's text, from the verified facts of its entry (or profile, for the summary)."""
    job = get_job(job_id)
    resume = job_resume(job)
    s = _slot(resume, slot)
    data = body()
    is_summary = s["kind"] == "summary"
    text = bullet_text({"label": "" if is_summary else text_field(data, "label"), "text": text_field(data, "text")})
    d = store.data()
    instruction = " ".join(x for x in (SHORTEN_INSTRUCTION if data.get("shorten") else "",
                                       text_field(data, "instruction")) if x)
    variants, _usage = llm_call(text_field(data, "provider"), lambda client: rewrite_part(
        client, d.profile, kind="summary" if is_summary else "bullet", entity_id=s["entity"], text=text,
        wanted=resume["wanted"], instruction=instruction, cache=store.PgCache()))
    wanted = set(resume["wanted"])
    return jsonify({"variants": [{"label": "", "text": v, "source": "llm", "status": "llm",
                                  "matched": sorted(wanted & set(tag_keywords(v, d.keywords)))} for v in variants]})


@bp.post("/jobs/<int:job_id>/shorten")
def shorten(job_id: int):
    """A shorter version of the summary and of every bullet, to review before applying. Nothing is saved.

    Each piece is rewritten on its own, from the verified facts of its entry; pieces the AI could not shorten (or
    whose call failed) are left out, and `failed` counts the failures."""
    resume = job_resume(get_job(job_id))
    d, cache = store.data(), store.PgCache()
    wanted = set(resume["wanted"])
    slots = [s for s in resume_slots(resume) if s["item"]["text"]]

    def one(client, s):
        variants, _usage = rewrite_part(client, d.profile, kind=s["kind"], entity_id=s["entity"],
                                        text=bullet_text(s["item"]), wanted=resume["wanted"],
                                        instruction=SHORTEN_INSTRUCTION, n=1, cache=cache)
        return variants[0]

    def run(client):
        with ThreadPoolExecutor(max_workers=4) as pool:
            futures = [(s, pool.submit(one, client, s)) for s in slots]
        done, errors = [], []
        for s, f in futures:
            try:
                done.append((s, f.result()))
            except Exception as e:  # one piece failing should not lose the others
                errors.append(e)
        if errors and not done:
            raise errors[0]
        return done, len(errors)

    done, failed = llm_call(text_field(body(), "provider"), run)
    kws = lambda text: sorted(wanted & set(tag_keywords(text, d.keywords)))  # noqa: E731
    items = [{"slot": s["slot"], "heading": s["heading"], "entry": s["entry"], "before": bullet_text(s["item"]),
              "after": after, "matched_before": kws(bullet_text(s["item"])), "matched_after": kws(after)}
             for s, after in done if len(after.split()) < len(bullet_text(s["item"]).split())]
    return jsonify({"items": items, "failed": failed})


@bp.post("/jobs/<int:job_id>/summary/write")
def write_new_summary(job_id: int):
    """A fresh summary from verified facts and the posting's keyword names (the posting itself is not sent)."""
    resume = job_resume(get_job(job_id))
    text, _usage = llm_call(text_field(body(), "provider"), lambda client: write_summary(client, store.data().profile, resume["wanted"],
                                                     store.PgCache()))
    return jsonify({"label": "", "text": text, "source": "llm", "status": "llm"})


# ---------------------------------------------------------------- library parts and similar resumes for a job
@bp.get("/jobs/<int:job_id>/parts")
def job_parts(job_id: int):
    """Library parts ranked by this job's posting keywords (or the given `kw`), with the action that fits each."""
    job = get_job(job_id)
    resume = job_resume(job)
    d = store.data()
    args = request.args
    wanted = set(args.getlist("kw")) or set(resume["wanted"])
    statuses = set(args.getlist("status")) or resumes.allowed_statuses(resumes.options_for(job))
    sections = set(args.getlist("section"))
    langs = set(args.getlist("lang")) or {"en"}
    entity = args.get("entity")
    rows = [r for r in d.rows if r["entity"] == entity and r["section"] in BULLET_SECTIONS] if entity else d.rows
    ranked = rank_parts(rows, wanted, statuses=statuses, langs=langs, require_match=not entity,
                        one_per_claim=args.get("one_per_claim", "1") != "0")
    ranked = [r for r in ranked if not sections or r["section"] in sections]
    used = {s["item"]["source"] for s in resume_slots(resume)}
    entries = {e["entity"]: e["title"] for sec in resume["sections"] for e in sec["entries"] if e.get("entity")}
    for r in ranked[:PARTS_LIMIT]:
        r["in_resume"] = f"part:{r['part_id']}" in used
        r["entry"] = entries.get(r["entity"], "")
        r["action"] = ("add" if r["section"] in BULLET_SECTIONS and r["entity"] in entries else
                       "summary" if r["section"] in SUMMARY_SECTIONS and r["lang"] == "en" else "copy")
    return jsonify({"total": len(ranked), "parts": ranked[:PARTS_LIMIT],
                    "gaps": coverage_gaps(d.rows, wanted, statuses)})


@bp.get("/jobs/<int:job_id>/similar")
def similar(job_id: int):
    """Saved resumes of other jobs that cover this posting's keywords, best first."""
    resume = job_resume(get_job(job_id))
    found_ = suggest(store.list_versions(exclude_job=job_id, with_resume=True), set(resume["wanted"]),
                     store.data().keywords)
    return jsonify(found_)
