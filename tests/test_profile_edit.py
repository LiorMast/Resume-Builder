import datetime as dt

import pytest

from tests.profile_fixture import mini_profile
from tools.profile_edit import blank_like, entry_title, prepare_profile, validate_profile


def full_profile():
    p = mini_profile()
    p.update({"meta": {"lastModified": "2026-01-01"}, "basics": {"name": "Test Person"}, "skills": [],
              "softSkills": [], "assessments": [], "targetTracks": []})
    return p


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


def test_prepare_stamps_and_refuses_invalid():
    p = full_profile()
    assert prepare_profile(p, today=dt.date(2026, 11, 26))["meta"]["lastModified"] == "2026-11-26"
    p["basics"]["name"] = ""
    with pytest.raises(ValueError, match="basics.name"):
        prepare_profile(p)
