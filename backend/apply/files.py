"""The resume file an application uploads: PDF, or Word when the form takes only Word or no PDF can be made."""
from __future__ import annotations

from pathlib import Path

from backend.pdf import PdfUnavailable, to_pdf
from backend.resumes import download_stem
from tools.generate import to_docx

_WORD = {".doc", ".docx", "application/msword"}


def _word_only(accept: str) -> bool:
    kinds = {k.strip().lower() for k in accept.split(",") if k.strip()}
    return bool(kinds) and all(k in _WORD or "wordprocessingml" in k for k in kinds)


def resume_file(version: dict, job: dict, accept: str, folder: Path) -> Path:
    """Write the version's resume into `folder`, named like a download, for a file field that accepts `accept`."""
    resume = version["resume"]
    data, ext = None, ".docx"
    if not _word_only(accept):
        try:
            data, ext = to_pdf(resume), ".pdf"
        except PdfUnavailable:
            pass
    path = Path(folder) / (download_stem(resume, job.get("title", ""), job.get("company", "")) + ext)
    path.write_bytes(data if data is not None else to_docx(resume))
    return path
