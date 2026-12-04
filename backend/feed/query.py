"""The search assistant: a plain-language request in English or Hebrew ("junior python, Tel Aviv or remote",
"ג׳וניור בלי ניסיון, משרה מלאה") turned into facets. Rule-based; nothing here calls an LLM."""
from __future__ import annotations

import re

from backend.feed.detect import (_CATEGORY_RX, _CITY_RX, _REGION_RX, CITIES, _norm_place_text, _rx, find_cities,
                                 find_regions)
from backend.feed.filters import clean_facets
from tools.keywords import Keyword

# ---------------------------------------------------------------- plain-language search ("search assistant")
_Q_RULES = [  # (facet, value, pattern); one query may trigger several
    ("level", "student", _rx(r"students?", r"interns?", r"internships?", r"סטודנט(?:/ית|ית|ים)?",
                             r"מתמח(?:ה|ים)", r"התמחות")),
    ("level", "junior", _rx(r"junior", r"juniors", r"jr", r"entry(?:[ -]level)?", r"graduates?", r"no experience",
                            r"without experience", r"ג['׳]וניור", r"מתחיל(?:/ה|ים|ה)?", r"בלי ניסיון",
                            r"ללא ניסיון")),
    ("level", "mid", _rx(r"mid(?:[ -]level)?", r"intermediate", r"בינוני(?:ת)?")),
    ("level", "senior", _rx(r"senior", r"experienced", r"בכיר(?:/ה|ה|ים)?", r"מנוסה")),
    ("level", "lead", _rx(r"team lead(?:er)?", r"tech lead", r"lead", r"principal", r"staff", r"ראש צוות")),
    ("level", "executive", _rx(r"vp", r"director", r"head of", r"סמנכ\"?״?ל")),
    ("job_type", "full_time", _rx(r"full[- ]time", r"משרה מלאה")),
    ("job_type", "part_time", _rx(r"part[- ]time", r"משרה חלקית", r"חלקית")),
    ("job_type", "contract", _rx(r"freelance(?:r)?", r"contract(?:or)?", r"פרילנס(?:ר)?")),
    ("job_type", "internship", _rx(r"internships?", r"התמחות")),
    ("job_type", "temporary", _rx(r"temporary", r"temp", r"זמני(?:ת)?")),
    ("work_model", "remote", _rx(r"remote", r"from home", r"wfh", r"מרחוק", r"מהבית")),
    ("work_model", "hybrid", _rx(r"hybrid", r"היברידי(?:ת)?")),
    ("work_model", "onsite", _rx(r"on[- ]?site", r"in[- ]office", r"from the office", r"מהמשרד")),
    ("window", "today", _rx(r"today", r"(?:last|past) 24 hours", r"היום", r"24 שעות(?: האחרונות)?")),
    ("window", "three_days", _rx(r"(?:last|past) (?:3|three) days", r"(?:3|שלושה) ימים(?: אחרונים)?")),
    ("window", "week", _rx(r"this week", r"(?:last|past) week", r"השבוע", r"שבוע(?: אחרון)?")),
    ("window", "two_weeks", _rx(r"(?:last|past) (?:2|two) weeks", r"שבועיים(?: אחרונים)?")),
    ("window", "month", _rx(r"this month", r"(?:last|past) month", r"החודש", r"חודש(?: אחרון)?")),
]
_Q_NO_EXPERIENCE = _rx(r"no experience", r"without experience", r"בלי ניסיון", r"ללא ניסיון")
_Q_YEARS = re.compile(r"(?:up to|max(?:imum)?|עד)?\s*(\d{1,2})\s*\+?\s*(?:years?|yrs?|שנות|שנים)"
                      r"|(?<![֐-׿])(שנתיים)(?![֐-׿])", re.I)
_Q_OR = _rx(r"or", r"או")
SKILL_CATEGORIES = ("Languages", "Frontend", "Backend", "Mobile", "Databases", "Cloud", "DevOps", "Testing", "AI",
                    "Systems & Networking", "Security", "Tools")  # not duties, methods or soft skills
_STOPWORDS = set("""a an the in at for and or with of to on near around i im am want looking for position positions
role roles work working only please me my any some find show jobs job opening openings hiring area
ב ל ו ה עם או של אני מחפש מחפשת מחפשים רוצה דרוש דרושה דרושים תפקיד תפקידים באזור אזור עבודה רק כל את משרות
משרה""".split())


def parse_query(text: str, keywords: list[Keyword]) -> dict:
    """Turn a plain-language request ("junior python, full time, Tel Aviv or remote", Hebrew too) into facets.

    Returns {"facets": the facets it mentions, "leftover": words it did not understand}.
    """
    found: dict = {}
    work = text

    def add(name, value):
        found.setdefault(name, [])
        if value not in found[name]:
            found[name].append(value)

    for name, value, rx in _Q_RULES:
        if rx.search(text):
            if name == "window":
                found["window"] = value
            else:
                add(name, value)
            work = rx.sub(" ", work)
    if _Q_NO_EXPERIENCE.search(text):
        found["years_max"] = 0
    elif m := _Q_YEARS.search(text):
        found["years_max"] = 2 if m.group(2) else int(m.group(1))
    work = _Q_YEARS.sub(" ", work)
    for name, rx in _CATEGORY_RX:
        if rx.search(text):
            add("category", name)
            work = rx.sub(" ", work)
    skills = [k for k in keywords if k.category in SKILL_CATEGORIES and k.regex.search(text)]
    for k in skills:
        add("skills", k.name)
        work = k.regex.sub(" ", work)
    if skills:
        found["skills_mode"] = "any" if _Q_OR.search(text) or len(skills) == 1 else "all"
    norm = _norm_place_text(work)
    for city in find_cities(text):
        add("city", city)
        norm = _CITY_RX[city].sub(" ", norm)
    for region in find_regions(text):
        if not any(CITIES[c][0] == region for c in found.get("city", [])):
            add("region", region)
        norm = _REGION_RX[region].sub(" ", norm)
    leftover = [w for w in re.split(r"[^\w֐-׿+#.]+", norm) if len(w) > 1 and w.strip(".") not in _STOPWORDS]
    return {"facets": found, "leftover": leftover}


def apply_query(facets: dict, parsed: dict, *, fresh: bool = False) -> dict:
    """Facets after a parsed query: what it mentions replaces those facets; the rest stay unless `fresh`."""
    out = clean_facets(None if fresh else facets)
    out.update({k: (list(v) if isinstance(v, list) else v) for k, v in parsed["facets"].items()})
    return clean_facets(out)
