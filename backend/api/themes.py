"""The resume themes: list, create, change, and delete or reset (backend/themes.py keeps them)."""
from __future__ import annotations

from flask import jsonify

from backend import themes
from backend.api import ApiError, body, bp


def _checked() -> dict:
    """The theme in the request, without what the app decides itself (its id, whose it is)."""
    data = body()
    theme = {k: data.get(k) for k in (*themes.FIELDS, "css")}
    if problems := themes.check(theme):
        raise ApiError(400, " ".join(problems))
    return theme


def _known(theme_id: str) -> dict:
    if theme_id not in themes.theme_ids():
        raise ApiError(404, "That theme was not found.")
    return themes.get_theme(theme_id)


@bp.get("/themes")
def list_themes():
    return jsonify(themes.all_themes())


@bp.post("/themes")
def create_theme():
    return jsonify(themes.create(_checked())), 201


@bp.put("/themes/<theme_id>")
def save_theme(theme_id: str):
    """Change a theme. A built-in one is changed in a copy of yours that takes its place."""
    _known(theme_id)
    return jsonify(themes.save(theme_id, _checked()))


@bp.delete("/themes/<theme_id>")
def remove_theme(theme_id: str):
    """Delete a theme of yours, or put a built-in one back as it came."""
    if not _known(theme_id)["own"]:
        raise ApiError(400, "That theme comes with the app and has no changes to undo.")
    themes.remove(theme_id)
    return "", 204
