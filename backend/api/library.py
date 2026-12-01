"""The library: every resume part (filtered and paged on the server) and the keyword index."""
from __future__ import annotations

from collections import Counter

from flask import jsonify, request

from backend import store
from backend.api import bp, found
from tools.keywords import CATEGORIES

PAGE_SIZE, MAX_PAGE_SIZE = 50, 200
FACETS = ("status", "section", "entity", "lang")


def _label(r: dict) -> str:
    return f"{r['label']}: {r['text']}" if r.get("label") else r["text"]


@bp.get("/parts")
def list_parts():
    """Parts matching every filter given: q (words in the text), status, section, entity, track, lang (any of
    each), kw (all of them). Facet counts are over all parts."""
    rows = store.data().rows
    args = request.args
    needle = args.get("q", "").casefold().strip()
    anyof = {k: set(args.getlist(k)) for k in (*FACETS, "track")}
    kws = set(args.getlist("kw"))
    shown = [r for r in rows
             if (not needle or needle in _label(r).casefold())
             and all(not anyof[k] or r[k] in anyof[k] for k in FACETS)
             and (not anyof["track"] or anyof["track"] & set(r["tracks"]))
             and kws <= set(r["keywords"])]
    size = min(max(args.get("page_size", PAGE_SIZE, type=int), 1), MAX_PAGE_SIZE)
    page = max(args.get("page", 1, type=int), 1)
    facets = {k: Counter(r[k] for r in rows if r[k]) for k in FACETS}
    facets["track"] = Counter(t for r in rows for t in r["tracks"])
    return jsonify({"total": len(shown), "page": page, "page_size": size,
                    "rows": shown[(page - 1) * size: page * size],
                    "facets": {k: dict(c.most_common()) for k, c in facets.items()}})


@bp.get("/parts/<part_id>")
def get_part(part_id: str):
    return jsonify(found(store.data().by_id.get(part_id), "That part"))


@bp.get("/keywords")
def list_keywords():
    return jsonify({"index": store.data().index, "categories": list(CATEGORIES)})
