"""Keyword dictionary: loading, deterministic matching, skill-token stats, keyword index."""
from __future__ import annotations

import json
import re
from collections import Counter
from dataclasses import dataclass
from pathlib import Path

CATEGORIES = ("Languages", "Frontend", "Backend", "Mobile", "Databases", "Cloud", "DevOps", "Testing", "AI",
              "Systems & Networking", "Security", "Tools", "Methodologies", "Duties & Domains", "Soft Skills")

INDEX_COLUMNS = ["keyword", "category", "aliases", "profile_tier", "n_parts", "n_verified", "n_resumes", "sections",
                 "verified_part_ids"]

_HEB = re.compile(r"[֐-׿]")
_HEB_PREFIX = "[והבלמשכ]{0,2}"  # "ובבדיקות"


@dataclass
class Keyword:
    name: str
    category: str
    regex: re.Pattern
    aliases: tuple[str, ...] = ()
    hints: tuple[str, ...] = ()  # the regex can only match text whose _fold holds one of these; () always runs it


def _fold(text: str) -> str:
    """Case-folded, whitespace collapsed to single spaces: where `hints` are looked for."""
    return " ".join(text.casefold().split())


def _alias_regex(alias: str) -> str:
    body = r"\s+".join(re.escape(word) for word in alias.split())
    if _HEB.search(alias):
        return rf"(?<![֐-׿]){_HEB_PREFIX}{body}(?![֐-׿])"
    return rf"(?<![\w#+.]){body}(?![\w#+])"


def load_keywords(path) -> list[Keyword]:
    return parse_keywords(json.loads(Path(path).read_text(encoding="utf-8")))


def parse_keywords(data: dict) -> list[Keyword]:
    """Compile a keyword dictionary ({name: {category, aliases, pattern?}}, the keywords.json format)."""
    out = []
    for name, entry in data.items():
        alts = []
        aliases = tuple(entry.get("aliases", []))
        if aliases:
            alts.append("(?i:" + "|".join(_alias_regex(a) for a in aliases) + ")")
        if entry.get("pattern"):
            alts.append("(?:" + entry["pattern"] + ")")
        hints = () if entry.get("pattern") else tuple(_fold(a) for a in aliases)
        # ASCII: \w and \b leave Hebrew letters out, so "בJava" (a prefix letter, no hyphen) still matches
        out.append(Keyword(name=name, category=entry["category"], regex=re.compile("|".join(alts), re.ASCII),
                           aliases=aliases, hints=hints))
    return out


def tag_keywords(text: str, keywords: list[Keyword]) -> list[str]:
    """The keywords found in `text`. A plain substring check skips most regexes (several times faster on postings)."""
    folded = _fold(text)
    return sorted({k.name for k in keywords
                   if (not k.hints or any(h in folded for h in k.hints)) and k.regex.search(text)})


def skill_token_stats(rows) -> Counter:
    stats: Counter = Counter()
    for r in rows:
        if r.section != "skills_line":
            continue
        for tok in re.split(r"\s*[|,•]\s*", r.text):
            tok = tok.strip(" .;")
            if 1 < len(tok) < 60:
                stats[tok] += r.uses
    return stats


def coverage(token_counts: Counter, keywords: list[Keyword]) -> tuple[float, Counter]:
    unmapped = Counter({t: n for t, n in token_counts.items() if not tag_keywords(t, keywords)})
    total = sum(token_counts.values())
    return (1 - sum(unmapped.values()) / total) if total else 1.0, unmapped


def build_keyword_index(rows, keywords: list[Keyword], tiers: dict[str, str] | None = None) -> list[dict]:
    tiers = tiers or {}
    index = []
    for k in keywords:
        hits = [r for r in rows if k.name in r.keywords]
        verified = sorted((r for r in hits if r.status == "verified"), key=lambda r: (-r.uses, r.part_id))
        sections = Counter(r.section for r in hits)
        index.append({
            "keyword": k.name, "category": k.category, "aliases": "; ".join(k.aliases),
            "profile_tier": tiers.get(k.name, ""), "n_parts": len(hits), "n_verified": len(verified),
            "n_resumes": len({s for r in hits for s in r.sources}),
            "sections": "; ".join(f"{s}:{n}" for s, n in sections.most_common()),
            "verified_part_ids": "; ".join(r.part_id for r in verified[:30]),
        })
    index.sort(key=lambda d: (CATEGORIES.index(d["category"]), -d["n_resumes"], d["keyword"]))
    return index
