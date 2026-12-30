"""Which recipe runs a form page, and when a site is trusted to submit on its own (no browser)."""
import json
from pathlib import Path

from backend import store
from backend.apply import sites
from backend.apply.sites import GENERIC, Recipe, is_careful, is_trusted, pick_recipe, trust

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


def test_a_careful_site_is_never_trusted(monkeypatch):
    class Careful(Stub):
        careful = True
    monkeypatch.setattr(sites, "BUILTIN", [Careful()])
    assert not is_trusted("stub", {"trusted": {"stub": 5}})


def test_only_a_careful_recipe_is_careful():
    assert is_careful("linkedin")
    assert not any(is_careful(key) for key in ("comeet", "generic", "recorded:gone"))


def test_confirmation_must_be_new_after_submit():
    from backend.apply.sites.generic import confirmed
    form = "Apply below. Thank you for your interest in Acme!"
    assert not confirmed(form, before=form)
    assert confirmed(form + "\nThank you for applying!", before=form)
    assert confirmed("Your application has been submitted.") and confirmed("תודה על הגשת המועמדות")
    assert not confirmed("Submit application")


def test_linkedin_job_links_of_any_shape_get_the_careful_recipe():
    for url in ("https://www.linkedin.com/jobs/view/4503127074/?trk=x", "https://il.linkedin.com/jobs/view/dev-at-yael-4503127074",
                "https://www.linkedin.com/jobs/collections/recommended/?currentJobId=4503127074"):
        recipe = pick_recipe(url, [])
        assert (recipe.key, recipe.careful) == ("linkedin", True)
        assert recipe.form_url(url) == "https://www.linkedin.com/jobs/view/4503127074/"
        # an application from before this recipe was tried with the generic one, and Retry asks for the same again
        assert pick_recipe(url, [], forced="generic").key == "linkedin"
    assert pick_recipe("https://www.linkedin.com/in/dana", []) is GENERIC
    assert not is_trusted("linkedin", {"trusted": {"linkedin": 3}})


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
    embed = "https://job-boards.greenhouse.io/embed/job_app?for=sentinellabs&token=8221900003"
    assert recipe.matches(embed) and greenhouse.parse(embed) == ("sentinellabs", "8221900003")
    eu = "https://boards.eu.greenhouse.io/nice/jobs/5056911101?gh_jid=5056911101"
    assert recipe.matches(eu) and greenhouse.parse(eu) == ("nice", "5056911101")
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


EDUCATION_LISTS = {"degrees": ["Bachelor's Degree", "Master's Degree", "Other"],
                   "disciplines": ["Computer Science", "Engineering"]}


def education_api(url: str) -> dict:
    """Greenhouse's degree and discipline lists, by URL."""
    kind = url.rsplit("/", 1)[1]
    return {"items": [{"id": i, "text": t} for i, t in enumerate(EDUCATION_LISTS[kind])]}


def test_greenhouse_education_fields(monkeypatch):
    from backend.apply.sites import greenhouse
    asked = []
    monkeypatch.setattr(greenhouse, "http_get", lambda url: asked.append(url) or education_api(url))
    assert greenhouse.education_fields({}, "acme") == {}
    assert greenhouse.education_fields({"education": "education_hidden"}, "acme") == {} and asked == []
    fields = greenhouse.education_fields({"education": "education_required"}, "acme")
    assert fields == {
        "degree": {"label": "Degree", "kind": "choice", "required": True, "options": EDUCATION_LISTS["degrees"]},
        "discipline": {"label": "Discipline", "kind": "choice", "required": True,
                       "options": EDUCATION_LISTS["disciplines"]},
    }
    assert asked == ["https://boards-api.greenhouse.io/v1/boards/acme/education/degrees",
                     "https://boards-api.greenhouse.io/v1/boards/acme/education/disciplines"]
    optional = greenhouse.education_fields({"education": "education_optional"}, "acme")
    assert not optional["degree"]["required"] and not optional["discipline"]["required"]


def test_comeet_matches_hosted_job_pages():
    from backend.apply.sites import comeet
    recipe = comeet.Comeet()
    assert recipe.matches("https://www.comeet.com/jobs/silverfort/54.007/regional-sales-manager---nynj/9E.279")
    assert recipe.matches("https://comeet.com/jobs/port/59.004/program-manager-marketing/FF.476?ref=x")
    assert not recipe.matches("https://www.comeet.com/pricing") and not recipe.matches("https://pentera.io/careers/")
    assert pick_recipe("https://www.comeet.com/jobs/port/59.004/x/FF.476", []).key == "comeet"


def test_gotfriends_matches_job_pages():
    from backend.apply.sites import gotfriends
    recipe = gotfriends.GotFriends()
    assert recipe.matches("https://www.gotfriends.co.il/jobslobby/software/graduate-with-high-honors/141513/")
    assert recipe.matches("https://gotfriends.co.il/jobslobby/software/web/143750/?ref=x")
    assert not recipe.matches("https://www.gotfriends.co.il/about/")
    assert not recipe.matches("https://www.example.com/jobslobby/software/web/143750/")
    assert pick_recipe("https://www.gotfriends.co.il/jobslobby/software/web/143750/", []).key == "gotfriends"


def test_smartrecruiters_matches_job_pages_and_its_form():
    from backend.apply.sites import smartrecruiters
    recipe = smartrecruiters.SmartRecruiters()
    assert recipe.matches("https://jobs.smartrecruiters.com/CheckPointSoftwareTechnologies2/744000165016440")
    assert recipe.matches("https://jobs.smartrecruiters.com/oneclick-ui/company/CheckPointSoftwareTechnologies2/"
                          "publication/d1043f9e-3b2c-4ceb-8ce7-c95c5f5b2bd2?dcr_ci=CheckPointSoftwareTechnologies2")
    assert not recipe.matches("https://jobs.smartrecruiters.com/CheckPointSoftwareTechnologies2")
    assert not recipe.matches("https://www.smartrecruiters.com/CheckPointSoftwareTechnologies2/744000165016440")
    assert pick_recipe("https://jobs.smartrecruiters.com/Acme/744000165016440", []).key == "smartrecruiters"


def test_jobvite_matches_job_pages():
    from backend.apply.sites import jobvite
    recipe = jobvite.Jobvite()
    assert recipe.matches("https://jobs.jobvite.com/varonis/job/oT09Bfwn")
    assert recipe.matches("https://jobs.jobvite.com/varonis/job/oT09Bfwn/apply?nl=1")
    assert not recipe.matches("https://jobs.jobvite.com/varonis/jobs")
    assert not recipe.matches("https://www.example.com/varonis/job/oT09Bfwn")
    assert pick_recipe("https://jobs.jobvite.com/varonis/job/oT09Bfwn", []).key == "jobvite"


def test_workday_matches_job_pages_and_applies_manually():
    from backend.apply.sites import workday
    recipe = workday.Workday()
    job = ("https://paloaltonetworks.wd5.myworkdayjobs.com/panwexternalcareers/job/Office---Israel---Tel-Aviv/"
           "AI-Transformation-Enablement-Lead_JR-024866-1")
    assert recipe.matches(job) and recipe.matches(job + "/apply")
    assert recipe.matches("https://wd3.myworkdaysite.com/recruiting/acme/External/job/Tel-Aviv/Dev_R1")
    assert not recipe.matches("https://paloaltonetworks.wd5.myworkdayjobs.com/panwexternalcareers")
    assert not recipe.matches("https://www.example.com/job/Tel-Aviv/Dev_R1")
    assert recipe.form_url(job) == recipe.form_url(job + "/apply?source=x") == job + "/apply/applyManually"
    assert pick_recipe(job + "/apply", []).key == "workday"


def test_successfactors_matches_its_job_pages_and_its_own_site():
    from backend.apply.sites import successfactors
    recipe = successfactors.SuccessFactors()
    assert recipe.matches("https://careers.quality-ai.com/job/Petach-_-Tikva-24477-Manual-QA-Tester/62327144/")
    assert recipe.matches("https://career44.sapsf.com/careers?company=qualitesti")
    assert not recipe.matches("https://jobs.paloaltonetworks.com/en/job/tel-aviv/ai-lead/47263/104689132704")
    assert not recipe.matches("https://elbitsystemscareer.com/job/?jid=21306")
    assert pick_recipe("https://careers.quality-ai.com/job/QA-Tester/62327144/", []).key == "successfactors"


def test_alljobs_matches_a_jobs_own_page():
    recipe = pick_recipe("https://www.alljobs.co.il/Search/UploadSingle.aspx?JobID=8961586", [])
    assert recipe.key == "alljobs" and recipe.matches("https://alljobs.co.il/search/uploadsingle.aspx?jobid=8961586&x=1")
    assert not recipe.matches("https://www.alljobs.co.il/SearchResultsGuest.aspx?position=235")
    assert not recipe.matches("https://www.alljobs.co.il/Search/UploadSingle.aspx")
    assert not recipe.matches("https://www.example.com/Search/UploadSingle.aspx?JobID=8961586")


def test_gotfriends_asks_only_for_the_resume():
    from backend.apply import bank
    from backend.apply.answers import resolve
    from backend.apply.sites import gotfriends
    questions = gotfriends.GotFriends().questions(None, "https://www.gotfriends.co.il/jobslobby/software/web/143750/")
    assert [(q["id"], q["kind"], q["required"]) for q in questions] == [("resume", "file", True)]
    fields = [{**f, "confirmed": True} for f in bank.seed()]
    assert [(a["value"], a["known"]) for a in resolve(questions, fields, {})] == [("{{resume}}", True)]


def test_matrix_matches_job_pages():
    from backend.apply.sites import matrix
    recipe = matrix.Matrix()
    job = "https://www.matrix.co.il/jobs/%D7%9E%D7%A9%D7%A8%D7%94/%d7%93%d7%a8%d7%95%d7%a9%d7%94-sap/"
    assert recipe.matches(job) and recipe.matches("https://matrix.co.il/jobs/משרה/devops/")
    assert not recipe.matches("https://www.matrix.co.il/about/") and not recipe.matches("https://example.com/jobs/x/")
    assert pick_recipe(job, []).key == "matrix"


def test_entrypoint_matches_its_careers_page_with_a_job_number():
    from backend.apply.sites import entrypoint
    recipe = entrypoint.Entrypoint()
    assert recipe.matches("https://www.entrypoint.co.il/en/careers#5712")
    assert recipe.matches("https://www.entrypoint.co.il/careers#5270")
    assert not recipe.matches("https://www.entrypoint.co.il/en/careers")
    assert not recipe.matches("https://x.io/careers#1")
    assert pick_recipe("https://www.entrypoint.co.il/en/careers#5712", []).key == "entrypoint"


def test_ness_matches_job_pages():
    from backend.apply.sites import ness
    recipe = ness.Ness()
    job = "https://www.ness-tech.co.il/careers/job/43925"
    assert recipe.matches(job) and recipe.matches("https://ness-tech.co.il/careers/job/43925/?utm_source=x")
    assert not recipe.matches("https://www.ness-tech.co.il/careers/") and not recipe.matches("https://x.io/careers/job/1")
    assert pick_recipe(job, []).key == "ness"


def test_sites_with_the_form_on_the_job_page_match_their_jobs():
    for key, jobs, others in (
            ("elbit", ["https://elbitsystemscareer.com/job/?jid=20414", "https://elbitsystemscareer.com/job?src=x&jid=20414"],
             ["https://elbitsystemscareer.com/jobs", "https://elbitsystemscareer.com/job/?src=x"]),
            ("ibi", ["https://www.ibi.co.il/career/accountant-nextage/", "https://ibi.co.il/career/qa?utm_source=x"],
             ["https://www.ibi.co.il/career/", "https://www.ibi.co.il/thankyou/"]),
            ("sela", ["https://selacloud.com/careers/5839/"], ["https://selacloud.com/careers/", "https://x.io/careers/dev/"]),
            ("bylith", ["https://www.bylith.com/careers/position/14"], ["https://www.bylith.com/careers"])):
        assert [pick_recipe(url, []).key for url in jobs] == [key] * len(jobs)
        assert [pick_recipe(url, []).key for url in others] == ["generic"] * len(others)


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
