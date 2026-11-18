"""Resume sources -> paragraphs -> sections.

Reads .docx (stdlib zip/XML, keeping bold lead-in labels), PDF-only resumes (pypdf)
and the plain-text cover letter, and splits a resume into its template sections.
"""
from __future__ import annotations

import re
import time
import zipfile
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from pathlib import Path

RESUMES_DIR = "קורות חיים אוטומטי"
COVER_LETTER = "cover letter english.txt"

_W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
_HEB = re.compile(r"[֐-׿]")
_LAT = re.compile(r"[A-Za-z]")

TRACKS = {
    "AI & Machine Learning": "ai_ml",
    "Backend & Integration Development": "backend",
    "Cyber Security": "cyber",
    "DevOps, SRE & Automation Engineering": "devops",
    "Embedded, Systems & Game Development": "embedded_systems",
    "Frontend Development": "frontend",
    "Full-Stack & Web Development": "fullstack",
    "General Software Engineer": "general_swe",
    "IT & Technical Support": "it_support",
    "QA & Test Automation": "qa",
    "QA & Testing": "qa",
    "Master Templates & Generic Copies": "master",
}

# Section headings (normalized: collapsed whitespace, upper-cased) -> section key.
HEADINGS = {
    "EXECUTIVE SUMMARY": "summary", "PROFESSIONAL SUMMARY": "summary",
    "PROFESSIONAL EXPERIENCE": "experience", "WORK EXPERIENCE": "experience",
    "EDUCATION & CERTIFICATIONS": "education", "EDUCATION": "education",
    "MILITARY SERVICE": "military",
    "PROJECTS": "projects", "ACADEMIC PROJECTS": "projects",
    "SKILLS SUMMARY": "skills", "SKILLS": "skills",
    "תקציר מנהלים": "summary", "ניסיון מקצועי": "experience", "השכלה והכשרות": "education",
    "שירות צבאי": "military", "פרויקטים": "projects", "סיכום מיומנויות": "skills",
}
SECTION_KEYS = ("header", "summary", "experience", "education", "military", "projects", "skills")
NAME_LINES = {"lior masturov", "ליאור מסטורוב"}

DATE_HEADER = re.compile(r"^\d{4}\s*[-–]\s*(\d{4}|Present)\s*\|")
LABEL_PREFIX = re.compile(r"^•?\s*([^:•]{2,60}):\s")


@dataclass
class Para:
    text: str
    label: str | None = None
    bold: bool = False


@dataclass
class SourceDoc:
    path: str
    track: str
    lang: str
    date: str
    paras: list[Para] = field(default_factory=list)


def _norm_heading(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip().upper()


def heading_key(text: str) -> str | None:
    return HEADINGS.get(_norm_heading(text))


def _clean(text: str) -> str:
    text = text.replace(" ", " ")
    lines = [re.sub(r"[ \t]+", " ", ln).strip() for ln in text.split("\n")]
    return "\n".join(ln for ln in lines if ln)


def read_docx(path) -> list[Para]:
    root = ET.fromstring(zipfile.ZipFile(path).read("word/document.xml"))
    paras: list[Para] = []
    for p in root.iter(_W + "p"):
        runs: list[tuple[str, bool]] = []
        for r in p.iter(_W + "r"):
            rpr = r.find(_W + "rPr")
            b = rpr.find(_W + "b") if rpr is not None else None
            bold = b is not None and b.get(_W + "val") not in ("0", "false")
            parts = []
            for node in r:
                if node.tag == _W + "t":
                    parts.append(node.text or "")
                elif node.tag == _W + "tab":
                    parts.append(" ")
                elif node.tag in (_W + "br", _W + "cr"):
                    parts.append("\n")
            if parts:
                runs.append(("".join(parts), bold))
        text = _clean("".join(t for t, _ in runs))
        if not text:
            continue
        visible = [(t, b) for t, b in runs if t.strip()]
        all_bold = bool(visible) and all(b for _, b in visible)
        label = None
        if not all_bold:
            lead = ""
            for t, b in runs:
                if not t.strip() and not lead:
                    continue
                if not b:
                    break
                lead += t
            lead = lead.strip().lstrip("•").strip()
            if lead.endswith(":") and 1 < len(lead) <= 61:
                label = lead[:-1].strip()
        ppr = p.find(_W + "pPr")
        if ppr is not None and ppr.find(_W + "numPr") is not None and not text.startswith("•"):
            text = "• " + text
        paras.append(Para(text=text, label=label, bold=all_bold))
    return paras


def read_txt(path) -> list[Para]:
    raw = Path(path).read_text(encoding="utf-8")
    return [Para(text=_clean(block)) for block in re.split(r"\n\s*\n", raw) if _clean(block)]


def _new_para_line(line: str, next_line: str | None) -> tuple[bool, bool]:
    """Return (starts_new_paragraph, is_bold_heading) for a PDF text line."""
    s = line.strip()
    if heading_key(s) or DATE_HEADER.match(s):
        return True, True
    if s.startswith("•") or LABEL_PREFIX.match(s):
        return True, False
    if re.fullmatch(r"\d{4}(\s*[-–]\s*\d{4})?", s) or re.match(r"https?://", s) or "@" in s:
        return True, False
    if " — " in s and len(s) <= 120:
        return True, True
    if next_line is not None and next_line.strip().startswith("•") and len(s) <= 60 and not s.endswith((".", ",", ";", ":")):
        return True, True
    return False, False


def paras_from_pdf_text(text: str) -> list[Para]:
    lines = [ln.rstrip() for ln in text.splitlines() if ln.strip()]
    paras: list[Para] = []
    in_header = True
    after_header = False
    for i, line in enumerate(lines):
        nxt = lines[i + 1] if i + 1 < len(lines) else None
        s = re.sub(r"\s+", " ", line).strip()
        if heading_key(s):
            in_header = False
        new, bold = _new_para_line(s, nxt)
        if in_header or new or after_header or not paras:
            m = LABEL_PREFIX.match(s)
            paras.append(Para(text=s, label=m.group(1).strip() if (m and not bold) else None, bold=bold))
        else:
            prev = paras[-1]
            prev.text = prev.text + s if prev.text.endswith("-") else prev.text + " " + s
        after_header = bold  # a header line is complete; the next line opens a new paragraph
    return paras


def read_pdf(path) -> list[Para]:
    from pypdf import PdfReader
    text = "\n".join(page.extract_text() or "" for page in PdfReader(str(path)).pages)
    return paras_from_pdf_text(text)


def detect_lang(paras: list[Para]) -> str:
    joined = " ".join(p.text for p in paras)
    heb, lat = len(_HEB.findall(joined)), len(_LAT.findall(joined))
    return "he" if heb + lat and heb / (heb + lat) > 0.3 else "en"


def track_from_path(path) -> str:
    parts = Path(path).parts
    if RESUMES_DIR in parts:
        idx = parts.index(RESUMES_DIR)
        if idx + 2 < len(parts):
            return TRACKS.get(parts[idx + 1], "general")
    return "general"


def _docx_date(path: Path) -> str | None:
    try:
        core = zipfile.ZipFile(path).read("docProps/core.xml").decode("utf-8", "ignore")
    except KeyError:
        return None
    m = re.search(r"<dcterms:modified[^>]*>(\d{4}-\d{2}-\d{2})", core)
    return m.group(1) if m else None


def _mtime_date(path: Path) -> str:
    return time.strftime("%Y-%m-%d", time.localtime(path.stat().st_mtime))


def load_sources(root) -> tuple[list[SourceDoc], list[tuple[str, str]]]:
    root = Path(root)
    docs: list[SourceDoc] = []
    skipped: list[tuple[str, str]] = []
    for f in sorted((root / RESUMES_DIR).rglob("*")):
        name = f.name
        if not f.is_file() or name.startswith("~$") or name == "desktop.ini" or ":" in name:
            continue
        rel = f.relative_to(root).as_posix()
        if f.suffix.lower() == ".docx":
            paras, date = read_docx(f), _docx_date(f) or _mtime_date(f)
        elif f.suffix.lower() == ".pdf":
            if f.with_suffix(".docx").exists():
                continue
            paras, date = read_pdf(f), _mtime_date(f)
            if detect_lang(paras) == "he":
                skipped.append((rel, "Hebrew PDF: pypdf scrambles bidi run order, parts would be corrupted"))
                continue
        else:
            continue
        docs.append(SourceDoc(path=rel, track=track_from_path(rel), lang=detect_lang(paras), date=date, paras=paras))
    cover = root / COVER_LETTER
    if cover.exists():
        paras = read_txt(cover)
        docs.append(SourceDoc(path=COVER_LETTER, track="cover_letter", lang="en", date=_mtime_date(cover), paras=paras))
    return docs, skipped


def split_sections(paras: list[Para]) -> dict[str, list[Para]]:
    start = next((i for i, p in enumerate(paras) if p.text.strip().casefold() in NAME_LINES), 0)
    sections: dict[str, list[Para]] = {k: [] for k in SECTION_KEYS}
    current = "header"
    for p in paras[start:]:
        key = heading_key(p.text)
        if key:
            current = key
            continue
        sections[current].append(p)
    return sections
