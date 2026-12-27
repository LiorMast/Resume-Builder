"""Test the resume generator on real postings: build each posting's resume the way a tracked job gets it, and
measure how well the resumes fit (see `flask evaluate-resumes`)."""
from __future__ import annotations

import statistics
from collections import Counter
from collections.abc import Iterable

from backend.feed.filters import MIN_KEYWORDS
from backend.feed.pool import Job
from backend.resumes import allowed_statuses, generate
from tools.generate import backed_keywords, bullet_text, resume_slots

TECH_CATEGORIES = ("Software Development", "Data & AI", "DevOps & Infrastructure", "Testing & QA", "Security",
                   "IT & Support")


def evaluate(jobs: Iterable[Job], profile: dict, rows: list[dict], keywords, titles, options: dict) -> dict:
    """For postings naming at least MIN_KEYWORDS dictionary keywords:
    postings, coverage (median share of wanted keywords the resume shows), backed (median share the profile backs,
    as the feed score), lost (backed but not shown), unbacked (wanted, nothing backs), headlines, and repeated
    (bullets whose text already appears elsewhere in the same resume)."""
    backed = backed_keywords(profile, rows, allowed_statuses(options))
    coverage, scores = [], []
    lost, unbacked, headlines, repeated = Counter(), Counter(), Counter(), 0
    for job in jobs:
        r = generate(job.title, job.description, profile, rows, keywords, titles, options)
        wanted, shown = set(r["wanted"]), set(r["matched"])
        if len(wanted) < MIN_KEYWORDS:
            continue
        coverage.append(len(shown) / len(wanted))
        scores.append(len(wanted & backed) / len(wanted))
        lost.update((wanted & backed) - shown)
        unbacked.update(wanted - backed)
        headlines[r["title"]] += 1
        texts = [bullet_text(s["item"]) for s in resume_slots(r) if s["kind"] == "bullet"]
        repeated += len(texts) - len(set(texts))
    return {"postings": len(coverage), "coverage": statistics.median(coverage) if coverage else None,
            "backed": statistics.median(scores) if scores else None, "lost": lost, "unbacked": unbacked,
            "headlines": headlines, "repeated": repeated}
