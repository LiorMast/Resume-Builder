import datetime as dt
import json
import math

import pytest

from tests.profile_fixture import mini_profile
from tools.profile_edit import (KEEP_BACKUPS, blank_like, dump_profile, entry_title, from_table_rows, is_table,
                                save_profile, table_columns, to_table_rows, validate_profile)


def full_profile():
    p = mini_profile()
    p.update({"meta": {"lastModified": "2026-01-01"}, "basics": {"name": "Test Person"}, "skills": [],
              "softSkills": [], "assessments": [], "targetTracks": []})
    return p


def roundtrip(records, edit=lambda rows: rows):
    rows = list(enumerate(to_table_rows(records)))
    return from_table_rows(edit(rows), records)


SKILLS = [{"name": "Bash", "tier": "evidenced", "evidence": ["a.b", "course: C"], "resumeCount": 65},
          {"name": "Go", "tier": "rare", "evidence": []}]


def test_is_table():
    assert is_table(SKILLS)
    assert not is_table([])
    assert not is_table([{"a": {"nested": 1}}])
    assert not is_table([{"a": ["x; y"]}])  # the separator inside an item would not survive a round-trip
    assert not is_table(["text", {"a": 1}])


def test_table_columns():
    cols, list_cols, int_cols = table_columns(SKILLS)
    assert cols == ["name", "tier", "evidence", "resumeCount"]
    assert list_cols == {"evidence"} and int_cols == {"resumeCount"}


def test_unchanged_table_roundtrips_exactly():
    assert to_table_rows(SKILLS)[0]["evidence"] == "a.b; course: C"
    assert roundtrip(SKILLS) == SKILLS


def test_roundtrip_like_a_dataframe():
    """A data editor fills absent cells with NaN/None and turns int columns with gaps into floats."""
    def as_frame(rows):
        return [(i, {"name": r["name"], "tier": r["tier"], "evidence": r.get("evidence"),
                     "resumeCount": float(r["resumeCount"]) if "resumeCount" in r else math.nan}) for i, r in rows]
    out = roundtrip(SKILLS, as_frame)
    assert out == SKILLS
    assert isinstance(out[0]["resumeCount"], int)


def test_mixed_int_float_column_keeps_each_type():
    courses = [{"name": "A", "credits": 4}, {"name": "B", "credits": 2.5}]
    floats = lambda rows: [(i, dict(r, credits=float(r["credits"]))) for i, r in rows]  # noqa: E731
    out = roundtrip(courses, floats)
    assert out == courses and type(out[0]["credits"]) is int and type(out[1]["credits"]) is float


def test_edit_add_and_delete_rows():
    def edit(rows):
        rows = [rows[0]]  # Go deleted
        rows[0][1]["evidence"] = "x ;y;;"
        return rows + [(7, {"name": "Rust", "tier": "listed", "evidence": None, "resumeCount": None})]
    assert roundtrip(SKILLS, edit) == [
        {"name": "Bash", "tier": "evidenced", "evidence": ["x", "y"], "resumeCount": 65},
        {"name": "Rust", "tier": "listed"}]


def test_numpy_values_become_plain():
    np = pytest.importorskip("numpy")
    out = from_table_rows([(0, {"name": "Bash", "resumeCount": np.int64(3)})], [{"name": "Bash", "resumeCount": 1}])
    json.dumps(out)
    assert type(out[0]["resumeCount"]) is int


def test_blank_like_and_entry_title():
    entry = {"id": "x", "grade": 97, "avg": 9.5, "ok": True, "facts": [{"id": "x.a"}], "he": {"name": "שם"}}
    assert blank_like(entry) == {"id": "", "grade": 0, "avg": 0.0, "ok": False, "facts": [], "he": {"name": ""}}
    assert entry_title({"id": "dell", "name": "Dell"}, "?") == "Dell"
    assert entry_title({"language": "Hebrew"}, "?") == "Hebrew"
    assert entry_title({"name": " "}, "Entry 2") == "Entry 2"


def test_validate_accepts_good_profile():
    assert validate_profile(full_profile()) == []


@pytest.mark.parametrize("break_it, message", [
    (lambda p: p.pop("skills"), "Missing section 'skills'"),
    (lambda p: p["basics"].update(name=""), "basics.name is empty"),
    (lambda p: p["work"].append(dict(p["work"][0], facts=[])), "Duplicate entry id 'dell'"),
    (lambda p: p["work"][0]["facts"][0].update(id="other.docs"), "must start with 'dell.'"),
    (lambda p: p["work"][0]["facts"][1].update(id="dell.docs"), "Duplicate fact id 'dell.docs'"),
    (lambda p: p["work"][0]["facts"][0].update(status="maybe"), "status must be one of"),
    (lambda p: p["work"][0]["facts"][0].update(text=" "), "has no text"),
    (lambda p: p["skillInventory"][0].update(tier="great"), "tier must be one of"),
    (lambda p: p["skillInventory"].append({"name": "Linux", "tier": "rare"}), "Duplicate skill 'Linux'"),
])
def test_validate_reports_problems(break_it, message):
    p = full_profile()
    break_it(p)
    errs = validate_profile(p)
    assert any(message in e for e in errs), errs


def test_save_backs_up_and_stamps(tmp_path):
    path = tmp_path / "profile.json"
    path.write_text("old", encoding="utf-8")
    p = full_profile()
    backup = save_profile(path, p, today=dt.date(2026, 11, 26))
    assert backup.read_text(encoding="utf-8") == "old"
    assert backup.parent == tmp_path / "backups"
    saved = json.loads(path.read_text(encoding="utf-8"))
    assert saved["meta"]["lastModified"] == "2026-11-26"
    assert path.read_text(encoding="utf-8") == dump_profile(saved)
    assert not list(tmp_path.glob("*.tmp"))


def test_save_keeps_non_ascii_and_limits_backups(tmp_path):
    path = tmp_path / "profile.json"
    p = full_profile()
    p["basics"]["he"] = {"name": "ליאור"}
    assert save_profile(path, p) is None  # nothing to back up yet
    assert "ליאור" in path.read_text(encoding="utf-8")
    for _ in range(KEEP_BACKUPS + 3):
        save_profile(path, p)
    assert len(list((tmp_path / "backups").iterdir())) == KEEP_BACKUPS


def test_save_refuses_invalid_profile(tmp_path):
    path = tmp_path / "profile.json"
    path.write_text("old", encoding="utf-8")
    p = full_profile()
    p["basics"]["name"] = ""
    with pytest.raises(ValueError, match="basics.name"):
        save_profile(path, p)
    assert path.read_text(encoding="utf-8") == "old"
