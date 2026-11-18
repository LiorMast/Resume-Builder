"""Sections -> typed resume parts; entity resolution, dedupe and stable ids."""
from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass, field

from tools.extract import (DATE_HEADER, LABEL_PREFIX, NAME_LINES, RESUMES_DIR, Para, SourceDoc,
                           split_sections)

ENTITY_IDS = ("ruppin_ta", "reichman_ta", "rapid_image", "dell", "idf_8153", "ruppin_bsc",
              "aws_cpe", "migdal_or", "fertility_clinic", "orchard", "automotive_cicd")

SECTION_CODES = {
    "title": "TTL", "summary": "SUM", "summary_expertise": "SEX", "summary_responsibilities": "SRS",
    "summary_achievements": "SAC", "key_achievement": "KAC", "exp_header": "EXH", "exp_group": "EXG",
    "exp_bullet": "EXB", "edu_line": "EDU", "coursework": "CRS", "cert": "CRT", "military_header": "MLH",
    "military_desc": "MLD", "project_header": "PJH", "project_desc": "PJD", "skills_line": "SKL",
    "languages": "LNG", "cover_letter": "CVL",
}
SECTION_ORDER = {s: i for i, s in enumerate(SECTION_CODES)}

PROJECT_PATTERNS = [
    ("migdal_or", re.compile(r"Mediterranean Towers|Migdal|מגדלי|Nordia|נורדיה", re.I)),
    ("fertility_clinic", re.compile(r"Fertility|dor-lab|פוריות", re.I)),
    ("orchard", re.compile(r"Orchard|פרדס", re.I)),
    ("automotive_cicd", re.compile(r"Automotive|Vehicle Safety|בטיחות רכב", re.I)),
]
JOB_PATTERNS = [
    ("reichman_ta", re.compile(r"Reichman|רייכמן", re.I)),
    ("ruppin_ta", re.compile(r"(?=.*(Ruppin|רופין))(?=.*(Teaching Assistant|עוזר הוראה|עוזרת הוראה))", re.I)),
    ("rapid_image", re.compile(r"Rapid Image|ראפיד", re.I)),
    ("dell", re.compile(r"\bDell\b|דל טכנולוג", re.I)),
]
EDU_CONTENT = re.compile(r"\bGPA\b|Dean'?s List|graduat|בהצטיינות|תואר ראשון|מצטיין דיקן", re.I)

SUMMARY_LABELS = {"expertise": "summary_expertise", "מומחיות": "summary_expertise",
                  "responsibilities": "summary_responsibilities", "תחומי אחריות": "summary_responsibilities",
                  "achievements": "summary_achievements", "הישגים": "summary_achievements"}
LANG_LABELS = {"languages", "שפות"}
SPOKEN = re.compile(r"Hebrew|English|עברית|אנגלית", re.I)
SKIP_EDU = {"professional certifications", "הסמכות מקצועיות", "certifications", "course", "grade"}
CONTACT = re.compile(r"@|📞|linkedin|github|\+972|\b05\d-?\d{7}\b", re.I)
KEY_ACH = re.compile(r"^★?\s*Key Achievement\s*:\s*", re.I)
YEAR_LINE = re.compile(r"^\d{4}(\s*[-–]\s*(\d{4}|Present))?$")
URL_LINE = re.compile(r"^https?://\S+$")
GRADES = re.compile(r"\(\d{2,3}\)")
COURSE_PREFIX = re.compile(r"^(relevant|key|core|selected)?\s*(coursework|courses)\b", re.I)
_HEB = re.compile(r"[֐-׿]")
_LAT = re.compile(r"[A-Za-z]")


@dataclass
class Part:
    section: str
    entity: str
    group_heading: str
    label: str
    text: str
    lang: str
    source: SourceDoc


@dataclass
class Row:
    part_id: str
    section: str
    entity: str
    group_heading: str
    label: str
    text: str
    lang: str
    uses: int
    sources: list[str]
    tracks: list[str]
    first_seen: str
    last_seen: str
    keywords: tuple = ()
    status: str = ""
    status_note: str = ""
    profile_facts: tuple = ()
    claim_group: str = ""
    norm: str = field(default="", repr=False)


def text_lang(text: str) -> str:
    heb, lat = len(_HEB.findall(text)), len(_LAT.findall(text))
    return "he" if heb + lat and heb / (heb + lat) > 0.3 else "en"


def project_entity(text: str) -> str:
    return next((eid for eid, rx in PROJECT_PATTERNS if rx.search(text)), "")


def resolve_entity(text: str, section: str, current_job: str) -> str:
    if section in ("experience", "education", "projects"):
        pe = project_entity(text)
        if pe:
            return pe
    if section == "experience":
        return next((eid for eid, rx in JOB_PATTERNS if rx.search(text)), current_job)
    if section == "military":
        return "idf_8153"
    if section == "education":
        return "ruppin_bsc"
    return current_job or ""


def split_label(p: Para) -> tuple[str, str]:
    text = p.text.strip().lstrip("•").strip()
    if p.label:
        m = re.match(re.escape(p.label) + r"\s*:\s*", text)
        return p.label, (text[m.end():] if m else text).strip()
    m = LABEL_PREFIX.match(text)
    if m:
        return m.group(1).strip(), text[m.end():].strip()
    return "", text


def norm_key(label: str, text: str) -> str:
    s = f"{label}: {text}" if label else text
    s = s.casefold()
    for a, b in (("–", "-"), ("—", "-"), ("’", "'"), ("‘", "'"), ("“", '"'), ("”", '"'), (" ", " ")):
        s = s.replace(a, b)
    s = re.sub(r"^[•\-\*\s]+", "", s)
    s = re.sub(r"\s+", " ", s)
    s = re.sub(r"(\d)\s*-\s*(\d)", r"\1-\2", s)
    s = re.sub(r"\s*\|\s*", " | ", s)
    return s.strip().rstrip(" .;,")


def _is_letter_body(text: str) -> bool:
    t = text.strip()
    low = t.casefold()
    return not (low.startswith(("dear ", "sincerely", "thank you for your time", "best regards"))
                or low in NAME_LINES or CONTACT.search(t) or low.startswith("phone:"))


def extract_parts(doc: SourceDoc) -> list[Part]:
    out: list[Part] = []

    def add(section, entity, group, label, text):
        text = (text or "").strip()
        if text:
            out.append(Part(section, entity, group, label or "", text, text_lang(f"{label} {text}"), doc))

    if doc.track == "cover_letter":
        for p in doc.paras:
            if _is_letter_body(p.text):
                add("cover_letter", "", "", "", p.text)
        return out

    s = split_sections(doc.paras)
    _title(s["header"], add)
    _summary(s["summary"], add)
    _experience(s["experience"], add)
    _education(s["education"], add)
    _military(s["military"], add)
    _projects(s["projects"], add)
    _skills(s["skills"], add, out)
    return out


def _title(paras, add):
    for p in paras:
        t = p.text.strip()
        if t.casefold() in NAME_LINES or CONTACT.search(t):
            continue
        add("title", "", "", "", t)
        return


def _summary(paras, add):
    for p in paras:
        label, rest = split_label(p)
        key = SUMMARY_LABELS.get(label.casefold()) if label else None
        if key:
            add(key, "", "", label, rest)
        else:
            add("summary", "", "", "", p.text)


def _experience(paras, add):
    current, group = "", ""
    for i, p in enumerate(paras):
        t = p.text.strip()
        nxt = paras[i + 1].text.strip() if i + 1 < len(paras) else ""
        undated_header = "|" in t and len(t) <= 160 and not t.startswith("•") and any(rx.search(t) for _, rx in JOB_PATTERNS)
        if DATE_HEADER.match(t) or undated_header:
            current, group = resolve_entity(t, "experience", ""), ""
            add("exp_header", current, "", "", t)
            continue
        if KEY_ACH.match(t):
            add("key_achievement", "ruppin_bsc" if EDU_CONTENT.search(t) else current, group,
                "Key Achievement", KEY_ACH.sub("", t))
            continue
        heading_like = not t.startswith("•") and not p.label and ":" not in t and len(t) <= 80
        if heading_like and (p.bold or (len(t) <= 60 and not t.endswith(".") and nxt.startswith("•"))):
            group = t
            add("exp_group", current, "", "", t)
            continue
        label, rest = split_label(p)
        add("exp_bullet", project_entity(t) or current, group, label, rest)


def _education(paras, add):
    table = {"label": None, "items": [], "pending": None}

    def flush():
        if table["label"] is not None:
            if table["pending"]:
                table["items"].append(table["pending"])
            if table["items"]:
                add("coursework", "ruppin_bsc", "", table["label"], ", ".join(table["items"]))
        table.update(label=None, items=[], pending=None)

    for p in paras:
        t = p.text.strip()
        if t.casefold().startswith("selected coursework"):
            flush()
            table["label"] = t
            continue
        if table["label"] is not None:
            if t in ("Course", "Grade"):
                continue
            if re.fullmatch(r"\d{1,3}", t):
                if table["pending"]:
                    table["items"].append(f"{table['pending']} ({t})")
                    table["pending"] = None
                continue
            if ":" not in t and "|" not in t and len(t) <= 80 and not t.startswith("•"):
                if table["pending"]:
                    table["items"].append(table["pending"])
                table["pending"] = t
                continue
            flush()
        if t.casefold().strip(" :") in SKIP_EDU or re.fullmatch(r"\d{1,3}", t):
            continue
        if "AWS Cloud Practitioner" in t:
            label, rest = split_label(p) if not t.lstrip("•").strip().startswith("AWS") else ("", t.lstrip("•").strip())
            add("cert", "aws_cpe", "", label, rest)
            continue
        body = t.lstrip("•").strip()
        label, rest = split_label(p)
        if len(GRADES.findall(body)) >= 3 or COURSE_PREFIX.match(body):
            add("coursework", "ruppin_bsc", "", label, rest)
            continue
        add("edu_line", project_entity(t) or "ruppin_bsc", "", label, rest)
    flush()


def _military(paras, add):
    for p in paras:
        t = p.text.strip()
        is_header = DATE_HEADER.match(t) or re.search(r"\|\s*\d{4}\s*[-–]\s*\d{4}\s*$", t) or ("8153" in t and "|" in t)
        if is_header:
            head, _, desc = t.partition("•")
            add("military_header", "idf_8153", "", "", head.strip())
            add("military_desc", "idf_8153", "", "", desc.strip())
        else:
            add("military_desc", "idf_8153", "", "", t.lstrip("•").strip())


def _projects(paras, add):
    current, group = "", ""
    for p in paras:
        t = p.text.strip()
        if YEAR_LINE.match(t) or URL_LINE.match(t):
            continue
        ent = project_entity(t)
        if ent and ent != current and len(t) <= 120:
            current, group = ent, ""
            add("project_header", ent, "", "", t)
            continue
        if p.bold and ":" not in t and len(t) <= 80 and not t.startswith("•"):
            group = t
            continue
        label, rest = split_label(p)
        add("project_desc", current or ent, group, label, rest)


def _skills(paras, add, out):
    for p in paras:
        label, rest = split_label(p)
        if label and label.casefold() in LANG_LABELS and SPOKEN.search(rest):
            add("languages", "", "", label, rest)
        elif label:
            add("skills_line", "", "", label, rest)
        elif out and out[-1].section == "skills_line":
            out[-1].text = f"{out[-1].text} {p.text.strip()}"
        else:
            add("skills_line", "", "", "", p.text)


def _source_name(doc: SourceDoc) -> str:
    return doc.path.split(RESUMES_DIR + "/", 1)[-1]


def make_part_id(section: str, entity: str, norm: str) -> str:
    return f"{SECTION_CODES[section]}-{entity or 'gen'}-{hashlib.sha1(norm.encode('utf-8')).hexdigest()[:8]}"


def merge_parts(parts: list[Part]) -> list[Row]:
    groups: dict[tuple, list[Part]] = {}
    for p in parts:
        key = (p.section, p.entity, p.lang, norm_key(p.label, p.text))
        groups.setdefault(key, []).append(p)
    rows = []
    for (section, entity, lang, norm), members in groups.items():
        newest = max(members, key=lambda m: (m.source.date, m.source.path))
        sources = sorted({_source_name(m.source) for m in members})
        dates = sorted(m.source.date for m in members)
        rows.append(Row(part_id=make_part_id(section, entity, norm), section=section, entity=entity,
                        group_heading=newest.group_heading, label=newest.label, text=newest.text, lang=lang,
                        uses=len(sources), sources=sources, tracks=sorted({m.source.track for m in members}),
                        first_seen=dates[0], last_seen=dates[-1], norm=norm))
    rows.sort(key=lambda r: (SECTION_ORDER[r.section], r.entity, -r.uses, r.part_id))
    return rows
