"""Parts added or replaced in the web app, kept apart from the build so they survive rebuilds.

The parts table is regenerated from the resumes on every build, so the app records its changes in a "custom parts"
document and the build merges them back in: `added` parts are appended and `retired` parts (replaced by a newer
version) are dropped. The app also updates the parts table straight away so the change shows without a rebuild.

Custom parts document (stored in Postgres; exported as custom_parts.json):
  {"added": [{part_id, section, entity, label, text, lang, status, profile_facts, claim_group, replaces, created}],
   "retired": {old_part_id: new_part_id}}
`status` is the status chosen when saving ("verified", ...), or null to let the build's fact-check decide.
The functions here are pure: they take and return the document and the table rows; the caller stores them.
"""
from __future__ import annotations

import csv
import datetime as dt
import json
import os
from pathlib import Path

from tools.parts import Row, make_part_id, norm_key, text_lang

CSV_COLUMNS = ["part_id", "section", "entity", "group_heading", "label", "text", "lang", "keywords", "status",
               "status_note", "profile_facts", "claim_group", "uses", "tracks", "first_seen", "last_seen", "sources"]
CUSTOM_SOURCE = "custom"
GUI_NOTE = "set in the GUI"
_SAVED = ("part_id", "section", "entity", "label", "text", "lang", "status", "profile_facts", "claim_group",
          "replaces", "created")


def cell(value) -> str:
    if isinstance(value, (list, tuple)):
        return "; ".join(str(v) for v in value)
    return str(value)


def write_part_dicts(rows: list[dict], path) -> None:
    """Write parts-table rows held as dicts (list cells as lists), the same format build_components writes."""
    path = Path(path)
    tmp = path.with_suffix(path.suffix + ".tmp")
    with open(tmp, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f, quoting=csv.QUOTE_MINIMAL)
        w.writerow(CSV_COLUMNS)
        for r in rows:
            w.writerow([cell(r.get(c, "")) for c in CSV_COLUMNS])
    os.replace(tmp, path)


def normalize_custom(data) -> dict:
    data = data or {}
    return {"added": list(data.get("added", [])), "retired": dict(data.get("retired", {}))}


def load_custom(path) -> dict:
    """Read a custom_parts.json file (used by the one-time import)."""
    path = Path(path)
    return normalize_custom(json.loads(path.read_text(encoding="utf-8")) if path.exists() else {})


def new_part(section: str, entity: str, label: str, text: str, keywords, *, status: str | None,
             profile_facts=(), claim_group: str = "", replaces: str = "", today: dt.date | None = None) -> dict:
    """A full parts-table row for text written in the GUI."""
    label, text = (label or "").strip(), text.strip()
    day = (today or dt.date.today()).isoformat()
    return {"part_id": make_part_id(section, entity, norm_key(label, text)), "section": section, "entity": entity,
            "group_heading": "", "label": label, "text": text, "lang": text_lang(f"{label} {text}"),
            "keywords": sorted(keywords), "status": status or "unreviewed",
            "status_note": GUI_NOTE if status else "added in the GUI; not fact-checked yet",
            "profile_facts": list(profile_facts), "claim_group": claim_group, "uses": 0, "tracks": [CUSTOM_SOURCE],
            "first_seen": day, "last_seen": day, "sources": [CUSTOM_SOURCE], "replaces": replaces,
            "saved_status": status}


def _record(part: dict) -> dict:
    rec = {k: part.get(k, "") for k in _SAVED}
    rec["status"] = part.get("saved_status")
    rec["created"] = part["first_seen"]
    return rec


def record_part(custom: dict, rows: list[dict], part: dict, retire: str = "") -> tuple[dict, list[dict]]:
    """Record `part` in the custom document and the table rows; with `retire`, it takes that part's place."""
    data = normalize_custom(custom)
    data["added"] = [a for a in data["added"] if a["part_id"] not in (part["part_id"], retire)] + [_record(part)]
    if retire and retire != part["part_id"]:
        data["retired"][retire] = part["part_id"]
        for old, new in data["retired"].items():  # a replaced replacement: point older ids at the newest
            if new == retire:
                data["retired"][old] = part["part_id"]
    data["retired"].pop(part["part_id"], None)
    row = {k: part[k] for k in CSV_COLUMNS}
    out, placed = [], False
    for r in rows:  # the new row takes the retired row's place; otherwise it goes last
        if r["part_id"] == part["part_id"] or (r["part_id"] == retire and placed):
            continue
        if r["part_id"] == retire:
            out.append(row)
            placed = True
        else:
            out.append(r)
    if not placed:
        out.append(row)
    return data, out


def add_part(custom: dict, rows: list[dict], part: dict) -> tuple[dict, list[dict]]:
    """Record a new part and add it to the parts table."""
    return record_part(custom, rows, part)


def replace_part(custom: dict, rows: list[dict], old_id: str, part: dict) -> tuple[dict, list[dict]]:
    """Record `part` as the replacement of `old_id` (which is retired) and swap it into the parts table.

    The replacement keeps the old part's claim group and profile facts when it has none of its own.
    """
    old = next((r for r in rows if r["part_id"] == old_id), None)
    if old:
        part = {**part, "claim_group": part.get("claim_group") or old.get("claim_group", ""),
                "profile_facts": part.get("profile_facts") or list(old.get("profile_facts", []))}
    return record_part(custom, rows, {**part, "replaces": old_id}, retire=old_id)


def apply_custom(rows: list[Row], custom: dict) -> list[Row]:
    """For the build: drop retired parts and append the parts added in the GUI (once each)."""
    retired = set(custom.get("retired", {}))
    out = [r for r in rows if r.part_id not in retired]
    have = {r.part_id for r in out}
    for a in custom.get("added", []):
        if a["part_id"] in have or a["part_id"] in retired:
            continue
        have.add(a["part_id"])
        day = a.get("created", "")
        out.append(Row(part_id=a["part_id"], section=a["section"], entity=a.get("entity", ""), group_heading="",
                       label=a.get("label", ""), text=a["text"], lang=a.get("lang") or text_lang(a["text"]), uses=0,
                       sources=[CUSTOM_SOURCE], tracks=[CUSTOM_SOURCE], first_seen=day, last_seen=day,
                       profile_facts=tuple(a.get("profile_facts", [])), claim_group=a.get("claim_group", "")))
    return out


def custom_status(custom: dict) -> dict[str, dict]:
    """part_id -> the saved record, for added parts whose status was chosen in the GUI."""
    return {a["part_id"]: a for a in custom.get("added", []) if a.get("status")}
