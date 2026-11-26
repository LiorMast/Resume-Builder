"""Helpers for the GUI profile editor: table round-trips, blank entries, validation and safe saving.

Kept free of Streamlit so it can be unit-tested.
"""
from __future__ import annotations

import datetime as dt
import json
import math
import os
from pathlib import Path

REQUIRED_SECTIONS = ("meta", "basics", "work", "military", "education", "certificates", "projects", "skills",
                     "skillInventory", "softSkills", "assessments", "languages", "targetTracks")
ENTITY_SECTIONS = ("work", "military", "education", "certificates", "projects")
FACT_STATUSES = ("verified", "unconfirmed")
SKILL_TIERS = ("evidenced", "listed", "rare", "rejected")
LIST_SEP = "; "  # how a list of strings is shown inside one table cell
KEEP_BACKUPS = 20


def _scalar(v) -> bool:
    return v is None or isinstance(v, (str, int, float, bool))


def _str_list(v) -> bool:
    return isinstance(v, list) and all(isinstance(x, str) and LIST_SEP.strip() not in x for x in v)


def is_table(value) -> bool:
    """A list of flat dicts (values are scalars or lists of strings) that can be edited as one table."""
    return (isinstance(value, list) and bool(value) and all(isinstance(r, dict) for r in value)
            and all(_scalar(v) or _str_list(v) for r in value for v in r.values()))


def table_columns(records: list[dict]) -> tuple[list[str], set[str], set[str]]:
    """Column order (first-seen), the columns holding lists, and the columns holding only ints."""
    cols: list[str] = []
    for r in records:
        cols += [k for k in r if k not in cols]
    list_cols = {c for c in cols if any(isinstance(r.get(c), list) for r in records)}
    vals = {c: [r[c] for r in records if c in r and r[c] is not None] for c in cols}
    int_cols = {c for c in cols if vals[c] and all(isinstance(v, int) and not isinstance(v, bool) for v in vals[c])}
    return cols, list_cols, int_cols


def to_table_rows(records: list[dict]) -> list[dict]:
    """Rows for a data editor: list cells become 'a; b' strings."""
    _, list_cols, _ = table_columns(records)
    return [{k: LIST_SEP.join(v) if k in list_cols else v for k, v in r.items()} for r in records]


def _missing(v) -> bool:
    return v is None or (isinstance(v, float) and math.isnan(v))


def _plain(v):
    """numpy scalars -> Python scalars, so the result is JSON-serialisable."""
    return v.item() if hasattr(v, "item") and not isinstance(v, (str, bytes)) else v


def from_table_rows(rows: list[tuple[object, dict]], original: list[dict]) -> list[dict]:
    """Turn edited rows back into records.

    `rows` are (index, row) pairs as a data editor returns them; an index inside `original` maps the row to the
    record it was made from, so keys that record did not have are not added just because the cell is empty.
    """
    cols, list_cols, int_cols = table_columns(original)
    out = []
    for idx, row in rows:
        orig = original[idx] if isinstance(idx, int) and 0 <= idx < len(original) else {}
        rec = {}
        for k in [*orig, *(c for c in cols if c not in orig), *(c for c in row if c not in cols and c not in orig)]:
            if k not in row:
                continue
            v = _plain(row[k])
            if _missing(v):
                continue
            if k in list_cols:
                v = [x.strip() for x in str(v).split(LIST_SEP.strip()) if x.strip()]
                if not v and k not in orig:
                    continue
            elif isinstance(v, float) and v.is_integer() and (
                    k in int_cols or (isinstance(orig.get(k), int) and not isinstance(orig.get(k), bool))):
                v = int(v)
            elif v == "" and k not in orig:
                continue
            rec[k] = v
        if rec:
            out.append(rec)
    return out


def blank_like(value):
    """An empty value with the same shape, used as the template for a new entry."""
    if isinstance(value, dict):
        return {k: blank_like(v) for k, v in value.items()}
    if isinstance(value, list):
        return []
    if isinstance(value, bool):
        return False
    if isinstance(value, (int, float)):
        return type(value)(0)
    return "" if isinstance(value, str) else None


def entry_title(entry: dict, fallback: str) -> str:
    for k in ("name", "position", "institution", "unit", "language", "id"):
        if isinstance(entry.get(k), str) and entry[k].strip():
            return entry[k]
    return fallback


def validate_profile(profile) -> list[str]:
    """Problems that would break the generator or the build. An empty list means the profile can be saved."""
    if not isinstance(profile, dict):
        return ["The profile must be a JSON object."]
    errs = [f"Missing section '{k}'." for k in REQUIRED_SECTIONS if k not in profile]
    basics = profile.get("basics")
    if not isinstance(basics, dict) or not str(basics.get("name", "")).strip():
        errs.append("basics.name is empty.")
    ids: set[str] = set()
    fact_ids: set[str] = set()
    for sec in ENTITY_SECTIONS:
        entries = profile.get(sec, [])
        if not isinstance(entries, list):
            errs.append(f"'{sec}' must be a list.")
            continue
        for i, e in enumerate(entries):
            where = f"{sec}[{i}]"
            if not isinstance(e, dict):
                errs.append(f"{where} must be an object.")
                continue
            eid = str(e.get("id", "")).strip()
            if not eid:
                errs.append(f"{where} has no id.")
            elif eid in ids:
                errs.append(f"Duplicate entry id '{eid}'.")
            ids.add(eid)
            for f in e.get("facts", []):
                fid = str(f.get("id", "")).strip() if isinstance(f, dict) else ""
                if not fid:
                    errs.append(f"A fact in {eid or where} has no id.")
                    continue
                if eid and not fid.startswith(eid + "."):
                    errs.append(f"Fact id '{fid}' must start with '{eid}.'.")
                if fid in fact_ids:
                    errs.append(f"Duplicate fact id '{fid}'.")
                fact_ids.add(fid)
                if not str(f.get("text", "")).strip():
                    errs.append(f"Fact '{fid}' has no text.")
                if f.get("status") not in FACT_STATUSES:
                    errs.append(f"Fact '{fid}' status must be one of {', '.join(FACT_STATUSES)}.")
    names: set[str] = set()
    for s in profile.get("skillInventory", []) if isinstance(profile.get("skillInventory"), list) else []:
        name = str(s.get("name", "")).strip() if isinstance(s, dict) else ""
        if not name:
            errs.append("A skillInventory row has no name.")
            continue
        if name in names:
            errs.append(f"Duplicate skill '{name}' in skillInventory.")
        names.add(name)
        if s.get("tier") not in SKILL_TIERS:
            errs.append(f"Skill '{name}' tier must be one of {', '.join(SKILL_TIERS)}.")
    return errs


def dump_profile(profile: dict) -> str:
    return json.dumps(profile, indent=2, ensure_ascii=False) + "\n"


def save_profile(path: Path, profile: dict, today: dt.date | None = None) -> Path | None:
    """Back up the current file, stamp meta.lastModified and write atomically. Returns the backup path."""
    errs = validate_profile(profile)
    if errs:
        raise ValueError("; ".join(errs))
    if isinstance(profile.get("meta"), dict):
        profile["meta"]["lastModified"] = (today or dt.date.today()).isoformat()
    backup = None
    if path.exists():
        bdir = path.parent / "backups"
        bdir.mkdir(exist_ok=True)
        stamp = dt.datetime.now().strftime("%Y%m%d-%H%M%S-%f")
        backup = bdir / f"{path.stem}-{stamp}{path.suffix}"
        backup.write_bytes(path.read_bytes())
        for old in sorted(bdir.glob(f"{path.stem}-*{path.suffix}"))[:-KEEP_BACKUPS]:
            old.unlink()
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(dump_profile(profile), encoding="utf-8")
    os.replace(tmp, path)
    return backup
