"""The job record and the pool of postings: deduplicating merges across boards and pruning closed postings.

The pool is a plain {id: Job} dict here; backend/store.py keeps it in the feed_postings table.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone

from backend.feed.detect import (_norm_company, _norm_place, _norm_title, detect_category, detect_employment,
                                 detect_country, detect_language, detect_level, detect_min_years, detect_place,
                                 detect_work_model, detect_years)

PRUNE_DAYS = 60

UTC = timezone.utc


def now_utc() -> datetime:
    return datetime.now(UTC).replace(microsecond=0)


def iso(dt: datetime | None) -> str:
    return dt.astimezone(UTC).isoformat(timespec="seconds") if dt else ""


def parse_time(value) -> datetime | None:
    """ISO strings (with or without zone, with a trailing Z; else their leading date) or epoch milliseconds/seconds."""
    if value in (None, ""):
        return None
    if isinstance(value, (int, float)):
        secs = value / 1000 if value > 1e11 else value
        return datetime.fromtimestamp(secs, UTC)
    text = str(value).strip().replace("Z", "+00:00")
    for candidate in (text, text[:10]):  # the leading date of e.g. "2026-11-24IST09:39"
        try:
            dt = datetime.fromisoformat(candidate)
            break
        except ValueError:
            continue
    else:
        return None
    return dt if dt.tzinfo else dt.replace(tzinfo=UTC)


# ---------------------------------------------------------------- the job record
@dataclass
class Job:
    id: str
    source: str
    company: str
    title: str
    url: str
    location: str = ""
    description: str = ""
    posted_at: str = ""
    found_at: str = ""
    last_seen: str = ""
    language: str = ""
    seniority: str = ""
    work_model: str = ""
    employment_type: str = ""
    min_years: int | None = None
    category: str = ""
    city: str = ""
    region: str = ""
    country: str = ""
    also_at: list[dict] = field(default_factory=list)
    apply_url: str = ""  # the hiring system's application form, when the board says where it is

    @property
    def dedupe_key(self) -> str:
        return "|".join((_norm_title(self.title), _norm_company(self.company), _norm_place(self.location)))


def finish(job: Job, seen: datetime | None = None, *, work_model: str = "", employment: str = "",
           seniority: str = "") -> Job:
    """Fill the derived fields; values the source states win over detection."""
    seen = seen or now_utc()
    text = f"{job.title}\n{job.location}\n{job.description}"
    job.found_at = job.found_at or iso(seen)
    job.last_seen = iso(seen)
    job.language = job.language or detect_language(f"{job.title}\n{job.description}")
    job.work_model = work_model or job.work_model or detect_work_model(text)
    job.employment_type = employment or job.employment_type or detect_employment(text)
    if job.min_years is None:
        job.min_years = detect_min_years(job.description)
    most_years = max(detect_years(job.description), default=job.min_years)
    job.seniority = seniority or job.seniority or detect_level(job.title, most_years)
    return derive(job)


def derive(job: Job) -> Job:
    """Fields worked out from others; cheap, so redone on every load (older pools gain them too)."""
    job.category = detect_category(job.title)
    job.country = detect_country(job.location)
    job.city, job.region = detect_place(job.location) if job.country in ("Israel", "") else ("", "")
    return job


def merge(jobs: dict[str, Job], incoming: list[Job]) -> tuple[int, int]:
    """Add new jobs to `jobs` ({id: Job}) and refresh known ones. The same posting on two boards (same title, company
    and city) is kept once; the other copy is listed in `also_at`. Returns (added, updated)."""
    by_key = {j.dedupe_key: j for j in jobs.values()}
    added = updated = 0
    for new in incoming:
        old = jobs.get(new.id)
        if old is None:
            twin = by_key.get(new.dedupe_key)
            if twin is not None and twin.source != new.source:
                if not any(a.get("url") == new.url for a in twin.also_at):
                    twin.also_at.append({"source": new.source, "url": new.url, "id": new.id})
                twin.last_seen = max(twin.last_seen, new.last_seen)
                updated += 1
                continue
            jobs[new.id] = new
            by_key[new.dedupe_key] = new
            added += 1
        elif old.description and not new.description:  # listed without its text (LinkedIn): keep what was read
            old.last_seen = max(old.last_seen, new.last_seen)
            updated += 1
        else:
            new.found_at, new.also_at = old.found_at or new.found_at, old.also_at
            new.posted_at = new.posted_at or old.posted_at
            jobs[new.id] = new
            updated += 1
    return added, updated


def prune(jobs: dict[str, Job], now: datetime | None = None, days: int = PRUNE_DAYS,
          keep: set[str] = frozenset()) -> int:
    """Drop jobs no fetch has seen for `days` days (closed postings), except those in `keep` (e.g. saved)."""
    cutoff = (now or now_utc()) - timedelta(days=days)
    gone = [jid for jid, j in jobs.items()
            if jid not in keep and j.source != "manual" and (parse_time(j.last_seen) or cutoff) < cutoff]
    for jid in gone:
        del jobs[jid]
    return len(gone)


def job_from_dict(data: dict) -> Job:
    """A stored job; fields an older version wrote and this one dropped are ignored, derived fields are redone."""
    fields = set(Job.__dataclass_fields__)
    return derive(Job(**{k: v for k, v in data.items() if k in fields}))
