"""The feed's data in the database: the pool of postings with what you did with each, the search profile, the
companies you follow, saved filter sets, and refreshing the pool from the job boards."""
from __future__ import annotations

import hashlib
import json
import logging
import threading
from dataclasses import asdict
from pathlib import Path

from backend import store
from backend.feed import boards, discover
from backend.feed.boards import Fetch, Progress, clean_companies, fetch_all, is_enabled
from backend.feed.filters import clean_facets, clean_profile
from backend.feed.pool import Job, iso, job_from_dict, merge, now_utc, prune
from tools.keywords import tag_keywords

# Companies hiring in Israel whose public job board answered when the list was made (December 2026): Israeli companies,
# and others with at least 5% of their open jobs in Israel. Workday boards are read in Israel only, so a company there is
# listed for its number of jobs in Israel (7 or more), whatever their share.
DEFAULT_COMPANIES = Path(__file__).with_name("companies.json")
log = logging.getLogger(__name__)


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


def add_company(entry: dict) -> list[dict]:
    """Follow one more company (kept once: a board already followed is not added again); the list as saved."""
    followed = companies()
    if any(discover.board_keys(entry["ats"], entry["board"]) & discover.board_keys(c["ats"], c["board"])
           for c in followed):
        return followed
    return save_companies([*followed, entry])


def skipped_boards() -> list[str]:
    """The boards (discover's keys) the user asked not to be offered again."""
    saved = store.get_doc("feed_board_skips", [])
    return saved if isinstance(saved, list) else []


def skip_board(key: str) -> None:
    store.put_doc("feed_board_skips", sorted({*skipped_boards(), key}))


def suggest_board(url: str, company: str = "") -> dict | None:
    """The board a job link comes from, when the feed does not follow it yet and the user did not skip it."""
    found = discover.suggest_board(url, company)
    return found if found and discover.is_new(found, companies(), skipped_boards()) else None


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


def refresh(fetch: Fetch | None = None, progress: Progress = lambda done, total, current: None) -> dict:
    """Fetch every followed company, merge into the pool, drop closed postings (not saved or hand-added ones), save.
    Returns a summary: fetched, added, updated, pruned, total, errors. `progress` is fetch_all's."""
    jobs, status, _ = load_pool()
    seen = now_utc()
    known = set(jobs) | {a["id"] for j in jobs.values() for a in j.also_at if a.get("id")}
    incoming, errors = fetch_all([c for c in companies() if is_enabled(c)], fetch or boards.http_get, seen=seen,
                                 known=known, progress=progress)
    added, updated = merge(jobs, incoming)
    before = set(jobs)
    pruned = prune(jobs, seen, keep={jid for jid, s in status.items() if s == "saved"})
    save_pool(jobs, gone=before - set(jobs))
    store.put_doc("feed_fetch", {"fetched_at": iso(seen), "errors": errors})
    return {"fetched": len(incoming), "added": added, "updated": updated, "pruned": pruned, "errors": errors,
            "total": len(jobs)}


# ---------------------------------------------------------------- refreshing in the background
# A fetch takes a minute or more (LinkedIn's pages are read a few seconds apart), so it runs on its own thread and
# the page asks how far it got. One runs at a time; the last one's summary (or error) stays until the next starts.
_run_lock = threading.Lock()
_run = {"running": False, "done": 0, "total": 0, "current": [], "result": None, "error": ""}


def fetch_status() -> dict:
    """{running, done, total (companies), current (the companies being read), result (refresh's summary of the
    last run), error}."""
    with _run_lock:
        return dict(_run)


def _progress(done: int, total: int, current: list[str]) -> None:
    with _run_lock:
        _run.update(done=done, total=total, current=current)


def _refresh_in_background() -> None:
    try:
        result, error = refresh(progress=_progress), ""
    except Exception as e:  # noqa: BLE001 (shown on the page instead of lost on a thread)
        log.exception("Fetching the job feed failed")
        result, error = None, f"Fetching failed: {e}"
    with _run_lock:
        _run.update(running=False, current=[], result=result, error=error)


def start_refresh() -> dict:
    """Start refresh() on a thread unless one is running; the status after starting."""
    with _run_lock:
        if not _run["running"]:
            _run.update(running=True, done=0, total=0, current=[], result=None, error="")
            threading.Thread(target=_refresh_in_background, name="feed-refresh", daemon=True).start()
        return dict(_run)
