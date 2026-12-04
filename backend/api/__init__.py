"""The JSON API under /api. Each module adds its routes to the one blueprint."""
from __future__ import annotations

from flask import Blueprint, jsonify, request

bp = Blueprint("api", __name__, url_prefix="/api")


class ApiError(Exception):
    """An error the user can act on: becomes {"error": message, ...extra} with the given status."""

    def __init__(self, status: int, message: str, **extra):
        super().__init__(message)
        self.status, self.message, self.extra = status, message, extra


@bp.errorhandler(ApiError)
def _api_error(e: ApiError):
    return jsonify(error=e.message, **e.extra), e.status


def body() -> dict:
    """The request's JSON object ({} when there is none)."""
    data = request.get_json(silent=True)
    if data is None:
        return {}
    if not isinstance(data, dict):
        raise ApiError(400, "Expected a JSON object.")
    return data


def found(value, what: str = "That item"):
    """`value`, or a 404 when it is None."""
    if value is None:
        raise ApiError(404, f"{what} was not found.")
    return value


def text_field(data: dict, key: str, default: str = "") -> str:
    value = data.get(key, default)
    if not isinstance(value, str):
        raise ApiError(400, f"'{key}' must be text.")
    return value.strip()


from backend.api import feed, jobs, library, postings, profile, settings, versions  # noqa: E402,F401
