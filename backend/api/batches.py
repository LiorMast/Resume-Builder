"""Batches: the feed postings you ticked become tracked jobs with applications in the send queue, which the worker
builds a resume for and sends one at a time, until you stop it."""
from __future__ import annotations

import logging

from flask import jsonify

from backend import store
from backend.api import ApiError, body, bp
from backend.api.applications import ALREADY_SENT, IN_PROGRESS
from backend.api.jobs import NO_PROFILE, _link, new_job
from backend.apply import sites, worker
from backend.apply.locate import _key
from backend.apply.model import ACTIVE, IN_BATCH, LAST, SENT, settings
from backend.feed import data
from backend.feed.pool import Job

NOT_THERE = "It is no longer in the feed."
NO_LINK = "It has no link to apply at."
COULD_NOT_ADD = "The app could not add it."
log = logging.getLogger(__name__)


class LeftOut(Exception):
    """Why one posting stays out of the batch."""


def _known_as(posting: Job, applications: list[dict]) -> list[dict]:
    """The jobs you track under any of the posting's addresses: first those with it as a link, then those with it as
    their form's address, given on the job or found by a run of one of its applications."""
    urls = [posting.url, posting.apply_url, *(other.get("url") for other in posting.also_at)]
    wanted = [address for url in urls if url and (address := _key(url))]
    tracked = store.list_jobs()  # read for each posting: one before it in the batch may have made a job
    by_link = [job for address in wanted for job in tracked if address in [x["normalized_url"] for x in job["links"]]]
    forms = [(job["id"], job["apply_url"]) for job in tracked] + [(a["job_id"], a["apply_url"]) for a in applications]
    by_form = {job_id for job_id, url in forms if url and _key(url) in wanted}
    return by_link + [job for job in tracked if job["id"] in by_form]


def _tracked(posting: Job) -> dict | None:
    """The job you already track for this posting, None when there is none. A posting can be tracked more than once, so
    all those jobs are looked at: LeftOut when any of them was sent (by the app, or marked so by hand) or has an
    application in progress, so that it is not applied to again through another."""
    applications = store.list_applications()
    jobs = _known_as(posting, applications)
    ids = {job["id"] for job in jobs}
    statuses = {app["status"] for app in applications if app["job_id"] in ids}  # not only the newest
    if statuses & set(SENT) or any(job["sent_at"] for job in jobs):
        raise LeftOut(ALREADY_SENT)
    if statuses & set(ACTIVE):
        raise LeftOut(IN_PROGRESS)
    return jobs[0] if jobs else None


def _queue(posting: Job, batch: int, mode: str, recorded: list[dict]) -> None:
    """One posting's job, made unless you track it, and its application. The resume is built by the worker."""
    if not posting.url:  # it would not be known the next time, and another job would be made of it
        raise LeftOut(NO_LINK)
    job = _tracked(posting)
    url = (job and job["apply_url"]) or posting.apply_url or posting.url
    _link(url)  # an address from a job board: refused before anything is made of it
    turn = LAST if sites.is_careful(sites.pick_recipe(url, recorded).key) else IN_BATCH
    job_id = job["id"] if job else new_job({
        "title": posting.title, "company": posting.company, "location": posting.location, "url": posting.url,
        "apply_url": posting.apply_url, "posting": posting.description})
    try:
        store.create_application(job_id, None, mode=mode, dry_run=False, batch=batch, turn=turn)
    except store.ApplicationActive as e:
        raise LeftOut(ALREADY_SENT if e.sent else IN_PROGRESS) from None


def _named(posting: Job | None, reason: str) -> dict:
    """A posting left out, as the answer names it."""
    return {"title": posting.title if posting else "", "company": posting.company if posting else "", "reason": reason}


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
            left_out.append(_named(posting, str(e)))
        except Exception:  # such as the same link added at this moment: the others still go in
            log.exception("posting %r could not be added to the batch", posting_id)
            left_out.append(_named(posting, COULD_NOT_ADD))
    worker.kick()
    return jsonify(batch=batch if added else None, added=added, left_out=left_out), 201


@bp.post("/batches/<int:batch>/stop")
def stop_batch(batch: int):
    """Cancel what still waits for its turn; the job under way is left to finish. Nothing left to cancel is fine."""
    cancelled = store.stop_batch(batch)
    for app_id in cancelled:
        store.add_event(app_id, "cancelled", "Cancelled.")
    return jsonify(cancelled=cancelled)
