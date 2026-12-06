"""Generate a tailored English resume from a job posting, the profile and the resume-parts table.

The profile is the skeleton (jobs, dates, education, evidenced skills) and the factual fallback: every bullet is
either a verified profile fact or a resume sentence whose status is in the allowed set.
"""
from __future__ import annotations

import io
import re
import shutil
import subprocess
import tempfile
from pathlib import Path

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


def _pick(cands, wanted, limit, minimum, seen: list[set[str]] | None = None) -> list[dict]:
    """Best bullets: keyword overlap first (resume sentences win ties), then fill up to `minimum` with the rest.

    A fact is skipped when an already-picked sentence expresses it, one bullet is kept per claim group, and
    paraphrases of a picked bullet (by word overlap) are skipped. `seen` holds the words of bullets already placed
    elsewhere in the resume, so a sentence is not repeated under a second entry; picked bullets are added to it.
    """
    for c in cands:
        c["matched"] = sorted(c["keywords"] & wanted)
    ranked = sorted(cands, key=lambda c: (-len(c["matched"]), c["source"].startswith("fact:"), -c["uses"], c["order"]))
    picked, claims, facts = [], set(), set()
    seen = [] if seen is None else seen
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


_TITLE_WORD = re.compile(r"[a-z0-9#+]+")
_TITLE_SPELLINGS = (("full-stack", "fullstack"), ("full stack", "fullstack"), ("back-end", "backend"),
                    ("back end", "backend"), ("front-end", "frontend"), ("front end", "frontend"))
_TITLE_SKIP = {"junior", "jr", "senior", "sr", "entry", "level", "graduate", "associate", "student", "intern",
               "lead", "staff", "principal", "expert", "and", "of", "the", "for", "in", "with", "a"}
_ROLE_WORDS = {"engineer", "developer"}  # shared by nearly every title: they rank, but do not make a title fit


def _title_words(text: str) -> set[str]:
    text = text.casefold()
    for old, new in _TITLE_SPELLINGS:
        text = text.replace(old, new)
    return set(_TITLE_WORD.findall(text)) - _TITLE_SKIP


def _headline(rows, wanted, statuses, job_title: str):
    """The title part closest to the job's title: most words shared, fewest others, then keywords and uses. None
    when no title part fits it. Without a job title, the title part with the most posting keywords."""
    if not job_title:
        return _best_part(rows, {"title"}, wanted, statuses)
    target, best = _title_words(job_title), None
    for r in rows:
        if r["section"] == "title" and r["lang"] == "en" and r["status"] in statuses:
            words = _title_words(r["text"])
            shared = target & words
            key = (len(shared), -len(words - shared), len(wanted.intersection(r["keywords"])), r["uses"])
            if shared - _ROLE_WORDS and (best is None or key > best[0]):
                best = (key, r)
    return best[1] if best else None


def backed_keywords(profile: dict | None, rows: list[dict], statuses=frozenset({"verified"})) -> set[str]:
    """What the resume can back up: evidenced profile skills plus keywords of parts in the allowed statuses."""
    mine = {s["name"] for s in (profile or {}).get("skillInventory", []) if s.get("tier") == "evidenced"}
    mine |= {k for r in rows if r.get("status") in statuses for k in r.get("keywords", [])}
    return mine


def _skills(profile, wanted, per_category, max_categories, extra: dict[str, str] | None = None) -> list[str]:
    """Skill lines by category: evidenced skills, the wanted ones first. Only categories holding a skill the posting
    wants are shown, at most `max_categories` of them (those with the most wanted skills). `extra`
    ({keyword: category}) adds keywords the posting wants that other parts back up but no evidenced skill names."""
    groups: dict[str, list[dict]] = {}
    for s in profile.get("skillInventory", []):
        if s.get("tier") == "evidenced":
            groups.setdefault(s["category"], []).append(s)
    for name, cat in (extra or {}).items():
        if not any(s["name"] == name for s in groups.get(cat, [])):
            groups.setdefault(cat, []).append({"name": name, "category": cat})
    order = {c: CATEGORIES.index(c) if c in CATEGORIES else len(CATEGORIES) for c in groups}
    hits = {c: sum(s["name"] in wanted for s in items) for c, items in groups.items()}
    relevant = sorted((c for c in groups if hits[c]), key=lambda c: (-hits[c], order[c]))[:max_categories]
    lines = []
    for cat in sorted(relevant, key=order.get):
        items = sorted(groups[cat], key=lambda s: (s["name"] not in wanted, -s.get("resumeCount", 0), s["name"]))
        keep = [s["name"] for s in items if s["name"] in wanted]
        keep += [s["name"] for s in items if s["name"] not in wanted][: max(0, per_category - len(keep))]
        lines.append(f"{SKILL_LABELS.get(cat, cat)}: {', '.join(keep)}")
    return lines


def generate_resume(posting: str, profile: dict, rows: list[dict], keywords, *, statuses=frozenset({"verified"}),
                    max_bullets: int = 5, min_bullets: int = 3, max_projects: int = 3,
                    skills_per_category: int = 8, max_skill_categories: int = 5, job_title: str = "") -> dict:
    """`job_title` (the posting's title) counts toward the wanted keywords and picks the resume's headline. Spoken
    languages are always listed, on a line of their own that `max_skill_categories` does not count."""
    statuses = set(statuses)
    wanted = set(tag_keywords(f"{job_title}\n{posting}", keywords))
    basics = profile.get("basics", {})
    seen: list[set[str]] = []  # every bullet placed so far, so none repeats under another entry

    title_part = _headline(rows, wanted, statuses, job_title)
    summary_part = _best_part(rows, SUMMARY_SECTIONS, wanted, statuses)
    if summary_part:
        summary = {"text": summary_part["text"], "source": f"part:{summary_part['part_id']}",
                   "status": summary_part["status"]}
    else:
        summary = {"text": basics.get("summary", ""), "source": "profile:basics.summary", "status": "verified"}
    summary.update(label="", slot=SUMMARY_SLOT, entity="")

    sections = []
    jobs = []
    for w in profile.get("work", []):
        bullets = _pick(_candidates(w["id"], w.get("facts"), rows, keywords, statuses), wanted, max_bullets,
                        min_bullets, seen)
        jobs.append({"title": f"{w['position']} — {w['name']}", "dates": _dates(w.get("startDate"), w.get("endDate")),
                     "lines": [], "bullets": _slotted(w["id"], bullets), "entity": w["id"]})
    if jobs:
        sections.append({"heading": H_EXPERIENCE, "entries": jobs})

    projects = []
    for i, p in enumerate(profile.get("projects", [])):
        cands = _candidates(p["id"], p.get("facts"), rows, keywords, statuses)
        relevance = len(wanted & set().union(*(c["keywords"] for c in cands),
                                             tag_keywords(f"{p['name']} {p.get('description', '')}", keywords)))
        projects.append((relevance, i, p, cands))
    if projects:
        relevant = [x for x in projects if x[0] > 0]
        chosen = sorted(relevant, key=lambda x: (-x[0], x[1])) if relevant else projects
        entries = []
        for _, _, p, cands in chosen[:max_projects]:
            sub = ", ".join(x for x in (p.get("type", ""), " / ".join(p.get("roles", []))) if x)
            entries.append({"title": p["name"], "dates": _dates(p.get("startDate"), p.get("endDate")),
                            "lines": [sub] if sub else [],
                            "bullets": _slotted(p["id"], _pick(cands, wanted, max_bullets, 2, seen)),
                            "entity": p["id"]})
        sections.append({"heading": H_PROJECTS, "entries": entries})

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
        bullets = _pick(_candidates(m["id"], m.get("facts"), rows, keywords, statuses), wanted, 3, 2, seen)
        mil.append({"title": f"{m['position']} — {m['unit']}", "dates": _dates(m.get("startDate"), m.get("endDate")),
                    "lines": [], "bullets": _slotted(m["id"], bullets), "entity": m["id"]})
    if mil:
        sections.append({"heading": H_MILITARY, "entries": mil})

    def skills(extra: dict[str, str] | None = None) -> list[dict]:
        lines = _skills(profile, wanted, skills_per_category, max_skill_categories, extra)
        langs = profile.get("languages", [])
        if langs:
            lines.append("Languages: " + ", ".join(f"{x['language']} ({x['fluency']})" for x in langs))
        return [{"heading": H_SKILLS, "entries": [{"title": "", "dates": "", "lines": lines, "bullets": []}]}] if lines else []

    location = basics.get("location", {}).get("city", "")
    contact = [x for x in (basics.get("phone", ""), basics.get("email", ""), location) if x]
    contact += [p["url"] for p in basics.get("profiles", []) if p.get("network") in ("LinkedIn", "GitHub")]
    resume = {"name": basics.get("name", ""), "contact": contact,
              "title": title_part["text"] if title_part else basics.get("label", ""),
              "summary": summary, "sections": sections + skills(), "wanted": sorted(wanted)}
    rescore(resume, keywords)
    # Wanted keywords the parts back up but the picked text doesn't show (soft skills, domains): list them as skills.
    extra = set(resume["gaps"]) & backed_keywords(profile, rows, statuses)
    if not extra:
        return resume
    category = {k.name: k.category for k in keywords}
    resume["sections"] = sections + skills({name: category[name] for name in sorted(extra)})
    return rescore(resume, keywords)


def rescore(resume: dict, keywords) -> dict:
    """Recompute which posting keywords the resume text covers (`matched`) and which it lacks (`gaps`)."""
    wanted = set(resume["wanted"])
    found = set(tag_keywords(to_markdown(resume), keywords)) & wanted
    resume["matched"], resume["gaps"] = sorted(found), sorted(wanted - found)
    return resume


# ---------------------------------------------------------------- editing a generated resume
SUMMARY_SLOT = "summary"
ENTITY_KINDS = {"work": "exp_bullet", "projects": "project_desc", "military": "military_desc"}


def slot_id(entity: str, source: str) -> str:
    """Stable key of a bullet position: the entry it belongs to and the source it was generated from."""
    return f"{entity}|{source}"


def _slotted(entity: str, bullets: list[dict]) -> list[dict]:
    for b in bullets:
        b["slot"] = slot_id(entity, b["source"])
    return bullets


def find_entity(profile: dict, entity_id: str) -> tuple[str, dict | None]:
    """(profile section, entry) for an entity id, e.g. ("work", {...}); ("", None) when absent."""
    for kind in (*ENTITY_KINDS, "education", "certificates"):
        for e in profile.get(kind, []):
            if e.get("id") == entity_id:
                return kind, e
    return "", None


def resume_slots(resume: dict) -> list[dict]:
    """Every editable piece in resume order: the summary, then each bullet, with where it sits."""
    out = [{"slot": SUMMARY_SLOT, "kind": "summary", "entity": "", "heading": H_SUMMARY, "entry": "",
            "item": resume["summary"]}]
    for sec in resume["sections"]:
        for e in sec["entries"]:
            for b in e["bullets"]:
                out.append({"slot": b["slot"], "kind": "bullet", "entity": e.get("entity", ""),
                            "heading": sec["heading"], "entry": e["title"], "item": b})
    return out


def apply_edits(resume: dict, edits: dict, keywords) -> dict:
    """Swap edited pieces in place. `edits` maps a slot to {label, text, source, status}; unknown slots are ignored."""
    wanted, placed = set(resume["wanted"]), set()
    for s in resume_slots(resume):
        e = edits.get(s["slot"])
        if not e:
            continue
        placed.add(e["source"])
        item = s["item"]
        item.update(label=e.get("label", ""), text=e["text"], source=e["source"], status=e["status"])
        if s["kind"] == "bullet":
            item["matched"] = sorted(wanted & set(tag_keywords(bullet_text(item), keywords)))
    for sec in resume["sections"]:  # a part swapped in by hand is not repeated where the generator also picked it
        for entry in sec["entries"]:
            entry["bullets"] = [b for b in entry["bullets"] if b["slot"] in edits or b["source"] not in placed]
    return rescore(resume, keywords)


SKILLS_KEY = "skills:"


def skill_label(line: str) -> str:
    """The category of a SKILLS line ("Cloud: AWS, GCP" -> "Cloud"); "" when it has none."""
    label, sep, _ = line.partition(": ")
    return label if sep else ""


def apply_changes(resume: dict, keywords, *, edits: dict | None = None, added=(), removed=()) -> dict:
    """Apply a job's hand changes in place: append `added` bullets, drop what is `removed`, then `apply_edits`.

    An added bullet is {entity, label, text, source, status}; it goes to the entry for its entity (skipped when that
    entry is not in the resume or already has that source). Edits may target added bullets.
    `removed` holds bullet slots ("entity|source"), entity ids (a whole job, project or service) and
    "skills:<Category>" (one SKILLS line). A section left empty is dropped.
    """
    entries = {e["entity"]: e for sec in resume["sections"] for e in sec["entries"] if e.get("entity")}
    wanted = set(resume["wanted"])
    for a in added:
        entry = entries.get(a["entity"])
        slot = slot_id(a["entity"], a["source"])
        if entry is None or any(b["slot"] == slot for b in entry["bullets"]):
            continue
        b = {"source": a["source"], "label": a.get("label", ""), "text": a["text"], "status": a["status"],
             "slot": slot, "added": True}
        b["matched"] = sorted(wanted & set(tag_keywords(bullet_text(b), keywords)))
        entry["bullets"].append(b)
    gone = set(removed)
    for sec in resume["sections"]:
        sec["entries"] = [e for e in sec["entries"] if e.get("entity") not in gone]
        for e in sec["entries"]:
            e["bullets"] = [b for b in e["bullets"] if b["slot"] not in gone]
            if sec["heading"] == H_SKILLS:
                e["lines"] = [x for x in e["lines"] if SKILLS_KEY + skill_label(x) not in gone]
        if sec["heading"] == H_SKILLS:
            sec["entries"] = [e for e in sec["entries"] if e["lines"]]
    resume["sections"] = [sec for sec in resume["sections"] if sec["entries"]]
    return apply_edits(resume, edits or {}, keywords)


def _similarity(a: set[str], b: set[str]) -> float:
    return len(a & b) / max(1, len(a | b))


def _rank_alternatives(cands, wanted, current_words, limit) -> list[dict]:
    for c in cands:
        c["matched"] = sorted(set(c["keywords"]) & wanted)
        c["similarity"] = round(_similarity(_words(c["text"]), current_words), 3)
    cands.sort(key=lambda c: (-len(c["matched"]), -c["similarity"], c["source"].startswith("fact:"), -c["uses"]))
    return [{k: c[k] for k in ("source", "label", "text", "status", "matched", "similarity", "entity", "section")}
            for c in cands[:limit]]


def alternatives(resume: dict, slot: str, rows: list[dict], profile: dict, keywords, *,
                 statuses=frozenset({"verified"}), limit: int = 8) -> tuple[list[dict], list[dict]]:
    """Library parts that could stand in for a slot: (same entry, other entries).

    Bullets: parts and verified facts of the same job/project/service first, then English bullets of other entries
    (for wording only: their claims belong to another employer). The summary: summary parts and the profile summary.
    Sources already in the resume are left out. Ranked by posting keywords, then similarity to the current text.
    """
    found = next((s for s in resume_slots(resume) if s["slot"] == slot), None)
    if found is None:
        return [], []
    wanted, statuses = set(resume["wanted"]), set(statuses)
    used = {s["item"]["source"] for s in resume_slots(resume)}
    current = _words(bullet_text(found["item"]))

    def part(r):
        return {"source": f"part:{r['part_id']}", "label": r["label"], "text": r["text"], "status": r["status"],
                "keywords": set(r["keywords"]), "uses": r["uses"], "entity": r["entity"], "section": r["section"]}

    if found["kind"] == "summary":
        same = [part(r) for r in rows if r["section"] in SUMMARY_SECTIONS and r["lang"] == "en"
                and r["status"] in statuses]
        base = profile.get("basics", {}).get("summary", "")
        if base:
            same.append({"source": "profile:basics.summary", "label": "", "text": base, "status": "verified",
                         "keywords": set(tag_keywords(base, keywords)), "uses": 0, "entity": "", "section": "summary"})
        same = [c for c in same if c["source"] not in used]
        return _rank_alternatives(same, wanted, current, limit), []

    entity = found["entity"]
    kind, entry = find_entity(profile, entity)
    same = []
    for c in _candidates(entity, (entry or {}).get("facts"), rows, keywords, statuses):
        if c["source"] not in used:
            r = by_source(rows, c["source"])
            same.append({**c, "entity": entity, "section": r["section"] if r else ENTITY_KINDS.get(kind, "")})
    other = [part(r) for r in rows if r["entity"] != entity and r["lang"] == "en" and r["status"] in statuses
             and r["section"] in BULLET_SECTIONS and f"part:{r['part_id']}" not in used]
    return _rank_alternatives(same, wanted, current, limit), _rank_alternatives(other, wanted, current, limit)


def by_source(rows: list[dict], source: str) -> dict | None:
    """The parts-table row a `part:<id>` source points to."""
    if not source.startswith("part:"):
        return None
    pid = source.removeprefix("part:")
    return next((r for r in rows if r["part_id"] == pid), None)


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


class PdfUnavailable(RuntimeError):
    """LibreOffice is not installed, or it could not convert the document."""


def _calibri_font() -> bool:
    """Whether LibreOffice will set Calibri in Calibri or its metric twin Carlito (not some other font)."""
    fc = shutil.which("fc-match")
    if not fc:  # no fontconfig to ask: let LibreOffice decide
        return True
    family = subprocess.run([fc, "-f", "%{family}", "Calibri"], capture_output=True, text=True).stdout
    return bool(re.search(r"Calibri|Carlito", family))


def to_pdf(resume: dict) -> bytes:
    """The .docx converted by LibreOffice, so both files have the same layout."""
    office = shutil.which("soffice") or shutil.which("libreoffice")
    if not office:
        raise PdfUnavailable("LibreOffice is not installed (sudo apt install libreoffice-writer)")
    if not _calibri_font():
        raise PdfUnavailable("the Carlito font is not installed, so the PDF would not match the .docx "
                             "(sudo apt install fonts-crosextra-carlito)")
    with tempfile.TemporaryDirectory() as tmp:
        src = Path(tmp) / "resume.docx"
        src.write_bytes(to_docx(resume))
        # A profile per call: LibreOffice refuses to run twice at once on one profile.
        cmd = [office, f"-env:UserInstallation={(Path(tmp) / 'profile').as_uri()}", "--headless",
               "--convert-to", "pdf", "--outdir", tmp, str(src)]
        try:
            subprocess.run(cmd, check=True, capture_output=True, timeout=60)
        except (subprocess.SubprocessError, OSError) as e:
            raise PdfUnavailable(f"LibreOffice could not convert the resume: {e}") from None
        out = src.with_suffix(".pdf")
        if not out.exists():
            raise PdfUnavailable("LibreOffice did not write a PDF")
        return out.read_bytes()


def file_stem(resume: dict) -> str:
    name = re.sub(r"\W+", "_", resume["name"]).strip("_") or "Resume"
    title = re.sub(r"\W+", "_", resume["title"]).strip("_")
    return f"{name}_CV" + (f"_{title}" if title else "")
