"""Which pooled jobs to show and how well each fits: the search profile (roles and standing filters), the facet
panel, and the keyword score (the share of a posting's dictionary keywords the resume backs up, like an ATS check)."""
from __future__ import annotations

import re
from collections import Counter
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import datetime, timedelta
from functools import lru_cache

from backend.feed.detect import _HEB_CHAR, EMPLOYMENT, LEVEL_WORDS_RX, SENIORITY, WORK_MODELS, _norm_title
from backend.feed.pool import Job, iso, now_utc, parse_time
from tools.keywords import Keyword, tag_keywords
from tools.titles import TitleGroup, match_title

WINDOWS = {"today": 1, "three_days": 3, "week": 7, "two_weeks": 14, "month": 30, "all": None}
NEW_HOURS = 48

# ---------------------------------------------------------------- search profile
DEFAULT_PROFILE = {
    "roles": [],              # [{"name": str, "titles": [str], "active": bool}]
    "exclude_title": [],      # hide a job when its title has any of these
    "exclude_text": [],       # hide a job when its title or description has any of these
    "seniority": [],          # allowed SENIORITY values; empty = any. Jobs whose level is unknown always pass.
    "work_model": [],         # allowed WORK_MODELS; empty = any. Unknown passes.
    "employment_type": [],    # allowed EMPLOYMENT; empty = any. Unknown passes.
    "locations": [],          # location must contain one of these; empty = any. Unknown passes.
    "languages": [],          # 'en' / 'he'; empty = any
    "min_years": None,        # hide jobs that ask for fewer than this many years
    "max_years": None,        # hide jobs that ask for more than this many years
}


def _strings(value) -> list[str]:
    """Trimmed, non-empty strings, each once (case ignored), in their order."""
    seen, out = set(), []
    for v in value if isinstance(value, list) else []:
        if isinstance(v, str) and v.strip() and v.strip().lower() not in seen:
            seen.add(v.strip().lower())
            out.append(v.strip())
    return out


def _titles(value) -> list[str]:
    """A role's titles; one typed as "a, b, c" is three (job titles hardly ever hold a comma)."""
    return _strings([t for v in value if isinstance(v, str) for t in v.split(",")] if isinstance(value, list) else [])


def clean_profile(data) -> dict:
    """A search profile with every key: unknown keys dropped, values of the wrong type or outside the choices left
    out (roles need a name)."""
    data = data if isinstance(data, dict) else {}

    def years(key: str) -> int | None:
        v = data.get(key)
        return v if isinstance(v, int) and not isinstance(v, bool) and v > 0 else None

    choices = {"seniority": SENIORITY, "work_model": WORK_MODELS, "employment_type": EMPLOYMENT,
               "languages": ("en", "he")}
    return {
        "roles": [{"name": r["name"].strip(), "titles": _titles(r.get("titles")),
                   "active": r.get("active") is not False}
                  for r in data.get("roles") or [] if isinstance(r, dict) and isinstance(r.get("name"), str)
                  and r["name"].strip()],
        "exclude_title": _strings(data.get("exclude_title")),
        "exclude_text": _strings(data.get("exclude_text")),
        **{k: [v for v in _strings(data.get(k)) if v in allowed] for k, allowed in choices.items()},
        "locations": _strings(data.get("locations")),
        "min_years": years("min_years"),
        "max_years": years("max_years"),
    }


def suggest_titles(role: str, titles: list[TitleGroup]) -> list[str]:
    """The titles to look for in a role: those of its group in the title dictionary."""
    group = match_title(role, titles)
    return [group.name, *group.aliases] if group else [role]


# ---------------------------------------------------------------- filtering
def _phrase_pattern(phrase: str, extra_word: bool) -> str:
    words = [re.escape(w) for w in _norm_title(phrase).split()]
    if not words:
        return ""
    alts = [r"\s*".join(words)]
    if extra_word:
        alts += [r"\s*".join(words[:i]) + r"\W+\S+\s+" + r"\s*".join(words[i:]) for i in range(1, len(words))]
    body = "|".join(alts)
    if _HEB_CHAR.search(phrase):
        return rf"(?<![֐-׿\w])[והבלמשכ]?(?:{body})(?![֐-׿\w])"
    return rf"(?<![\w#+.])(?:{body})(?![\w#+])"


@lru_cache(maxsize=512)
def _phrases_rx(phrases: tuple[str, ...], extra_word: bool = False) -> re.Pattern | None:
    """Any of the phrases as whole words, or with `extra_word` also with one more word somewhere inside it ("Software
    Engineer" in "Software Networking Engineer"). Cached: every job of the pool is checked against the same few."""
    patterns = [p for phrase in phrases if (p := _phrase_pattern(phrase, extra_word))]
    return re.compile("|".join(patterns), re.I) if patterns else None


def _any_phrase(text: str, phrases: list[str]) -> str:
    """The first of the phrases the text has ('' when it has none)."""
    norm = _norm_title(text) if phrases else ""
    return next((p for p in phrases if (rx := _phrases_rx((p,))) and rx.search(norm)), "")


@lru_cache(maxsize=512)
def _role_rx(titles: tuple[str, ...]) -> re.Pattern | None:
    """A role's titles, whatever level they name."""
    return _phrases_rx(tuple(LEVEL_WORDS_RX.sub(" ", t) for t in titles), extra_word=True)


def matched_role(job: Job, profile: dict) -> str:
    """Name of the first active role whose title list matches the job title, give or take one word inside ('' when
    none)."""
    title = _norm_title(job.title)
    for role in profile.get("roles", []):
        rx = _role_rx((role.get("name", ""), *role.get("titles", []))) if role.get("active", True) else None
        if rx and rx.search(title):
            return role.get("name", "")
    return ""


def has_active_roles(profile: dict) -> bool:
    return any(r.get("active", True) for r in profile.get("roles", []))


def why_hidden(job: Job, profile: dict) -> str:
    """'' when the job fits the profile, otherwise a short reason."""
    if has_active_roles(profile) and not matched_role(job, profile):
        return "title matches no role"
    if hit := _any_phrase(job.title, profile.get("exclude_title", [])):
        return f"title has “{hit}”"
    if hit := _any_phrase(f"{job.title}\n{job.description}", profile.get("exclude_text", [])):
        return f"text has “{hit}”"
    for name in ("seniority", "work_model", "employment_type"):
        allowed, value = profile.get(name) or [], getattr(job, name)
        if allowed and value and value not in allowed:
            return f"{name.replace('_', ' ')} is {value}"
    langs = profile.get("languages") or []
    if langs and job.language not in langs:
        return f"language is {job.language}"
    places = [p.lower() for p in profile.get("locations") or [] if p.strip()]
    if places and job.location:
        loc = job.location.lower()
        remote_ok = "remote" in places and job.work_model == "remote"
        if not remote_ok and not any(p in loc for p in places):
            return f"location is {job.location}"
    if job.min_years is not None:
        lo, hi = profile.get("min_years"), profile.get("max_years")
        if hi and job.min_years > int(hi):
            return f"asks for {job.min_years}+ years"
        if lo and job.min_years < int(lo):
            return f"asks for only {job.min_years} years"
    return ""


def in_window(job: Job, window: str, now: datetime | None = None) -> bool:
    days = WINDOWS.get(window)
    if days is None:
        return True
    when = parse_time(job.posted_at) or parse_time(job.found_at)
    return when is None or when >= (now or now_utc()) - timedelta(days=days)


def is_new(job: Job, now: datetime | None = None) -> bool:
    found = parse_time(job.found_at)
    return bool(found and found >= (now or now_utc()) - timedelta(hours=NEW_HOURS))


# ---------------------------------------------------------------- scoring
@dataclass
class Score:
    percent: int | None      # None: the posting names too few dictionary keywords to judge
    tier: str                # high / good / low / unknown
    matched: list[str]
    missing: list[str]
    role: str = ""

    @property
    def recommended(self) -> bool:
        return self.tier == "high" and bool(self.role)


MIN_KEYWORDS = 3
TIERS = ((60, "high"), (35, "good"), (0, "low"))


def tag_jobs(jobs, keywords: list[Keyword]) -> dict[str, list[str]]:
    """Dictionary keywords per job id; the skills filter and the score both use them."""
    return {j.id: tag_keywords(f"{j.title}\n{j.description}", keywords) for j in jobs}


def score_job(job: Job, keywords: list[Keyword], mine: set[str], profile: dict | None = None,
              tags: list[str] | None = None) -> Score:
    """Share of the posting's dictionary keywords the resume backs up (like an ATS keyword check)."""
    wanted = set(tags if tags is not None else tag_keywords(f"{job.title}\n{job.description}", keywords))
    matched, missing = sorted(wanted & mine), sorted(wanted - mine)
    role = matched_role(job, profile) if profile else ""
    if len(wanted) < MIN_KEYWORDS:
        return Score(None, "unknown", matched, missing, role)
    pct = round(100 * len(matched) / len(wanted))
    tier = next(name for floor, name in TIERS if pct >= floor)
    return Score(pct, tier, matched, missing, role)



# ---------------------------------------------------------------- facets: the feed's filter panel
# Within a facet the choices are alternatives (Python OR Java); across facets all must hold (junior AND remote).
FACET_FIELDS = {"source": "source", "language": "language", "category": "category", "level": "seniority",
                "country": "country", "region": "region", "city": "city", "job_type": "employment_type",
                "work_model": "work_model"}
STATED_BY_POSTING = ("level", "country", "region", "city", "job_type", "work_model")  # a posting may leave these out
DEFAULT_FACETS = {"window": "two_weeks", "query": "", **{f: [] for f in FACET_FIELDS}, "country": ["Israel"],
                  "skills": [], "skills_mode": "any", "years_min": None, "years_max": None, "keep_unknown": True}


def clean_facets(facets: dict | None) -> dict:
    """All keys present, unknown keys dropped (presets saved by older versions still load)."""
    out = {k: (list(v) if isinstance(v, list) else v) for k, v in DEFAULT_FACETS.items()}
    for k, v in (facets or {}).items():
        if k not in out:
            continue
        if isinstance(DEFAULT_FACETS[k], list):
            out[k] = [x for x in (v or []) if isinstance(x, str)]
        elif k in ("years_min", "years_max"):
            out[k] = int(v) if isinstance(v, (int, float)) and not isinstance(v, bool) else None
        else:
            out[k] = v
    if out["window"] not in WINDOWS:
        out["window"] = DEFAULT_FACETS["window"]
    if out["skills_mode"] not in ("any", "all"):
        out["skills_mode"] = "any"
    out["keep_unknown"] = bool(out["keep_unknown"])
    out["query"] = str(out["query"] or "")
    return out


def active_facets(facets: dict) -> dict:
    """The facets that narrow the feed (differ from the defaults), for 'clear' chips and counts."""
    facets = clean_facets(facets)
    return {k: v for k, v in facets.items()
            if k not in ("skills_mode", "keep_unknown") and v != DEFAULT_FACETS[k]}


def passes(job: Job, facets: dict, skills: set[str], *, skip: str = "") -> bool:
    """Does the job meet every facet (except `skip`, used to count a facet's own choices)?"""
    keep_unknown = facets["keep_unknown"]
    for name, attr in FACET_FIELDS.items():
        wanted = facets[name]
        if name == skip or not wanted:
            continue
        value = getattr(job, attr)
        if not value and name in STATED_BY_POSTING:
            if keep_unknown:
                continue
            return False
        if value not in wanted:
            return False
    if skip != "skills" and facets["skills"]:
        want = set(facets["skills"])
        if not (want <= skills if facets["skills_mode"] == "all" else want & skills):
            return False
    lo, hi = facets["years_min"], facets["years_max"]
    if skip != "years" and (lo is not None or hi is not None):
        if job.min_years is None:
            if not keep_unknown:
                return False
        elif (lo is not None and job.min_years < lo) or (hi is not None and job.min_years > hi):
            return False
    q = facets["query"].strip().lower()
    if q and q not in f"{job.title}\n{job.company}\n{job.location}\n{job.description}".lower():
        return False
    return True


def candidates(jobs: Iterable[Job], profile: dict, status: dict[str, str], *, show: str = "feed",
               window: str = "two_weeks", now: datetime | None = None) -> list[Job]:
    """The jobs the facets work on. `status` is {job id: 'saved' | 'removed'}.

    show: 'feed' (fits the search profile, not removed), 'new' (the same, found in the last NEW_HOURS), 'saved',
    'removed', or 'all' (ignores the profile). Saved and removed lists ignore the time window.
    """
    now = now or now_utc()
    out = []
    for job in jobs:
        state = status.get(job.id, "")
        if show in ("feed", "new") and (state == "removed" or why_hidden(job, profile)):
            continue
        if show == "new" and not is_new(job, now):
            continue
        if show in ("saved", "removed"):
            if state != show:
                continue
        elif not in_window(job, window, now):
            continue
        out.append(job)
    return out


def feed(jobs: Iterable[Job], profile: dict, keywords: list[Keyword], mine: set[str], status: dict[str, str],
         facets: dict | None = None, *, show: str = "feed", sort: str = "match", now: datetime | None = None,
         tags: dict[str, list[str]] | None = None) -> list[tuple[Job, Score]]:
    """The jobs to show, scored and sorted. sort: 'match' (score, then newest), 'newest' or 'fewest_years'."""
    facets = clean_facets(facets)
    base = candidates(jobs, profile, status, show=show, window=facets["window"], now=now)
    if tags is None:
        tags = tag_jobs(base, keywords)
    out = [(j, score_job(j, keywords, mine, profile, tags.get(j.id, []))) for j in base
           if passes(j, facets, set(tags.get(j.id, [])))]

    def when(j: Job) -> str:
        return iso(parse_time(j.posted_at) or parse_time(j.found_at))

    if sort == "newest":
        out.sort(key=lambda js: when(js[0]), reverse=True)
    elif sort == "fewest_years":
        out.sort(key=lambda js: when(js[0]), reverse=True)
        out.sort(key=lambda js: js[0].min_years if js[0].min_years is not None else 99)
    else:
        out.sort(key=lambda js: (js[1].percent if js[1].percent is not None else -1, when(js[0])), reverse=True)
    return out


def facet_counts(jobs: list[Job], facets: dict, tags: dict[str, list[str]]) -> dict[str, Counter]:
    """For each facet, how many jobs each choice would show given the other facets."""
    facets = clean_facets(facets)
    skills = {j.id: set(tags.get(j.id, [])) for j in jobs}
    counts = {name: Counter(getattr(j, attr) for j in jobs if passes(j, facets, skills[j.id], skip=name))
              for name, attr in FACET_FIELDS.items()}
    counts["skills"] = Counter(k for j in jobs if passes(j, facets, skills[j.id], skip="skills") for k in skills[j.id])
    counts["years"] = Counter(j.min_years for j in jobs if passes(j, facets, skills[j.id], skip="years"))
    return counts
