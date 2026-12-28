"""Batches: the feed postings you ticked become tracked jobs with applications in the send queue, which the worker
builds a resume for and sends one at a time."""
from __future__ import annotations

from flask import jsonify

from backend import store
from backend.api import ApiError, body, bp
from backend.api.applications import ALREADY_SENT, IN_PROGRESS
from backend.api.jobs import NO_PROFILE, _link, new_job
from backend.apply import sites, worker
from backend.apply.model import IN_BATCH, LAST, SENT, settings
from backend.feed import data
from backend.feed.pool import Job
from backend.postings import PostingError, normalize_url

NOT_THERE = "It is no longer in the feed."


class LeftOut(Exception):
    """Why one posting stays out of the batch."""


def _was_sent(job: dict) -> bool:
    """Sent by the app, or marked as sent by hand on the job's page."""
    return bool(job["sent_at"]) or (job["application"] or {}).get("status") in SENT


def _tracked(posting: Job) -> dict | None:
    """The job you already track under any of the posting's addresses: a sent one first, so it is not sent twice."""
    matches = []
    for url in [posting.url, *(other.get("url") for other in posting.also_at)]:
        try:
            job_id = store.job_for_link(normalize_url(url)[0]) if url else None
        except PostingError:
            continue
        if job_id is not None:
            matches.append(store.get_job(job_id))
    return next((job for job in matches if _was_sent(job)), matches[0] if matches else None)


def _queue(posting: Job, batch: int, mode: str, recorded: list[dict]) -> None:
    """One posting's job, made unless you track it, and its application. The resume is built by the worker."""
    job = _tracked(posting)
    if job and _was_sent(job):
        raise LeftOut(ALREADY_SENT)
    url = (job and job["apply_url"]) or posting.apply_url or posting.url
    if url:
        _link(url)  # an address from a job board: refused before anything is made of it
    turn = LAST if sites.is_careful(sites.pick_recipe(url, recorded).key) else IN_BATCH
    job_id = job["id"] if job else new_job({
        "title": posting.title, "company": posting.company, "location": posting.location, "url": posting.url,
        "apply_url": posting.apply_url, "posting": posting.description})
    try:
        store.create_application(job_id, None, mode=mode, dry_run=False, batch=batch, turn=turn)
    except store.ApplicationActive as e:
        raise LeftOut(ALREADY_SENT if e.sent else IN_PROGRESS) from None


@bp.post("/batches")
def start_batch():
    """Queue the ticked postings in the order given. One that can't be used is named with why, and the rest go on."""
    ids = body().get("postings")
    if not isinstance(ids, list) or not ids or not all(isinstance(i, str) for i in ids):
        raise ApiError(400, "'postings' must be a list of posting ids.")
    if store.data().profile is None:
        raise ApiError(409, NO_PROFILE)
    pool, _, _ = data.load_pool()
    mode, recorded = settings()["mode"], sites.load()["recorded"]
    batch, added, left_out = store.next_batch(), 0, []
    for posting_id in ids:
        posting = pool.get(posting_id)
        try:
            if posting is None:
                raise LeftOut(NOT_THERE)
            _queue(posting, batch, mode, recorded)
            added += 1
        except (LeftOut, ApiError) as e:
            left_out.append({"title": posting.title if posting else "", "company": posting.company if posting else "",
                             "reason": str(e)})
    worker.kick()
    return jsonify(batch=batch if added else None, added=added, left_out=left_out), 201
