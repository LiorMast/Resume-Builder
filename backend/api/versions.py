"""Saved resume versions: save, list (the Resumes page), view, delete, download (.docx / .pdf / .md)."""
from __future__ import annotations

import io
import re

from flask import jsonify, request, send_file

from backend import store
from backend.api import ApiError, body, bp, found
from backend.api.jobs import get_job, job_resume
from tools.generate import PdfUnavailable, to_docx, to_markdown, to_pdf
from tools.repository import make_record

# format: (mimetype, renderer)
FORMATS = {"docx": ("application/vnd.openxmlformats-officedocument.wordprocessingml.document", to_docx),
           "pdf": ("application/pdf", to_pdf),
           "md": ("text/markdown; charset=utf-8", lambda resume: to_markdown(resume).encode("utf-8"))}


def _save(job: dict, resume: dict) -> dict:
    return store.save_version(job["id"], make_record(job["posting"], resume, store.data().keywords))


def download_stem(resume: dict, title: str, company: str) -> str:
    """Name_CV_Job_Title_Company, the naming the hand-made resumes use."""
    words = [resume.get("name") or "Resume", "CV", title or resume.get("title", ""), company]
    return "_".join(re.sub(r"\W+", "_", w).strip("_") for w in words if re.sub(r"\W+", "", w))


def _file(resume: dict, stem: str):
    fmt = request.args.get("format", "docx")
    if fmt not in FORMATS:
        raise ApiError(400, "format must be docx, pdf or md.")
    mimetype, render = FORMATS[fmt]
    try:
        data = render(resume)
    except PdfUnavailable as e:
        raise ApiError(503, f"Can't make the PDF: {e}.") from None
    return send_file(io.BytesIO(data), mimetype=mimetype, as_attachment=True, download_name=f"{stem}.{fmt}")


@bp.post("/jobs/<int:job_id>/versions")
def save_version(job_id: int):
    """Save the resume shown now; `short` names the slots whose short version the page fitter put in."""
    job = get_job(job_id)
    short = body().get("short") or []
    if not isinstance(short, list):
        raise ApiError(400, "'short' must be a list of slots.")
    return jsonify(_save(job, job_resume(job, short))), 201


@bp.get("/jobs/<int:job_id>/download")
def download_current(job_id: int):
    """Download the resume shown now (with the short versions of the `short` slots); it is saved as a version too."""
    job = get_job(job_id)
    resume = job_resume(job, request.args.getlist("short"))
    _save(job, resume)
    return _file(resume, download_stem(resume, job["title"], job["company"]))


@bp.get("/versions")
def list_versions():
    job = request.args.get("job", type=int)
    return jsonify(store.list_versions(job_id=job))


@bp.get("/versions/<int:version_id>")
def get_version(version_id: int):
    version = found(store.get_version(version_id), "That version")
    job = store.get_job(version["job_id"]) or {}
    return jsonify({**version, "job_title": job.get("title", ""), "company": job.get("company", ""),
                    "links": job.get("links", []), "sent": job.get("sent_version_id") == version_id})


@bp.delete("/versions/<int:version_id>")
def delete_version(version_id: int):
    store.delete_version(version_id)
    return "", 204


@bp.get("/versions/<int:version_id>/download")
def download_version(version_id: int):
    version = found(store.get_version(version_id), "That version")
    job = store.get_job(version["job_id"]) or {}
    return _file(version["resume"], download_stem(version["resume"], job.get("title", ""), job.get("company", "")))
