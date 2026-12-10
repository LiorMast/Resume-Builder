import datetime as dt

import pytest

from tests.profile_fixture import mini_profile
from tools.profile_edit import prepare_profile, validate_profile


def full_profile():
    p = mini_profile()
    p.update({"meta": {"lastModified": "2026-01-01"}, "basics": {"name": "Test Person"}, "skills": [],
              "softSkills": [], "assessments": [], "targetTracks": []})
    return p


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


@pytest.mark.parametrize("break_it, message", [
    (lambda p: p["work"][0].update(position=" "), "'dell' needs a Title (position)"),
    (lambda p: p["work"][0].pop("name"), "'dell' needs a Company (name)"),
    (lambda p: p["work"][0].pop("endDate"), "'dell' is missing the field 'endDate'"),
    (lambda p: p["projects"].append({"id": "app", "name": "App", "facts": []}), "'app' is missing the field 'type'"),
    (lambda p: p["certificates"].append({"id": "aws", "name": "", "issuer": "", "date": "", "type": "", "note": "",
                                         "facts": []}), "'aws' needs a Name (name)"),
    (lambda p: p["languages"].append({"language": "English"}), "languages[1] needs a Fluency (fluency)"),
])
def test_validate_reports_fields_the_generator_reads(break_it, message):
    p = full_profile()
    break_it(p)
    errs = validate_profile(p)
    assert any(message in e for e in errs), errs


def test_validate_accepts_empty_optional_fields():
    p = full_profile()
    p["certificates"].append({"id": "aws", "name": "AWS", "issuer": "", "date": "", "type": "", "note": "", "facts": []})
    assert validate_profile(p) == []
