"""The job feed: search the pool with the facet panel, fetch from the job boards, save or remove postings, the search
assistant, saved filter sets, and the job search setup (roles and filters, followed companies).

"Tailor resume" needs no route of its own: the page creates a tracker job with POST /api/jobs.
"""
from __future__ import annotations

from dataclasses import asdict

from flask import jsonify, request

from backend import store
from backend.api import ApiError, body, bp, text_field
from backend.feed import data
from backend.feed.boards import ATS, ATS_HELP, board_url, is_enabled, manual_job
from backend.feed.filters import (active_facets, candidates, clean_facets, facet_counts, feed, has_active_roles,
                                  is_new, suggest_titles, why_hidden)
from backend.feed.query import apply_query, parse_query
from tools.generate import backed_keywords

PER_PAGE = 20
SHOWS = ("new", "feed", "saved", "removed", "all")
SORTS = ("match", "newest", "fewest_years")
STATUSES = ("saved", "removed")


def _choice(value, choices: tuple[str, ...], what: str) -> str:
    if value not in choices:
        raise ApiError(400, f"'{what}' must be one of: {', '.join(choices)}.")
    return value


@bp.post("/feed/search")
def feed_search():
    req = body()
    show = _choice(req.get("show", "feed"), SHOWS, "show")
    sort = _choice(req.get("sort", "match"), SORTS, "sort")
    page = req.get("page", 0)
    if not isinstance(page, int) or isinstance(page, bool) or page < 0:
        raise ApiError(400, "'page' must be a whole number.")
    facets = clean_facets(req.get("facets") if isinstance(req.get("facets"), dict) else None)

    jobs, status, tags = data.load_pool()
    profile, d = data.profile(), store.data()
    mine = backed_keywords(d.profile, d.rows)
    base = candidates(jobs.values(), profile, status, show=show, window=facets["window"])
    counts = facet_counts(base, facets, tags)
    results = feed(jobs.values(), profile, d.keywords, mine, status, facets, show=show, sort=sort, tags=tags)
    n_pages = max(1, -(-len(results) // PER_PAGE))
    page = min(page, n_pages - 1)
    years = counts.pop("years")
    return jsonify({
        "results": [{"job": {**asdict(job), "is_new": is_new(job)},
                     "score": {**asdict(sc), "recommended": sc.recommended}, "status": status.get(job.id, "")}
                    for job, sc in results[page * PER_PAGE:(page + 1) * PER_PAGE]],
        "total": len(results), "base_total": len(base), "page": page, "n_pages": n_pages,
        "hidden": sum(1 for j in jobs.values() if why_hidden(j, profile)) if show in ("feed", "new") else 0,
        "counts": {name: dict(c) for name, c in counts.items()},
        "years": {"stated": sum(n for y, n in years.items() if y is not None), "unknown": years.get(None, 0)},
        "facets": facets, "active": list(active_facets(facets)),
        "pool_size": len(jobs), "n_companies": sum(1 for c in data.companies() if is_enabled(c)),
        **data.last_fetch(), "has_roles": has_active_roles(profile), "can_score": bool(mine),
    })


@bp.post("/feed/fetch")
def feed_fetch():
    """Start fetching from the job boards in the background (or join the fetch already running)."""
    if not any(is_enabled(c) for c in data.companies()):
        raise ApiError(400, "Add the companies you want to follow on the Job search setup page first.")
    return jsonify(data.start_refresh()), 202


@bp.get("/feed/fetch")
def feed_fetch_status():
    return jsonify(data.fetch_status())


@bp.post("/feed/manual")
def feed_add_manual():
    req = body()
    title = text_field(req, "title")
    if not title:
        raise ApiError(400, "A job title is needed.")
    job = manual_job(title, text_field(req, "company"), text_field(req, "url"), text_field(req, "location"),
                     text_field(req, "description"))
    added, _ = data.add_jobs([job])
    return jsonify({"id": job.id, "added": bool(added)}), 201


@bp.post("/feed/status")
def feed_set_status():
    req = body()
    posting_id = text_field(req, "id")
    status = req.get("status") or ""
    if status and status not in STATUSES:
        raise ApiError(400, "'status' must be saved, removed or null.")
    if not store.set_feed_status(posting_id, status):
        raise ApiError(404, "That posting was not found.")
    return jsonify({"id": posting_id, "status": status})


@bp.post("/feed/parse-query")
def feed_parse():
    req = body()
    facets = clean_facets(req.get("facets") if isinstance(req.get("facets"), dict) else None)
    parsed = parse_query(text_field(req, "text"), store.data().keywords)
    if parsed["facets"]:
        facets = apply_query(facets, parsed, fresh=bool(req.get("fresh")))
    return jsonify({"facets": facets, "applied": parsed["facets"], "leftover": parsed["leftover"]})


# ---------------------------------------------------------------- saved filter sets
@bp.get("/feed/presets")
def feed_get_presets():
    return jsonify(data.presets())


@bp.put("/feed/presets")
def feed_put_preset():
    req = body()
    name = text_field(req, "name")
    if not name:
        raise ApiError(400, "Give the filter set a name.")
    return jsonify(data.save_preset(name, req.get("facets") if isinstance(req.get("facets"), dict) else {}))


@bp.delete("/feed/presets")
def feed_delete_preset():
    return jsonify(data.delete_preset(request.args.get("name", "")))


# ---------------------------------------------------------------- job search setup
@bp.get("/feed/profile")
def feed_get_profile():
    return jsonify(data.profile())


@bp.put("/feed/profile")
def feed_put_profile():
    return jsonify(data.save_profile(body()))


def _companies(companies: list[dict]):
    """The followed companies, with each hiring system and where to find its board name."""
    return jsonify({"companies": companies, "systems": [{"ats": a, "help": ATS_HELP[a]} for a in ATS]})


@bp.get("/feed/companies")
def feed_get_companies():
    return _companies(data.companies())


@bp.put("/feed/companies")
def feed_put_companies():
    companies = body().get("companies")
    if not isinstance(companies, list):
        raise ApiError(400, "'companies' must be a list.")
    return _companies(data.save_companies(companies))


@bp.post("/feed/companies")
def feed_add_company():
    """Follow one more company (from a pasted job link's board)."""
    req = body()
    ats, board = text_field(req, "ats"), text_field(req, "board")
    if ats not in ATS:
        raise ApiError(400, f"'ats' must be one of: {', '.join(ATS)}.")
    if not board:
        raise ApiError(400, "The board name is needed.")
    try:
        board_url(ats, board)
    except ValueError as e:
        raise ApiError(400, str(e)) from None
    return _companies(data.add_company({"ats": ats, "board": board, "company": text_field(req, "company"),
                                        "url": text_field(req, "url")}))


@bp.post("/feed/boards/suggest")
def feed_suggest_board():
    """The job board a pasted job link comes from, when the feed does not follow it yet (null otherwise)."""
    req = body()
    return jsonify({"suggestion": data.suggest_board(text_field(req, "url"), text_field(req, "company"))})


@bp.post("/feed/boards/skip")
def feed_skip_board():
    """Stop offering a board (its suggestion's key)."""
    key = text_field(body(), "key")
    if not key:
        raise ApiError(400, "The board's key is needed.")
    data.skip_board(key)
    return jsonify({"key": key})


@bp.get("/feed/suggest-titles")
def feed_titles():
    role = request.args.get("role", "").strip()
    if not role:
        raise ApiError(400, "Name the role.")
    return jsonify(suggest_titles(role, store.data().titles))
