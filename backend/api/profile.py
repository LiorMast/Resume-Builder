"""The profile: read, validate, save (each save is a version), list and restore versions, draft additions."""
from __future__ import annotations

import datetime as dt

from flask import jsonify

from backend import store
from backend.api import ApiError, body, bp, found, llm_call, text_field
from tools.llm import draft_profile_additions
from tools.profile_edit import validate_profile

# Saves from the editor this close together share history: one checkpoint per window, plus the newest.
MERGE_SAVES_WITHIN = dt.timedelta(minutes=10)
DRAFT_TEXT_LIMIT = 20_000


@bp.get("/profile")
def get_profile():
    version_id, data = store.get_profile()
    return jsonify({"version_id": version_id, "data": data})


def _save(data, base_version_id, *, check_base: bool = True, merge_within: dt.timedelta | None = None):
    problems = validate_profile(data)
    if problems:
        raise ApiError(400, "Fix these before saving.", problems=problems)
    try:
        version_id = store.save_profile(data, base_version_id, check_base=check_base, merge_within=merge_within)
    except store.StaleProfile:
        raise ApiError(409, "The profile was saved somewhere else since you opened it. Reload to see it.") from None
    return jsonify({"version_id": version_id, "data": data})


@bp.put("/profile")
def save_profile():
    data = body()
    return _save(data.get("data"), data.get("base_version_id"), merge_within=MERGE_SAVES_WITHIN)


@bp.post("/profile/validate")
def validate():
    return jsonify({"problems": validate_profile(body().get("data"))})


@bp.get("/profile/versions")
def versions():
    return jsonify(store.profile_versions_list())


@bp.get("/profile/versions/<int:version_id>")
def version(version_id: int):
    return jsonify({"id": version_id, "data": found(store.profile_version(version_id), "That version")})


@bp.post("/profile/versions/<int:version_id>/restore")
def restore(version_id: int):
    """Save an older version again as the newest."""
    return _save(found(store.profile_version(version_id), "That version"), None, check_base=False)


@bp.post("/profile/draft")
def draft():
    """Facts, entries and skills the AI finds in pasted text, for the user to pick from. Nothing is saved."""
    data = body()
    text = text_field(data, "text")
    if not text:
        raise ApiError(400, "Paste some text to draft from.")
    if len(text) > DRAFT_TEXT_LIMIT:
        raise ApiError(400, f"That text is too long: paste at most {DRAFT_TEXT_LIMIT:,} characters at a time.")
    _, profile = store.get_profile()
    if not profile:
        raise ApiError(409, "There is no profile yet: import your files first (flask import-files).")
    result, _usage = llm_call(text_field(data, "provider"),
                              lambda client: draft_profile_additions(client, profile, text, cache=store.PgCache()))
    return jsonify(result)
