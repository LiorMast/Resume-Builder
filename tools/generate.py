"""Generate a tailored English resume from a job posting, the profile and the resume-parts table.

The profile is the skeleton (jobs, dates, education, evidenced skills) and the factual fallback: every bullet is
either a verified profile fact or a resume sentence whose status is in the allowed set.
"""
from __future__ import annotations

import io
import re

from tools.keywords import CATEGORIES, tag_keywords

BULLET_SECTIONS = {"exp_bullet", "key_achievement", "project_desc", "military_desc"}
SUMMARY_SECTIONS = {"summary", "summary_expertise"}
SKILL_LABELS = {"Languages": "Programming Languages"}  # "Languages" is reserved for spoken languages

H_SUMMARY, H_EXPERIENCE, H_PROJECTS = "PROFESSIONAL SUMMARY", "PROFESSIONAL EXPERIENCE", "PROJECTS"
H_EDUCATION, H_MILITARY, H_SKILLS = "EDUCATION & CERTIFICATIONS", "MILITARY SERVICE", "SKILLS"


def _dates(start, end) -> str:
    return "–".join(str(x) for x in (start, end) if x)


def _candidates(entity_id, facts, rows, keywords, statuses) -> list[dict]:
    out = []
    for r in rows:
        if (r["entity"] == entity_id and r["lang"] == "en" and r["status"] in statuses
                and r["section"] in BULLET_SECTIONS):
            out.append({"source": f"part:{r['part_id']}", "label": r["label"], "text": r["text"],
                        "status": r["status"], "keywords": set(r["keywords"]), "facts": set(r["profile_facts"]),
                        "claim": r["claim_group"], "uses": r["uses"], "order": 0})
    for i, f in enumerate(facts or []):
        if f.get("status") == "verified":
            out.append({"source": f"fact:{f['id']}", "label": "", "text": f["text"], "status": "verified",
                        "keywords": set(tag_keywords(f["text"], keywords)), "facts": {f["id"]},
                        "claim": f["id"], "uses": 0, "order": i})
    return out


_WORD = re.compile(r"[a-z0-9#+]{3,}")


def _words(text: str) -> set[str]:
    return set(_WORD.findall(text.casefold()))


def _near_duplicate(words: set[str], seen: list[set[str]], threshold: float = 0.6) -> bool:
    """True when most of the shorter sentence's words already appear in a picked sentence (paraphrases)."""
    return any(len(words & s) / max(1, min(len(words), len(s))) >= threshold for s in seen)


def _pick(cands, wanted, limit, minimum) -> list[dict]:
    """Best bullets: keyword overlap first (resume sentences win ties), then fill up to `minimum` with the rest.

    A fact is skipped when an already-picked sentence expresses it, one bullet is kept per claim group, and
    paraphrases of a picked bullet (by word overlap) are skipped.
    """
    for c in cands:
        c["matched"] = sorted(c["keywords"] & wanted)
    ranked = sorted(cands, key=lambda c: (-len(c["matched"]), c["source"].startswith("fact:"), -c["uses"], c["order"]))
    picked, claims, facts, seen = [], set(), set(), []
    for c in ranked:
        if len(picked) >= limit or (not c["matched"] and len(picked) >= minimum):
            break
        words = _words(c["text"])
        if ((c["claim"] and c["claim"] in claims) or (c["facts"] and c["facts"] <= facts)
                or _near_duplicate(words, seen)):
            continue
        picked.append({k: c[k] for k in ("source", "label", "text", "status", "matched")})
        claims.add(c["claim"])
        facts |= c["facts"]
        seen.append(words)
    return picked


def _best_part(rows, sections, wanted, statuses):
    best = None
    for r in rows:
        if r["section"] in sections and r["lang"] == "en" and r["status"] in statuses:
            score = len(wanted.intersection(r["keywords"]))
            if score and (best is None or (score, r["uses"]) > best[0]):
                best = ((score, r["uses"]), r)
    return best[1] if best else None


def _skills(profile, wanted, per_category) -> list[str]:
    groups: dict[str, list[dict]] = {}
    for s in profile.get("skillInventory", []):
        if s.get("tier") == "evidenced":
            groups.setdefault(s["category"], []).append(s)
    lines = []
    for cat in sorted(groups, key=lambda c: CATEGORIES.index(c) if c in CATEGORIES else len(CATEGORIES)):
        items = sorted(groups[cat], key=lambda s: (s["name"] not in wanted, -s.get("resumeCount", 0), s["name"]))
        keep = [s["name"] for s in items if s["name"] in wanted]
        keep += [s["name"] for s in items if s["name"] not in wanted][: max(0, per_category - len(keep))]
        lines.append(f"{SKILL_LABELS.get(cat, cat)}: {', '.join(keep)}")
    return lines


def generate_resume(posting: str, profile: dict, rows: list[dict], keywords, *, statuses=frozenset({"verified"}),
                    max_bullets: int = 5, min_bullets: int = 3, max_projects: int = 3,
                    skills_per_category: int = 8) -> dict:
    statuses = set(statuses)
    wanted = set(tag_keywords(posting, keywords))
    basics = profile.get("basics", {})

    title_part = _best_part(rows, {"title"}, wanted, statuses)
    summary_part = _best_part(rows, SUMMARY_SECTIONS, wanted, statuses)
    if summary_part:
        summary = {"text": summary_part["text"], "source": f"part:{summary_part['part_id']}",
                   "status": summary_part["status"]}
    else:
        summary = {"text": basics.get("summary", ""), "source": "profile:basics.summary", "status": "verified"}

    sections = []
    jobs = []
    for w in profile.get("work", []):
        bullets = _pick(_candidates(w["id"], w.get("facts"), rows, keywords, statuses), wanted, max_bullets, min_bullets)
        jobs.append({"title": f"{w['position']} — {w['name']}", "dates": _dates(w.get("startDate"), w.get("endDate")),
                     "lines": [], "bullets": bullets})
    if jobs:
        sections.append({"heading": H_EXPERIENCE, "entries": jobs})

    projects = []
    for i, p in enumerate(profile.get("projects", [])):
        cands = _candidates(p["id"], p.get("facts"), rows, keywords, statuses)
        relevance = len(wanted & set().union(*(c["keywords"] for c in cands),
                                             tag_keywords(f"{p['name']} {p.get('description', '')}", keywords)))
        bullets = _pick(cands, wanted, max_bullets, 2)
        sub = ", ".join(x for x in (p.get("type", ""), " / ".join(p.get("roles", []))) if x)
        projects.append((relevance, i, {"title": p["name"], "dates": _dates(p.get("startDate"), p.get("endDate")),
                                        "lines": [sub] if sub else [], "bullets": bullets}))
    if projects:
        relevant = [x for x in projects if x[0] > 0]
        chosen = sorted(relevant, key=lambda x: (-x[0], x[1])) if relevant else projects
        sections.append({"heading": H_PROJECTS, "entries": [x[2] for x in chosen[:max_projects]]})

    edu = []
    for e in profile.get("education", []):
        lines = [f"{e['institution']}"]
        grade = "; ".join(x for x in (f"GPA {e['score']}" if e.get("score") else "", ", ".join(e.get("honors", []))) if x)
        if grade:
            lines.append(grade)
        courses = [c["name"] for c in e.get("coursesDetailed", []) if wanted & set(tag_keywords(c["name"], keywords))]
        if courses:
            lines.append("Relevant coursework: " + ", ".join(courses[:6]))
        spec = f" ({e['specialization']})" if e.get("specialization") else ""
        edu.append({"title": f"{e['studyType']} in {e['area']}{spec}", "dates": _dates(e.get("startDate"), e.get("endDate")),
                    "lines": lines, "bullets": []})
    for c in profile.get("certificates", []):
        kind = f" ({c['type']})" if c.get("type") else ""
        edu.append({"title": f"{c['name']}{kind}", "dates": str(c.get("date", "")), "lines": [c.get("issuer", "")],
                    "bullets": []})
    if edu:
        sections.append({"heading": H_EDUCATION, "entries": edu})

    mil = []
    for m in profile.get("military", []):
        bullets = _pick(_candidates(m["id"], m.get("facts"), rows, keywords, statuses), wanted, 3, 2)
        mil.append({"title": f"{m['position']} — {m['unit']}", "dates": _dates(m.get("startDate"), m.get("endDate")),
                    "lines": [], "bullets": bullets})
    if mil:
        sections.append({"heading": H_MILITARY, "entries": mil})

    skill_lines = _skills(profile, wanted, skills_per_category)
    langs = profile.get("languages", [])
    if langs:
        skill_lines.append("Languages: " + ", ".join(f"{x['language']} ({x['fluency']})" for x in langs))
    if skill_lines:
        sections.append({"heading": H_SKILLS, "entries": [{"title": "", "dates": "", "lines": skill_lines, "bullets": []}]})

    location = basics.get("location", {}).get("city", "")
    contact = [x for x in (basics.get("phone", ""), basics.get("email", ""), location) if x]
    contact += [p["url"] for p in basics.get("profiles", []) if p.get("network") in ("LinkedIn", "GitHub")]
    resume = {"name": basics.get("name", ""), "contact": contact,
              "title": title_part["text"] if title_part else basics.get("label", ""),
              "summary": summary, "sections": sections, "wanted": sorted(wanted)}
    found = set(tag_keywords(to_markdown(resume), keywords)) & wanted
    resume["matched"], resume["gaps"] = sorted(found), sorted(wanted - found)
    return resume


def bullet_text(b: dict) -> str:
    return f"{b['label']}: {b['text']}" if b.get("label") else b["text"]


def to_markdown(resume: dict, *, mark_unverified: bool = False) -> str:
    out = [f"# {resume['name']}", " | ".join(resume["contact"]), "", f"**{resume['title']}**", ""]
    if resume["summary"]["text"]:
        out += [f"## {H_SUMMARY}", resume["summary"]["text"], ""]
    for sec in resume["sections"]:
        out.append(f"## {sec['heading']}")
        for e in sec["entries"]:
            if e["title"]:
                out.append(f"**{e['title']}**" + (f" | {e['dates']}" if e["dates"] else ""))
            out += [f"{line}  " for line in e["lines"] if line]
            for b in e["bullets"]:
                flag = f" *[{b['status']}]*" if mark_unverified and b["status"] != "verified" else ""
                out.append(f"- {bullet_text(b)}{flag}")
            out.append("")
    return "\n".join(out).strip() + "\n"


def _heading_rule(paragraph) -> None:
    """Thin bottom border under a section heading."""
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn
    p_pr = paragraph._p.get_or_add_pPr()
    borders = OxmlElement("w:pBdr")
    bottom = OxmlElement("w:bottom")
    for k, v in (("w:val", "single"), ("w:sz", "6"), ("w:space", "1"), ("w:color", "444444")):
        bottom.set(qn(k), v)
    borders.append(bottom)
    p_pr.append(borders)


def to_docx(resume: dict) -> bytes:
    from docx import Document
    from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_TAB_ALIGNMENT
    from docx.shared import Inches, Pt

    doc = Document()
    for s in doc.sections:
        s.left_margin = s.right_margin = Inches(0.7)
        s.top_margin = s.bottom_margin = Inches(0.6)
    normal = doc.styles["Normal"]
    normal.font.name, normal.font.size = "Calibri", Pt(10.5)
    normal.paragraph_format.space_after = Pt(2)
    text_width = doc.sections[0].page_width - doc.sections[0].left_margin - doc.sections[0].right_margin

    def para(text="", *, bold=False, size=None, center=False, space_before=0, style=None):
        p = doc.add_paragraph(style=style)
        if text:
            run = p.add_run(text)
            run.bold = bold
            if size:
                run.font.size = Pt(size)
        if center:
            p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        p.paragraph_format.space_before = Pt(space_before)
        return p

    para(resume["name"], bold=True, size=18, center=True)
    para(" | ".join(resume["contact"]), size=9.5, center=True)
    para(resume["title"], bold=True, size=12, center=True, space_before=4)

    def heading(text):
        _heading_rule(para(text, bold=True, size=11.5, space_before=8))

    if resume["summary"]["text"]:
        heading(H_SUMMARY)
        para(resume["summary"]["text"])
    for sec in resume["sections"]:
        heading(sec["heading"])
        for e in sec["entries"]:
            if e["title"]:
                p = para(e["title"], bold=True, space_before=4)
                if e["dates"]:
                    p.paragraph_format.tab_stops.add_tab_stop(text_width, WD_TAB_ALIGNMENT.RIGHT)
                    p.add_run("\t" + e["dates"])
            for line in e["lines"]:
                if line:
                    label, sep, rest = line.partition(": ") if sec["heading"] == H_SKILLS else ("", "", line)
                    p = para()
                    if sep:
                        p.add_run(label + ": ").bold = True
                    p.add_run(rest)
            for b in e["bullets"]:
                p = para(style="List Bullet")
                if b.get("label"):
                    p.add_run(b["label"] + ": ").bold = True
                p.add_run(b["text"])
    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue()


def file_stem(resume: dict) -> str:
    name = re.sub(r"\W+", "_", resume["name"]).strip("_") or "Resume"
    title = re.sub(r"\W+", "_", resume["title"]).strip("_")
    return f"{name}_CV" + (f"_{title}" if title else "")
