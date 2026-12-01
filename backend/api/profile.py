"""The profile: read, validate, save (each save is a version), list and restore versions."""
from __future__ import annotations

from flask import jsonify

from backend import store
from backend.api import ApiError, body, bp, found
from tools.profile_edit import validate_profile


@bp.get("/profile")
def get_profile():
    version_id, data = store.get_profile()
    return jsonify({"version_id": version_id, "data": data})


def _save(data, base_version_id, *, check_base: bool = True):
    problems = validate_profile(data)
    if problems:
        raise ApiError(400, "Fix these before saving.", problems=problems)
    try:
        version_id = store.save_profile(data, base_version_id, check_base=check_base)
    except store.StaleProfile:
        raise ApiError(409, "The profile was saved somewhere else since you opened it. Reload to see it.") from None
    return jsonify({"version_id": version_id, "data": data})


@bp.put("/profile")
def save_profile():
    data = body()
    return _save(data.get("data"), data.get("base_version_id"))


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
