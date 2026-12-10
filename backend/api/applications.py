"""Auto-apply: the field bank (and, from later tasks, sending, reviewing and tracking applications, site macros)."""
from __future__ import annotations

from flask import jsonify

from backend import store
from backend.api import ApiError, body, bp
from backend.apply import bank


def _profile() -> dict:
    return store.data().profile or {}


# ---------------------------------------------------------------- the field bank
@bp.get("/field-bank")
def get_field_bank():
    return jsonify({"fields": bank.views(bank.load(), _profile())})


@bp.put("/field-bank")
def put_field_bank():
    try:
        fields = bank.save(body().get("fields"))
    except ValueError as e:
        raise ApiError(400, str(e)) from None
    return jsonify({"fields": bank.views(fields, _profile())})
