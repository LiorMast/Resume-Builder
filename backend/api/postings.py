"""Reading a posting for the Add-job dialog: from a link, from pasted text, from a screenshot. Each answer says
which existing jobs it may duplicate."""
from __future__ import annotations

from flask import jsonify, request

from backend import store
from backend.api import ApiError, body, bp, text_field
from backend.postings import PostingError, fetch_posting, find_duplicates, guess_fields, normalize_url, ocr_image


def duplicates(normalized_url: str, text: str) -> dict:
    """{link: the job that already has this link, similar: jobs with near-identical posting text}."""
    link = None
    if normalized_url and (job_id := store.job_for_link(normalized_url)) is not None:
        job = store.get_job(job_id)
        link = {"id": job_id, "title": job["title"], "company": job["company"]}
    return {"link": link, "similar": find_duplicates(text, store.job_postings()) if text else []}


@bp.post("/postings/fetch")
def fetch():
    url = text_field(body(), "url")
    try:
        got = fetch_posting(url)
    except PostingError as e:
        raise ApiError(400, str(e)) from None
    return jsonify({**got, "duplicates": duplicates(got["normalized_url"], got["text"])})


@bp.post("/postings/guess")
def guess():
    data = body()
    url = text_field(data, "url")
    try:
        normalized = normalize_url(url)[0] if url else ""
    except PostingError as e:
        raise ApiError(400, str(e)) from None
    got = guess_fields(text_field(data, "text"))
    return jsonify({**got, "duplicates": duplicates(normalized, got["text"])})


@bp.post("/postings/ocr")
def ocr():
    image = request.files.get("image")
    if image is None:
        raise ApiError(400, "Send the screenshot as the 'image' file.")
    try:
        return jsonify(ocr_image(image.read()))
    except PostingError as e:
        raise ApiError(400, str(e)) from None
