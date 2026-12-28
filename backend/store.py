"""All database reads and writes. Data comes back as plain dicts and lists in the shapes tools/* already use.

Parts, compiled keywords and titles, the keyword index and the profile are cached in memory (`data()`) and reloaded when
the `revision` document changes; every write that touches them bumps it, including the build's.
"""
from __future__ import annotations

import datetime as dt
import threading
from dataclasses import dataclass, field

from sqlalchemy import bindparam, delete, func, insert, select, text, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.dialects.postgresql import insert as pg_insert

from backend.apply.model import ACTIVE, AGAIN, BY_HAND, SENT
from backend.db import (application_events, applications, documents, engine, feed_postings, job_links, jobs, keyword_index, llm_cache, parts,
                        profile_versions, resume_versions)
from tools.keywords import INDEX_COLUMNS, parse_keywords
from tools.library import CSV_COLUMNS
from tools.profile_edit import prepare_profile
from tools.titles import default_titles, parse_titles

LIST_COLUMNS = ("keywords", "profile_facts", "tracks", "sources")
KEEP_PROFILE_VERSIONS = 50


def _plain(mapping) -> dict:
    """A result row as a dict, timestamps as ISO strings."""
    return {k: v.isoformat() if isinstance(v, dt.datetime) else v for k, v in dict(mapping).items()}


# ---------------------------------------------------------------- documents
def get_doc(key: str, default=None):
    with engine().connect() as c:
        value = c.execute(select(documents.c.value).where(documents.c.key == key)).scalar_one_or_none()
    return default if value is None else value


def doc_times() -> dict[str, str]:
    """When each document last changed."""
    with engine().connect() as c:
        return {k: t.isoformat() for k, t in c.execute(select(documents.c.key, documents.c.updated_at))}


def _put_doc(c, key: str, value) -> None:
    stmt = pg_insert(documents).values(key=key, value=value)
    c.execute(stmt.on_conflict_do_update(index_elements=["key"], set_={"value": stmt.excluded.value,
                                                                       "updated_at": func.now()}))


def _bump(c) -> None:
    c.execute(text("INSERT INTO documents (key, value) VALUES ('revision', '1') ON CONFLICT (key) DO UPDATE "
                   "SET value = to_json((documents.value #>> '{}')::int + 1), updated_at = now()"))


CACHED_DOCS = {"keywords", "titles"}  # documents that are part of `data()`


def put_doc(key: str, value) -> None:
    with engine().begin() as c:
        _put_doc(c, key, value)
        if key in CACHED_DOCS:
            _bump(c)


def revision() -> int:
    return int(get_doc("revision", 0))


# ---------------------------------------------------------------- cached data
@dataclass(frozen=True)
class Data:
    revision: int = -1
    rows: list[dict] = field(default_factory=list)
    by_id: dict[str, dict] = field(default_factory=dict)
    keywords: list = field(default_factory=list)
    titles: list = field(default_factory=list)
    index: list[dict] = field(default_factory=list)
    profile: dict | None = None
    profile_version: int | None = None


_data = Data()
_data_lock = threading.Lock()


def data() -> Data:
    """Parts, compiled keywords and titles, keyword index and profile, reloaded when the revision changes."""
    global _data
    rev = revision()
    if rev != _data.revision:
        with _data_lock:
            if rev != _data.revision:
                rows = load_parts()
                version, profile = get_profile()
                titles = get_doc("titles")
                _data = Data(revision=rev, rows=rows, by_id={r["part_id"]: r for r in rows},
                             keywords=parse_keywords(get_doc("keywords", {})),
                             titles=parse_titles(default_titles() if titles is None else titles), index=load_index(),
                             profile=profile, profile_version=version)
    return _data


# ---------------------------------------------------------------- profile
class StaleProfile(Exception):
    """The profile was saved elsewhere since the editor loaded it."""


def get_profile() -> tuple[int | None, dict | None]:
    with engine().connect() as c:
        row = c.execute(select(profile_versions.c.id, profile_versions.c.data)
                        .order_by(profile_versions.c.id.desc()).limit(1)).first()
    return (row.id, row.data) if row else (None, None)


def save_profile(profile: dict, base_version_id: int | None = None, *, check_base: bool = True,
                 today: dt.date | None = None, merge_within: dt.timedelta | None = None) -> int:
    """Validate (ValueError), stamp and store a new version; returns its id. Keeps the newest versions only.

    With `merge_within`, quick saves share history: the base version is dropped when both it and the version before
    it were saved within that time, so a run of saves keeps one checkpoint per window, plus the newest."""
    prepare_profile(profile, today)
    with engine().begin() as c:
        current = c.execute(select(func.max(profile_versions.c.id))).scalar()
        if check_base and current != base_version_id:
            raise StaleProfile(f"profile version {current} is newer than {base_version_id}")
        if merge_within is not None and base_version_id is not None:
            recent = profile_versions.c.saved_at > func.now() - merge_within
            last_two = c.execute(select(profile_versions.c.id, recent).where(profile_versions.c.id <= base_version_id)
                                 .order_by(profile_versions.c.id.desc()).limit(2)).all()
            if len(last_two) == 2 and last_two[0][0] == base_version_id and all(r[1] for r in last_two):
                c.execute(delete(profile_versions).where(profile_versions.c.id == base_version_id))
        new_id = c.execute(insert(profile_versions).values(data=profile).returning(profile_versions.c.id)).scalar()
        keep = select(profile_versions.c.id).order_by(profile_versions.c.id.desc()).limit(KEEP_PROFILE_VERSIONS)
        c.execute(delete(profile_versions).where(profile_versions.c.id.not_in(keep)))
        _bump(c)
    return new_id


def add_profile_version(profile: dict, saved_at: dt.datetime | None = None) -> int:
    """Store a profile version as is: no checks, no stamp (the one-time import of older backups)."""
    values = {"data": profile, **({"saved_at": saved_at} if saved_at else {})}
    with engine().begin() as c:
        new_id = c.execute(insert(profile_versions).values(**values).returning(profile_versions.c.id)).scalar()
        _bump(c)
    return new_id


def profile_versions_list() -> list[dict]:
    with engine().connect() as c:
        return [_plain(r._mapping) for r in c.execute(
            select(profile_versions.c.id, profile_versions.c.saved_at).order_by(profile_versions.c.id.desc()))]


def profile_version(version_id: int) -> dict | None:
    with engine().connect() as c:
        return c.execute(select(profile_versions.c.data).where(profile_versions.c.id == version_id)).scalar()


# ---------------------------------------------------------------- parts and keyword index
def load_parts() -> list[dict]:
    """Every part in build order, like tools.matching.load_parts reads the CSV."""
    cols = [parts.c[k] for k in CSV_COLUMNS]
    with engine().connect() as c:
        return [{**r._mapping, **{k: list(r._mapping[k]) for k in LIST_COLUMNS}}
                for r in c.execute(select(*cols).order_by(parts.c.position))]


def _write_parts(c, rows: list[dict]) -> None:
    c.execute(delete(parts))
    if rows:
        c.execute(insert(parts), [{**{k: r.get(k, "") for k in CSV_COLUMNS},
                                   **{k: list(r.get(k) or []) for k in LIST_COLUMNS},
                                   "uses": int(r.get("uses") or 0), "position": i} for i, r in enumerate(rows)])


def _write_index(c, index: list[dict]) -> None:
    c.execute(delete(keyword_index))
    if index:
        c.execute(insert(keyword_index), [{**{k: d[k] for k in INDEX_COLUMNS}, "position": i}
                                          for i, d in enumerate(index)])


def write_build(rows, index: list[dict] | None, *, built_at: str | None = None) -> None:
    """Store a build's output (tools.parts.Row objects) and mark the time of the build."""
    dicts = [{k: getattr(r, k) for k in CSV_COLUMNS} for r in rows]
    with engine().begin() as c:
        _write_parts(c, dicts)
        if index is not None:
            _write_index(c, index)
        _put_doc(c, "built_at", built_at or dt.datetime.now(dt.UTC).isoformat())
        _bump(c)


def save_library(custom: dict, rows: list[dict]) -> None:
    """Store a library change: the custom-parts document and the patched parts table."""
    with engine().begin() as c:
        _put_doc(c, "custom_parts", custom)
        _write_parts(c, rows)
        _bump(c)


def write_index(index: list[dict]) -> None:
    with engine().begin() as c:
        _write_index(c, index)
        _bump(c)


def load_index() -> list[dict]:
    with engine().connect() as c:
        return [{k: r._mapping[k] for k in INDEX_COLUMNS}
                for r in c.execute(select(keyword_index).order_by(keyword_index.c.position))]


# ---------------------------------------------------------------- LLM verdict cache
class PgCache:
    """tools.llm.JsonlCache's interface over the llm_cache table: everything is read once, puts write through."""

    def __init__(self):
        with engine().connect() as c:
            self._data = {k: v for k, v in c.execute(select(llm_cache.c.key, llm_cache.c.value))}
        self._lock = threading.Lock()

    def get(self, key):
        return self._data.get(key)

    def __contains__(self, key):
        return key in self._data

    def put(self, key, value) -> None:
        stmt = pg_insert(llm_cache).values(key=key, value=value)
        with self._lock:
            self._data[key] = value
            with engine().begin() as c:
                c.execute(stmt.on_conflict_do_update(index_elements=["key"], set_={"value": stmt.excluded.value}))


def import_llm_cache(entries: dict) -> None:
    """Bulk-load verdicts ({key: value}) into the cache table."""
    items = [{"key": k, "value": v} for k, v in entries.items()]
    with engine().begin() as c:
        for i in range(0, len(items), 1000):
            stmt = pg_insert(llm_cache).values(items[i:i + 1000])
            c.execute(stmt.on_conflict_do_update(index_elements=["key"], set_={"value": stmt.excluded.value}))


def llm_cache_items() -> list[tuple[str, object]]:
    with engine().connect() as c:
        return [(k, v) for k, v in c.execute(select(llm_cache.c.key, llm_cache.c.value).order_by(llm_cache.c.key))]


# ---------------------------------------------------------------- jobs and links
JOB_FIELDS = ("title", "company", "location", "posting", "notes", "apply_url", "contacts", "options", "edits", "added",
              "removed", "shorts", "base_version_id", "sent_version_id", "sent_at", "coverage", "headline")


class LinkTaken(Exception):
    def __init__(self, job_id: int):
        super().__init__(f"the link belongs to job {job_id}")
        self.job_id = job_id


def _links(c, job_ids) -> dict[int, list[dict]]:
    out: dict[int, list[dict]] = {}
    for r in c.execute(select(job_links).where(job_links.c.job_id.in_(job_ids)).order_by(job_links.c.id)):
        out.setdefault(r.job_id, []).append(_plain(r._mapping))
    return out


def list_jobs() -> list[dict]:
    """Every job, newest first, with its links and how many versions it has."""
    n_versions = (select(func.count()).where(resume_versions.c.job_id == jobs.c.id)
                  .scalar_subquery().label("n_versions"))
    with engine().connect() as c:
        out = [_plain(r._mapping) for r in c.execute(
            select(*(jobs.c[k] for k in ("id", "title", "company", "location", "apply_url", "sent_version_id",
                                         "sent_at", "coverage", "created_at", "updated_at")), n_versions)
            .order_by(jobs.c.id.desc()))]
        links = _links(c, [j["id"] for j in out])
        latest = _latest_applications(c, [j["id"] for j in out])
    for j in out:
        j["links"] = links.get(j["id"], [])
        j["application"] = latest.get(j["id"])
    return out


def get_job(job_id: int) -> dict | None:
    with engine().connect() as c:
        row = c.execute(select(jobs).where(jobs.c.id == job_id)).first()
        if row is None:
            return None
        job = _plain(row._mapping)
        job["links"] = _links(c, [job_id]).get(job_id, [])
        job["application"] = _latest_applications(c, [job_id]).get(job_id)
    return job


def create_job(link: dict | None = None, **fields) -> int:
    """A new job; `link` is {url, normalized_url, host}. Raises LinkTaken when another job has the link."""
    with engine().begin() as c:
        if link:
            _check_link(c, link["normalized_url"])
        job_id = c.execute(insert(jobs).values(**_job_values(fields)).returning(jobs.c.id)).scalar()
        if link:
            c.execute(insert(job_links).values(job_id=job_id, **link))
    return job_id


def _job_values(fields: dict) -> dict:
    unknown = set(fields) - set(JOB_FIELDS)
    if unknown:
        raise ValueError(f"unknown job fields: {', '.join(sorted(unknown))}")
    return fields


def update_job(job_id: int, **fields) -> None:
    with engine().begin() as c:
        c.execute(update(jobs).where(jobs.c.id == job_id).values(**_job_values(fields), updated_at=func.now()))


def set_coverage(job_id: int, coverage: dict) -> None:
    """Remember the last computed coverage for the jobs list (does not count as an edit)."""
    with engine().begin() as c:
        c.execute(update(jobs).where(jobs.c.id == job_id).values(coverage=coverage))


def set_guessed_headline(job_id: int, job_title: str, headline: str) -> None:
    """Keep the title the AI gave a job's resume, unless the user picked one or renamed the job while it was asked."""
    with engine().begin() as c:
        c.execute(update(jobs).where(jobs.c.id == job_id, jobs.c.title == job_title, jobs.c.headline == "")
                  .values(headline=headline))


def delete_job(job_id: int) -> None:
    with engine().begin() as c:
        c.execute(update(jobs).where(jobs.c.id == job_id).values(base_version_id=None, sent_version_id=None))
        c.execute(delete(jobs).where(jobs.c.id == job_id))


def _check_link(c, normalized_url: str) -> None:
    owner = c.execute(select(job_links.c.job_id).where(job_links.c.normalized_url == normalized_url)).scalar()
    if owner is not None:
        raise LinkTaken(owner)


def job_for_link(normalized_url: str) -> int | None:
    with engine().connect() as c:
        return c.execute(select(job_links.c.job_id).where(job_links.c.normalized_url == normalized_url)).scalar()


def add_link(job_id: int, url: str, normalized_url: str, host: str) -> dict:
    with engine().begin() as c:
        _check_link(c, normalized_url)
        row = c.execute(insert(job_links).values(job_id=job_id, url=url, normalized_url=normalized_url, host=host)
                        .returning(job_links)).first()
        c.execute(update(jobs).where(jobs.c.id == job_id).values(updated_at=func.now()))
    return _plain(row._mapping)


def delete_link(job_id: int, link_id: int) -> None:
    with engine().begin() as c:
        c.execute(delete(job_links).where(job_links.c.id == link_id, job_links.c.job_id == job_id))


def job_postings() -> list[dict]:
    """id, title, company, posting and created_at of every job (for duplicate detection)."""
    with engine().connect() as c:
        return [_plain(r._mapping) for r in c.execute(
            select(jobs.c.id, jobs.c.title, jobs.c.company, jobs.c.posting, jobs.c.created_at))]


# ---------------------------------------------------------------- saved resume versions
_VERSION_META = (resume_versions.c.id, resume_versions.c.job_id, resume_versions.c.content_id,
                 resume_versions.c.title, resume_versions.c.posting_keywords, resume_versions.c.saved_at)


def save_version(job_id: int, record: dict) -> dict:
    """Store a tools.repository.make_record record; saving the same content again only refreshes its time."""
    values = {"job_id": job_id, "content_id": record["id"], "title": record["title"], "posting": record["posting"],
              "posting_keywords": record["posting_keywords"], "resume": record["resume"]}
    if record.get("saved_at"):
        values["saved_at"] = dt.datetime.fromisoformat(record["saved_at"])
    stmt = pg_insert(resume_versions).values(**values)
    stmt = stmt.on_conflict_do_update(index_elements=["job_id", "content_id"],
                                      set_={"saved_at": stmt.excluded.saved_at})
    with engine().begin() as c:
        row = c.execute(stmt.returning(*_VERSION_META)).first()
    return _plain(row._mapping)


def list_versions(*, job_id: int | None = None, exclude_job: int | None = None,
                  with_resume: bool = False) -> list[dict]:
    """Saved versions, newest first, with their job's title, company and first link."""
    first_link = (select(job_links.c.url).where(job_links.c.job_id == resume_versions.c.job_id)
                  .order_by(job_links.c.id).limit(1).scalar_subquery().label("link"))
    cols = [*_VERSION_META, jobs.c.title.label("job_title"), jobs.c.company, first_link,
            (jobs.c.sent_version_id == resume_versions.c.id).label("sent")]
    if with_resume:
        cols += [resume_versions.c.resume, resume_versions.c.posting]
    q = select(*cols).join(jobs, jobs.c.id == resume_versions.c.job_id)
    if job_id is not None:
        q = q.where(resume_versions.c.job_id == job_id)
    if exclude_job is not None:
        q = q.where(resume_versions.c.job_id != exclude_job)
    with engine().connect() as c:
        return [_plain(r._mapping) for r in c.execute(q.order_by(resume_versions.c.saved_at.desc(),
                                                                 resume_versions.c.id.desc()))]


def get_version(version_id: int) -> dict | None:
    with engine().connect() as c:
        row = c.execute(select(resume_versions).where(resume_versions.c.id == version_id)).first()
    return _plain(row._mapping) if row else None


def delete_version(version_id: int) -> None:
    with engine().begin() as c:
        c.execute(delete(resume_versions).where(resume_versions.c.id == version_id))


# ---------------------------------------------------------------- applications (auto-apply)
APP_FIELDS = tuple(c.name for c in applications.columns if c.name not in ("id", "job_id", "created_at"))
_APP_LIST = tuple(c for c in applications.columns if c.name not in ("questions", "answers", "diagnosis", "fix"))


class ApplicationActive(Exception):
    """The job already has an application in progress (or, for a real send, one that was sent)."""

    def __init__(self, app_id: int | None, sent: bool = False):
        super().__init__(f"the job already has application {app_id}")
        self.app_id, self.sent = app_id, sent


def _latest_applications(c, job_ids) -> dict[int, dict]:
    """{job_id: {id, status}} of each job's newest application."""
    newest = (select(func.max(applications.c.id)).where(applications.c.job_id.in_(job_ids))
              .group_by(applications.c.job_id))
    rows = c.execute(select(applications.c.job_id, applications.c.id, applications.c.status)
                     .where(applications.c.id.in_(newest)))
    return {r.job_id: {"id": r.id, "status": r.status} for r in rows}


def _blocking(c, job_id: int, dry_run: bool):
    """The application that stops a new one for this job: one in progress, or (for a real send) one already sent."""
    statuses = ACTIVE if dry_run else (*ACTIVE, *SENT)
    return c.execute(select(applications.c.id, applications.c.status)
                     .where(applications.c.job_id == job_id, applications.c.status.in_(statuses))
                     .order_by(applications.c.id.desc()).limit(1)).first()


def create_application(job_id: int, version_id: int | None, *, mode: str, dry_run: bool, recipe: str = "",
                       batch: int | None = None, turn: int = BY_HAND) -> dict:
    """Queue an application. Raises ApplicationActive when the job has one in progress, or (unless `dry_run`) one
    that was sent. One of a batch may have no resume version yet."""
    try:
        with engine().begin() as c:
            row = _blocking(c, job_id, dry_run)
            if row is not None:
                raise ApplicationActive(row.id, sent=row.status in SENT)
            app_id = c.execute(insert(applications).values(job_id=job_id, version_id=version_id, mode=mode,
                                                           dry_run=dry_run, recipe=recipe, batch=batch, turn=turn)
                               .returning(applications.c.id)).scalar()
    except IntegrityError:  # another Send got in first
        with engine().connect() as c:
            row = _blocking(c, job_id, True)
        raise ApplicationActive(row.id if row else None) from None
    return get_application(app_id)


def next_batch() -> int:
    """The number a batch sent now gets: the newest batch's while the app still has work on it, so that what is added
    meanwhile joins it, else one more. An application that waits for the user is no such work."""
    with engine().connect() as c:
        newest = c.execute(select(func.max(applications.c.batch))).scalar()
        if newest is None:
            return 1
        busy = c.execute(select(applications.c.id).where(
            applications.c.batch == newest,
            applications.c.status.in_(("queued", "preparing", "approved", "submitting"))).limit(1)).first()
    return newest if busy else newest + 1


def _with_job(q):
    return q.add_columns(jobs.c.title.label("job_title"), jobs.c.company).join(jobs, jobs.c.id == applications.c.job_id)


def get_application(app_id: int) -> dict | None:
    with engine().connect() as c:
        row = c.execute(_with_job(select(applications)).where(applications.c.id == app_id)).first()
    return _plain(row._mapping) if row else None


def list_applications() -> list[dict]:
    """Every application, newest first, without its questions, answers, diagnosis and fix."""
    with engine().connect() as c:
        return [_plain(r._mapping) for r in c.execute(_with_job(select(*_APP_LIST)).order_by(applications.c.id.desc()))]


def update_application(app_id: int, **fields) -> None:
    """Change an application. Raises ApplicationActive when that would make a second one in progress for its job."""
    unknown = set(fields) - set(APP_FIELDS)
    if unknown:
        raise ValueError(f"unknown application fields: {', '.join(sorted(unknown))}")
    try:
        with engine().begin() as c:
            c.execute(update(applications).where(applications.c.id == app_id).values(**fields, updated_at=func.now()))
    except IntegrityError:
        raise ApplicationActive(None) from None


def claim_application() -> dict | None:
    """Take the next application for the worker: attended ones first, then approved ones (but not second tries), then
    the lowest turn, the oldest first.
    queued → preparing, approved → submitting; the heartbeat starts. Safe against a second worker."""
    with engine().begin() as c:
        row = c.execute(select(applications.c.id, applications.c.status)
                        .where(applications.c.status.in_(("queued", "approved")))
                        .order_by(applications.c.attended.desc(),
                                  ((applications.c.status == "approved") & (applications.c.turn < AGAIN)).desc(),
                                  applications.c.turn, applications.c.id)
                        .limit(1).with_for_update(skip_locked=True)).first()
        if row is None:
            return None
        c.execute(update(applications).where(applications.c.id == row.id).values(
            status="preparing" if row.status == "queued" else "submitting", heartbeat_at=func.now(),
            updated_at=func.now()))
    return get_application(row.id)


def stop_batch(batch: int) -> list[int]:
    """Cancel the batch's applications that wait for their turn; returns their ids. One the worker claims at this
    moment is either cancelled here or already started, and what has started is left to finish. That one gets the turn
    of a second try, so that it isn't given another when it fails."""
    a = applications.c
    with engine().begin() as c:
        cancelled = c.execute(update(applications).where(a.batch == batch, a.status.in_(("queued", "approved")))
                              .values(status="cancelled", waiting_for="", needs="", updated_at=func.now())
                              .returning(a.id)).scalars().all()
        c.execute(update(applications).where(a.batch == batch, a.status.in_(("preparing", "submitting")))
                  .values(turn=AGAIN))
    return list(cancelled)


def heartbeat(app_id: int) -> None:
    with engine().begin() as c:
        c.execute(update(applications).where(applications.c.id == app_id).values(heartbeat_at=func.now()))


def repair_stale(max_age: dt.timedelta) -> int:
    """Runs whose worker stopped (no heartbeat for `max_age`): preparing goes back to the queue; submitting becomes
    unsure, never sent again on its own. Returns how many were repaired."""
    stale = applications.c.heartbeat_at < func.now() - max_age
    with engine().begin() as c:
        n = c.execute(update(applications).where(applications.c.status == "preparing", stale)
                      .values(status="queued", waiting_for="", needs="", updated_at=func.now())).rowcount
        n += c.execute(update(applications).where(applications.c.status == "submitting", stale)
                       .values(status="unsure", waiting_for="", updated_at=func.now(),
                               needs="The app stopped while sending. Check whether it was sent.")).rowcount
    return n


def add_event(app_id: int, kind: str, message: str, shot: bytes | None = None) -> int:
    with engine().begin() as c:
        return c.execute(insert(application_events).values(application_id=app_id, kind=kind, message=message,
                                                           shot=shot).returning(application_events.c.id)).scalar()


def opened_today(recipe: str, besides: int) -> int:
    """How many applications other than `besides` had their form opened with this recipe in the last 24 hours."""
    e, a = application_events.c, applications.c
    with engine().connect() as c:
        return c.execute(select(func.count(e.application_id.distinct())).join_from(application_events, applications)
                         .where(a.recipe == recipe, a.id != besides, e.kind == "opened",
                                e.at > func.now() - dt.timedelta(hours=24))).scalar()


def list_events(app_id: int) -> list[dict]:
    """An application's events, oldest first: {id, at, kind, message, has_shot} (no image bytes)."""
    e = application_events.c
    with engine().connect() as c:
        return [_plain(r._mapping) for r in c.execute(
            select(e.id, e.at, e.kind, e.message, e.shot.is_not(None).label("has_shot"))
            .where(e.application_id == app_id).order_by(e.id))]


def event_shot(app_id: int, event_id: int) -> bytes | None:
    e = application_events.c
    with engine().connect() as c:
        return c.execute(select(e.shot).where(e.id == event_id, e.application_id == app_id)).scalar()


# ---------------------------------------------------------------- job feed
def load_feed() -> list[dict]:
    """Every posting in the feed's pool: {id, data (the job as a dict), tags, tag_key, status}."""
    with engine().connect() as c:
        return [dict(r._mapping) for r in c.execute(select(
            feed_postings.c.id, feed_postings.c.data, feed_postings.c.tags, feed_postings.c.tag_key,
            feed_postings.c.status))]


def feed_tag_keys() -> dict[str, str]:
    with engine().connect() as c:
        return dict(c.execute(select(feed_postings.c.id, feed_postings.c.tag_key)).all())


def save_feed(postings: dict[str, dict], tags: dict[str, tuple[list[str], str]], gone=()) -> None:
    """Write postings ({id: job as a dict}), new tags ({id: (keywords, tag_key)}) and delete the ids in `gone`.
    Statuses, and the tags of postings not in `tags`, are kept."""
    items = [{"id": k, "data": v} for k, v in postings.items()]
    with engine().begin() as c:
        if gone:
            c.execute(delete(feed_postings).where(feed_postings.c.id.in_(list(gone))))
        for i in range(0, len(items), 1000):
            stmt = pg_insert(feed_postings).values(items[i:i + 1000])
            c.execute(stmt.on_conflict_do_update(index_elements=["id"], set_={"data": stmt.excluded.data}))
        if tags:
            c.execute(update(feed_postings).where(feed_postings.c.id == bindparam("pid"))
                      .values(tags=bindparam("new_tags"), tag_key=bindparam("new_key")),
                      [{"pid": k, "new_tags": kws, "new_key": key} for k, (kws, key) in tags.items()])


def set_feed_status(posting_id: str, status: str) -> bool:
    """'saved', 'removed' or '' (neither). False when there is no such posting."""
    with engine().begin() as c:
        result = c.execute(update(feed_postings).where(feed_postings.c.id == posting_id)
                           .values(status=status, status_at=func.now() if status else None))
    return result.rowcount > 0


ALL_TABLES = (application_events, applications, job_links, resume_versions, jobs, parts, keyword_index, documents, llm_cache, profile_versions,
              feed_postings)


def clear_all() -> None:
    """Delete everything (import --replace, tests)."""
    global _data
    with engine().begin() as c:
        c.execute(update(jobs).values(base_version_id=None, sent_version_id=None))
        for t in ALL_TABLES:
            c.execute(delete(t))
    _data = Data()


def is_empty() -> bool:
    """True when nothing has been imported or created yet."""
    with engine().connect() as c:
        return not any(c.execute(select(t).limit(1)).first() for t in (parts, profile_versions, jobs, documents))
