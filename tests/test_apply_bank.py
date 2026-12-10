"""The field bank: seeded fields, values read from the profile, validation, learning from approved answers."""
import pytest

from backend.apply import bank
from backend.apply.model import normalize
from tests.test_api import client  # noqa: F401  (the app with a profile, for the routes)

PROFILE = {"basics": {"name": "Dana Levi Cohen", "email": "d@x.io", "phone": "050-1234567",
                      "location": {"city": "Haifa"},
                      "profiles": [{"network": "LinkedIn", "url": "https://linkedin.com/in/d"}]},
           "work": [{"name": "Old", "position": "QA", "endDate": "2020"}, {"name": "Acme", "position": "Dev"}]}


def by_key(fields):
    return {f["key"]: f for f in fields}


def test_normalize_drops_marks_punctuation_and_required_hints():
    assert normalize("Mobile Phone *") == "mobile phone"
    assert normalize("* שם פרטי") == "שם פרטי"
    assert normalize("דוא״ל") == normalize('דוא"ל') == "דוא ל"
    assert normalize("LinkedIn (optional)") == "linkedin"
    assert normalize("שָׁלוֹם") == "שלום"


def test_seed_reads_profile_and_marks_confirmed():
    by = by_key(bank.seed())
    assert bank.value_of(by["first_name"], PROFILE) == "Dana" and bank.value_of(by["last_name"], PROFILE) == "Levi Cohen"
    assert bank.value_of(by["full_name"], PROFILE) == "Dana Levi Cohen"
    assert bank.value_of(by["linkedin"], PROFILE) == "https://linkedin.com/in/d"
    assert bank.value_of(by["github"], PROFILE) == ""
    assert bank.value_of(by["current_company"], PROFILE) == "Acme" and bank.value_of(by["current_title"], PROFILE) == "Dev"
    assert bank.value_of(by["city"], PROFILE) == "Haifa" and bank.value_of(by["country"], PROFILE) == "Israel"
    assert by["email"]["confirmed"] and not by["work_authorization"]["confirmed"]
    assert by["id_number"]["sensitive"] and not by["city"]["sensitive"]
    assert by["work_authorization"]["value"] == "Yes" and by["sponsorship"]["value"] == "No"
    assert "שם פרטי" in by["first_name"]["aliases"] and by["resume"]["kind"] == "file"
    assert all(f["questions"] == [] for f in by.values())


def test_views_flag_missing_values():
    views = by_key(bank.views(bank.seed(), PROFILE))
    assert views["id_number"]["missing"] and views["id_number"]["resolved"] == ""
    assert not views["email"]["missing"] and views["email"]["resolved"] == "d@x.io"
    assert not views["resume"]["missing"] and not views["cover_letter"]["missing"]


def test_clean_fills_defaults_and_drops_view_keys():
    [*_, added] = bank.clean([*bank.seed(), {"key": "notes", "label": "Notes", "kind": "long_text",
                                             "resolved": "x", "missing": True}])
    assert added == {"key": "notes", "label": "Notes", "aliases": [], "kind": "long_text", "value": "", "source": "own",
                     "sensitive": False, "confirmed": False, "questions": []}


def test_clean_rejects_bad_fields():
    seeded = bank.seed()
    with pytest.raises(ValueError, match="key"):
        bank.clean([*seeded, {"key": "Bad Key", "label": "x", "kind": "text"}])
    with pytest.raises(ValueError, match="twice"):
        bank.clean([*seeded, {**seeded[0]}])
    with pytest.raises(ValueError, match="kind"):
        bank.clean([*seeded, {"key": "x", "label": "x", "kind": "colour"}])
    with pytest.raises(ValueError, match="resume"):
        bank.clean([f for f in seeded if f["key"] != "resume"])
    with pytest.raises(ValueError, match="profile"):
        bank.clean([*seeded, {"key": "x", "label": "x", "kind": "text", "source": "profile:basics.nowhere"}])


def test_learn_value_alias_and_confirmation():
    question = {"id": "q1", "label": "Expected monthly salary *", "kind": "text", "options": []}
    answer = {"qid": "q1", "value": "20,000 ILS", "field": "salary_expectation", "source": "guessed", "known": False,
              "save": "bank"}
    learned = by_key(bank.learn(bank.seed(), question, answer))["salary_expectation"]
    assert learned["value"] == "20,000 ILS" and learned["confirmed"]
    assert "Expected monthly salary" in learned["aliases"]


def test_learn_past_choice_question():
    question = {"id": "q2", "label": "Do you need relocation help?", "kind": "yes_no", "options": ["כן", "לא"]}
    answer = {"qid": "q2", "value": "לא", "field": "relocate", "source": "ai_mapped", "known": False, "save": "bank"}
    once = bank.learn(bank.seed(), question, answer)
    twice = bank.learn(once, question, {**answer, "value": "כן"})
    assert by_key(twice)["relocate"]["questions"] == [
        {"text": "do you need relocation help", "options": ["כן", "לא"], "value": "כן"}]


def test_learn_profile_linked_keeps_its_source():
    question = {"id": "q3", "label": "Mobile number", "kind": "text", "options": []}
    answer = {"qid": "q3", "value": "050-1234567", "field": "phone", "source": "ai_mapped", "known": False,
              "save": "bank"}
    phone = by_key(bank.learn(bank.seed(), question, answer))["phone"]
    assert phone["source"] == "profile:basics.phone" and phone["value"] == "" and "Mobile number" in phone["aliases"]


def test_learn_new_field_and_job_only():
    seeded = bank.seed()
    question = {"id": "q4", "label": "Why do you want to join us?", "kind": "long_text", "options": []}
    answer = {"qid": "q4", "value": "Because…", "field": "", "source": "ai_drafted", "known": False, "save": "bank"}
    once = bank.learn(seeded, question, answer)
    new = once[-1]
    assert (new["key"], new["label"], new["kind"], new["value"], new["confirmed"]) == (
        "why_do_you_want_to_join_us", "Why do you want to join us?", "long_text", "Because…", True)
    assert bank.learn(once, question, answer)[-1]["key"] == "why_do_you_want_to_join_us_2"
    assert bank.learn(seeded, question, {**answer, "save": "job"}) == seeded
    bank.clean(once)  # what learn makes is valid


@pytest.mark.usefixtures("db")
def test_routes_get_put(client):  # noqa: F811
    r = client.get("/api/field-bank")
    assert r.status_code == 200
    fields = r.json["fields"]
    assert any(f["key"] == "resume" for f in fields) and any(f["missing"] for f in fields)
    fields[0]["aliases"] = ["Given name"]
    r = client.put("/api/field-bank", json={"fields": fields})
    assert r.status_code == 200 and r.json["fields"][0]["aliases"] == ["Given name"]
    assert client.get("/api/field-bank").json["fields"][0]["aliases"] == ["Given name"]
    r = client.put("/api/field-bank", json={"fields": [{"key": "x y"}]})
    assert r.status_code == 400 and r.json["error"]
