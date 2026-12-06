"""The feed's data in the database: the pool of postings with what you did with each, the search profile, the
companies you follow, saved filter sets, and refreshing the pool from the job boards."""
from __future__ import annotations

import hashlib
import json
from dataclasses import asdict
from pathlib import Path

from backend import store
from backend.feed import boards
from backend.feed.boards import Fetch, clean_companies, fetch_all, is_enabled
from backend.feed.filters import clean_facets, clean_profile
from backend.feed.pool import Job, iso, job_from_dict, merge, now_utc, prune
from tools.keywords import tag_keywords

# Companies hiring in Israel whose public job board answered when the list was made (December 2026): Israeli companies,
# and others with at least 5% of their open jobs in Israel.
DEFAULT_COMPANIES = Path(__file__).with_name("companies.json")


def load_pool() -> tuple[dict[str, Job], dict[str, str], dict[str, list[str]]]:
    """({id: Job}, {id: 'saved' | 'removed'}, {id: the posting's dictionary keywords, as found by save_pool})."""
    rows = store.load_feed()
    return ({r["id"]: job_from_dict(r["data"]) for r in rows}, {r["id"]: r["status"] for r in rows if r["status"]},
            {r["id"]: list(r["tags"]) for r in rows})


def _tag_key(job: Job, dictionary: str) -> str:
    text = hashlib.sha1(f"{job.title}\n{job.description}".encode()).hexdigest()[:12]
    return f"{dictionary}:{text}"


def save_pool(jobs: dict[str, Job], gone=()) -> None:
    """Store the pool. A posting is tagged with dictionary keywords only when its text or the dictionary changed
    since it was last tagged (tagging takes tens of milliseconds a posting)."""
    d = store.data()
    dictionary = hashlib.sha1(json.dumps(store.get_doc("keywords", {}), sort_keys=True).encode()).hexdigest()[:12]
    stored = store.feed_tag_keys()
    tags = {}
    for jid, job in jobs.items():
        key = _tag_key(job, dictionary)
        if stored.get(jid) != key:
            tags[jid] = (tag_keywords(f"{job.title}\n{job.description}", d.keywords), key)
    store.save_feed({jid: asdict(j) for jid, j in jobs.items()}, tags, gone)


def add_jobs(incoming: list[Job]) -> tuple[int, int]:
    """Merge postings into the pool (a posting already there under another board is kept once). (added, updated)."""
    jobs, _, _ = load_pool()
    counts = merge(jobs, incoming)
    save_pool(jobs)
    return counts


def profile() -> dict:
    return clean_profile(store.get_doc("feed_profile"))


def save_profile(data) -> dict:
    cleaned = clean_profile(data)
    store.put_doc("feed_profile", cleaned)
    return cleaned


def companies() -> list[dict]:
    """The followed companies; until a list is saved, DEFAULT_COMPANIES."""
    saved = store.get_doc("feed_companies")
    return clean_companies(saved if saved is not None else json.loads(DEFAULT_COMPANIES.read_text(encoding="utf-8")))


def save_companies(data) -> list[dict]:
    cleaned = clean_companies(data if isinstance(data, list) else [])
    store.put_doc("feed_companies", cleaned)
    return cleaned


def presets() -> dict[str, dict]:
    data = store.get_doc("feed_presets", {})
    return {name: clean_facets(f) for name, f in data.items()} if isinstance(data, dict) else {}


def save_preset(name: str, facets: dict) -> dict[str, dict]:
    saved = {**presets(), name.strip(): clean_facets(facets)}
    store.put_doc("feed_presets", saved)
    return saved


def delete_preset(name: str) -> dict[str, dict]:
    saved = {k: v for k, v in presets().items() if k != name}
    store.put_doc("feed_presets", saved)
    return saved


def last_fetch() -> dict:
    """{fetched_at, errors: {company: message}} of the last refresh."""
    return {"fetched_at": "", "errors": {}, **(store.get_doc("feed_fetch") or {})}


def refresh(fetch: Fetch | None = None) -> dict:
    """Fetch every followed company, merge into the pool, drop closed postings (not saved or hand-added ones), save.
    Returns a summary: fetched, added, updated, pruned, total, errors."""
    jobs, status, _ = load_pool()
    seen = now_utc()
    known = set(jobs) | {a["id"] for j in jobs.values() for a in j.also_at if a.get("id")}
    incoming, errors = fetch_all([c for c in companies() if is_enabled(c)], fetch or boards.http_get, seen=seen,
                                 known=known)
    added, updated = merge(jobs, incoming)
    before = set(jobs)
    pruned = prune(jobs, seen, keep={jid for jid, s in status.items() if s == "saved"})
    save_pool(jobs, gone=before - set(jobs))
    store.put_doc("feed_fetch", {"fetched_at": iso(seen), "errors": errors})
    return {"fetched": len(incoming), "added": added, "updated": updated, "pruned": pruned, "errors": errors,
            "total": len(jobs)}
