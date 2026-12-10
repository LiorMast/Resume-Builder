"""Which recipe runs a form page, and when a site is trusted to submit on its own (no browser)."""
import json
from pathlib import Path

from backend import store
from backend.apply import sites
from backend.apply.sites import GENERIC, Recipe, is_trusted, pick_recipe, trust

RECORDED = [{"key": "recorded:acme", "name": "Acme careers", "pattern": "stub.example/careers/*", "steps": [],
             "submit_step": 0, "created_at": "2026-12-10T00:00:00"}]


class Stub(Recipe):
    key, name = "stub", "Stub site"

    def matches(self, url):
        return "stub.example" in url


def test_pick_order(monkeypatch):
    monkeypatch.setattr(sites, "BUILTIN", [Stub()])
    assert pick_recipe("https://stub.example/careers/1", RECORDED).key == "recorded:acme"
    assert pick_recipe("https://stub.example/jobs/1", RECORDED).key == "stub"
    assert pick_recipe("https://other.example/jobs/1", RECORDED) is GENERIC
    assert pick_recipe("https://stub.example/careers/1", RECORDED, forced="generic") is GENERIC
    assert pick_recipe("https://other.example/jobs/1", RECORDED, forced="stub").key == "stub"
    assert pick_recipe("https://other.example/jobs/1", RECORDED, forced="recorded:acme").key == "recorded:acme"
    assert pick_recipe("https://stub.example/jobs/1", RECORDED, forced="recorded:gone").key == "stub"


def test_recorded_pattern_without_scheme():
    pattern = lambda p: [dict(RECORDED[0], pattern=p)]  # noqa: E731
    assert pick_recipe("https://www.acme.com/careers/42?src=x", pattern("www.acme.com/careers/*")).key == "recorded:acme"
    assert pick_recipe("http://www.acme.com/careers/42", pattern("www.acme.com/careers/*")).key == "recorded:acme"
    assert pick_recipe("https://WWW.Acme.com/careers/42", pattern("https://www.acme.com/careers/*")).key == \
        "recorded:acme"
    assert pick_recipe("https://acme.com/careers/42", pattern("www.acme.com/careers/*")) is GENERIC


def test_trust(db):
    assert not is_trusted("greenhouse", sites.load())
    trust("greenhouse")
    trust("generic")
    doc = store.get_doc("recipes")
    assert is_trusted("greenhouse", doc) and not is_trusted("lever", doc) and not is_trusted("generic", doc)
    assert doc["recorded"] == [] and doc["trusted"]["greenhouse"] == 1


def test_confirmation_must_be_new_after_submit():
    from backend.apply.sites.generic import confirmed
    form = "Apply below. Thank you for your interest in Acme!"
    assert not confirmed(form, before=form)
    assert confirmed(form + "\nThank you for applying!", before=form)
    assert confirmed("Your application has been submitted.") and confirmed("תודה על הגשת המועמדות")
    assert not confirmed("Submit application")


# ---------------------------------------------------------------- Greenhouse
GREENHOUSE_API = json.loads((Path(__file__).parent / "fixtures/apply/greenhouse_questions.json").read_text())


def test_greenhouse_matches_and_parses():
    from backend.apply.sites import greenhouse
    recipe = greenhouse.Greenhouse()
    assert recipe.matches("https://job-boards.greenhouse.io/via/jobs/8962791002")
    assert recipe.matches("https://job-boards.eu.greenhouse.io/aidoc/jobs/4876551101?gh_src=x")
    assert recipe.matches("https://boards.greenhouse.io/via/jobs/1") and not recipe.matches("https://jobs.lever.co/a/1")
    assert greenhouse.parse("https://job-boards.greenhouse.io/via/jobs/8962791002?gh_src=a") == ("via", "8962791002")
    assert greenhouse.parse("https://job-boards.greenhouse.io/via") is None
    assert pick_recipe("https://job-boards.greenhouse.io/via/jobs/1", []).key == "greenhouse"


def test_greenhouse_api_fields():
    from backend.apply.sites import greenhouse
    fields = greenhouse.api_fields(GREENHOUSE_API)
    assert fields["first_name"] == {"label": "First Name", "kind": "text", "required": True, "options": []}
    assert (fields["resume"]["label"], fields["resume"]["kind"]) == ("Resume/CV", "file") and "resume_text" not in fields
    assert fields["question_39374265002"]["kind"] == "long_text"
    assert (fields["question_39374266002"]["kind"], fields["question_39374266002"]["options"]) == ("yes_no", ["Yes", "No"])
    assert fields["location"]["label"] == "Location" and "latitude" not in fields and "longitude" not in fields
    assert fields["gender"] == {"label": "Gender", "kind": "choice", "required": False,
                                "options": ["Decline To Self Identify", "Female", "Male"]}
    assert fields["cover_letter"]["kind"] == "file" and "cover_letter_text" not in fields
    required_letter = json.loads(json.dumps(GREENHOUSE_API))
    required_letter["questions"][5]["required"] = True
    fields = greenhouse.api_fields(required_letter)
    assert fields["cover_letter_text"]["kind"] == "long_text" and "cover_letter" not in fields


def test_comeet_matches_hosted_job_pages():
    from backend.apply.sites import comeet
    recipe = comeet.Comeet()
    assert recipe.matches("https://www.comeet.com/jobs/silverfort/54.007/regional-sales-manager---nynj/9E.279")
    assert recipe.matches("https://comeet.com/jobs/port/59.004/program-manager-marketing/FF.476?ref=x")
    assert not recipe.matches("https://www.comeet.com/pricing") and not recipe.matches("https://pentera.io/careers/")
    assert pick_recipe("https://www.comeet.com/jobs/port/59.004/x/FF.476", []).key == "comeet"


def test_ashby_matches_and_goes_to_the_application_tab():
    from backend.apply.sites import ashby
    recipe = ashby.Ashby()
    posting = "https://jobs.ashbyhq.com/semperis/5ca21118-e0df-46cc-85a7-d2296e0f9559"
    assert recipe.matches(posting) and not recipe.matches("https://www.ashbyhq.com/careers")
    assert recipe.form_url(posting) == posting + "/application"
    assert recipe.form_url(posting + "/application") == posting + "/application"
    assert recipe.form_url(posting + "/?utm_source=x") == posting + "/application?utm_source=x"
    assert pick_recipe(posting + "/application", []).key == "ashby"


def test_ashby_confirmation_text():
    from backend.apply.sites.generic import confirmed
    assert confirmed("Your application was successfully submitted. We'll contact you if there are next steps.")


def test_lever_matches_and_goes_to_the_apply_form():
    from backend.apply.sites import lever
    recipe = lever.Lever()
    posting = "https://jobs.lever.co/cloudinary/0d67911a-0182-4806-808f-6e4444cfee7f"
    assert recipe.matches(posting) and recipe.matches("https://jobs.eu.lever.co/acme/1a2b")
    assert not recipe.matches("https://www.lever.co/careers")
    assert recipe.form_url(posting) == posting + "/apply"
    assert recipe.form_url(posting + "/apply") == posting + "/apply"
    assert recipe.form_url(posting + "?lever-source=x") == posting + "/apply?lever-source=x"
    assert pick_recipe(posting + "/apply", []).key == "lever"


def test_a_resaved_or_deleted_macro_loses_its_trust(db):
    """Trust was earned by the steps that were approved; new steps under the same name start untrusted."""
    entry = dict(RECORDED[0])
    sites.save_recorded(entry)
    trust(entry["key"])
    sites.save_recorded(dict(entry, steps=[]))
    assert not is_trusted(entry["key"], sites.load())
    trust(entry["key"])
    assert sites.delete_recorded(entry["key"]) and not is_trusted(entry["key"], sites.load())
