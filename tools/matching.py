"""Rank resume parts against a set of keywords (e.g. the keywords found in a job posting)."""
from __future__ import annotations

import csv
from pathlib import Path

# Order in which sections appear in an assembled resume draft.
SECTION_ORDER = ("title", "summary", "summary_expertise", "summary_responsibilities", "summary_achievements",
                 "key_achievement", "exp_header", "exp_group", "exp_bullet", "project_header", "project_desc",
                 "military_header", "military_desc", "edu_line", "coursework", "cert", "skills_line", "languages",
                 "cover_letter")

LIST_COLUMNS = ("keywords", "profile_facts", "tracks", "sources")


def split_list(cell: str) -> list[str]:
    return [x for x in (cell or "").split("; ") if x]


def load_parts(path) -> list[dict]:
    """Read resume_parts.csv; list cells become lists and `uses` an int."""
    with open(Path(path), encoding="utf-8-sig", newline="") as f:
        rows = list(csv.DictReader(f))
    for r in rows:
        for c in LIST_COLUMNS:
            r[c] = split_list(r.get(c, ""))
        r["uses"] = int(r.get("uses") or 0)
    return rows


def section_rank(section: str) -> int:
    return SECTION_ORDER.index(section) if section in SECTION_ORDER else len(SECTION_ORDER)


def rank_parts(rows: list[dict], wanted: set[str], *, statuses: set[str] | None = None,
               langs: set[str] | None = None, one_per_claim: bool = True, require_match: bool = True) -> list[dict]:
    """Parts sharing at least one wanted keyword (any part, without `require_match`), best first.

    Score = number of wanted keywords the part covers; ties go to the part used in more resumes.
    With `one_per_claim`, paraphrases of the same claim (same `claim_group`) keep only their best version.
    Each returned dict is a copy of the row with `matched` (sorted list) and `score` added.
    """
    out = []
    for r in rows:
        if statuses is not None and r["status"] not in statuses:
            continue
        if langs is not None and r["lang"] not in langs:
            continue
        matched = sorted(wanted.intersection(r["keywords"]))
        if matched or not require_match:
            out.append({**r, "matched": matched, "score": len(matched)})
    out.sort(key=lambda r: (-r["score"], -r["uses"], r["part_id"]))
    if one_per_claim:
        seen, kept = set(), []
        for r in out:
            group = r.get("claim_group")
            if group and group in seen:
                continue
            seen.add(group)
            kept.append(r)
        out = kept
    return out


def coverage_gaps(rows: list[dict], wanted: set[str], statuses: set[str]) -> list[str]:
    """Wanted keywords that no part with an allowed status covers."""
    covered = {k for r in rows if r["status"] in statuses for k in r["keywords"]}
    return sorted(wanted - covered)


def draft_text(parts: list[dict]) -> str:
    """Plain-text draft: picked parts in resume order, one block per section."""
    lines, current = [], None
    for r in sorted(parts, key=lambda r: (section_rank(r["section"]), r.get("entity", ""), -r["uses"])):
        if r["section"] != current:
            current = r["section"]
            lines.append(f"\n## {current}")
        label = f"{r['label']}: " if r.get("label") else ""
        bullet = "- " if current in ("exp_bullet", "project_desc", "military_desc", "key_achievement") else ""
        lines.append(f"{bullet}{label}{r['text']}")
    return "\n".join(lines).strip() + "\n"
