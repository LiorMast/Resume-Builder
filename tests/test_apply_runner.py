"""One application through its states, with a scripted browser (needs Postgres)."""
import datetime as dt

import pytest

from backend import store
from backend.apply import bank, browser, files, runner, sites, timing
from backend.apply.ai import NOT_SET_UP
from backend.apply.evidence import Evidence, OpenFailed
from backend.apply.model import AGAIN, BY_HAND, IN_BATCH, LAST
from backend.apply.sites import Recipe
from tests.fake_browser import FakeDriver, FakeSession
from humanbrowser import StartFailed
from tests.test_profile_edit import full_profile

pytestmark = pytest.mark.usefixtures("db")
URL = "https://job-boards.greenhouse.io/acme/jobs/1"


def q(qid, label, kind="text", required=True, options=None, accept=""):
    return {"id": qid, "label": label, "kind": kind, "required": required, "options": options or [], "name": qid,
            "accept": accept, "locator": f"#{qid}"}


KNOWN = [q("first_name", "First Name"), q("email", "Email"), q("resume", "Resume/CV", "file", accept=".pdf,.docx")]


class Greenhouse(Recipe):
    """Stands in for the built-in Greenhouse recipe: only its key and URL matching matter here."""
    key = "greenhouse"

    def matches(self, url):
        return "greenhouse.io" in url


@pytest.fixture(autouse=True)
def seeded(db, monkeypatch):
    monkeypatch.setattr(files, "to_pdf", lambda resume: b"%PDF")
    monkeypatch.setattr(sites, "BUILTIN", [Greenhouse()])
    monkeypatch.setattr(browser, "has_display", lambda: False)
    profile = full_profile()
    profile["basics"] = {"name": "Dana Levi", "email": "dana@example.com", "phone": "050-1234567"}
    store.save_profile(profile, None)
    store.put_doc("field_bank", [dict(f, confirmed=True) for f in bank.load()])
    sites.trust("greenhouse")


def new_app(mode="auto", dry_run=False, attended=False, approved=None, asked=None):
    job_id = store.create_job(title="Backend Dev", company="Acme", apply_url=URL, posting="We build APIs.")
    version = store.save_version(job_id, {"id": "c1", "title": "Backend Dev", "posting": "", "posting_keywords": [],
                                          "resume": {"name": "Dana Levi"}})
    app = store.create_application(job_id, version["id"], mode=mode, dry_run=dry_run)
    if attended:
        store.update_application(app["id"], attended=True)
    if asked is not None:
        store.update_application(app["id"], questions=asked)
    if approved is not None:
        store.update_application(app["id"], status="approved", answers=approved)
    return store.claim_application()


def ctx(tmp_path, *sessions, replies=(), client=None):
    waits = list(replies)
    context = runner.Context(driver=FakeDriver(sessions), client=lambda: client,
                             wait=lambda app_id, what, seconds: waits.pop(0) if waits else None, folder=tmp_path)
    return context


def events(app_id):
    return [(e["kind"], e["has_shot"]) for e in store.list_events(app_id)]


def test_auto_known_answers_submit_and_mark_job_sent(tmp_path):
    app = new_app()
    session = FakeSession(KNOWN)
    context = ctx(tmp_path, session)
    runner.run(app, context)
    got = store.get_application(app["id"])
    assert got["status"] == "submitted" and got["submitted_at"] and got["recipe"] == "greenhouse"
    assert store.get_job(app["job_id"])["sent_version_id"] == app["version_id"]
    assert ("submitted", True) in events(app["id"]) and session.submitted and session.closed
    assert [a["value"] for a in session.filled_with] == ["Dana", "dana@example.com", "{{resume}}"]
    assert session.files["{{resume}}"].name == "Dana_Levi_CV_Backend_Dev_Acme.pdf"
    assert context.driver.opened == [("greenhouse", URL, False)]
    assert sites.load()["trusted"]["greenhouse"] == 2


def test_auto_new_answer_stops_for_review(tmp_path):
    store.put_doc("field_bank", [dict(f, confirmed=f["key"] != "work_authorization") for f in bank.load()])
    app = new_app()
    session = FakeSession(KNOWN + [q("authorized", "Are you legally authorized to work in Israel?", "choice",
                                     options=["Yes", "No"])])
    runner.run(app, ctx(tmp_path, session))
    got = store.get_application(app["id"])
    assert got["status"] == "review" and "1 new answer to check" in got["needs"]
    assert session.filled_with and not session.submitted and session.closed
    assert ("filled", True) in events(app["id"])
    assert [a["qid"] for a in got["answers"]] == ["first_name", "email", "resume", "authorized"]
    assert got["questions"][3]["label"] == "Are you legally authorized to work in Israel?"


def test_review_mode_always_stops(tmp_path):
    app = new_app(mode="review")
    session = FakeSession(KNOWN)
    runner.run(app, ctx(tmp_path, session))
    assert store.get_application(app["id"])["status"] == "review" and session.filled_with and not session.submitted


def test_untrusted_site_stops_in_auto(tmp_path):
    store.put_doc("recipes", {"recorded": [], "trusted": {}})
    app = new_app()
    session = FakeSession(KNOWN)
    runner.run(app, ctx(tmp_path, session))
    got = store.get_application(app["id"])
    assert got["status"] == "review" and "This site has no approved submission yet" in got["needs"]
    assert not session.submitted


def test_dry_run_ends_filled_never_submits(tmp_path):
    app = new_app(dry_run=True)
    session = FakeSession(KNOWN)
    runner.run(app, ctx(tmp_path, session))
    assert store.get_application(app["id"])["status"] == "filled" and not session.submitted
    assert ("filled", True) in events(app["id"]) and store.get_job(app["job_id"])["sent_version_id"] is None


class NearMatch(FakeSession):
    """A form that has no such option, and takes the nearest one."""
    def fill(self, questions, answers, files):
        answers[0].update(value="Daniela", source="guessed", known=False)
        super().fill(questions, answers, files)


def test_a_near_match_picked_while_filling_stops_for_review_even_on_a_trusted_site(tmp_path):
    app = new_app()
    session = NearMatch(KNOWN)
    runner.run(app, ctx(tmp_path, session))
    got = store.get_application(app["id"])
    assert got["status"] == "review" and not session.submitted and "1 new answer to check" in got["needs"]
    assert (got["answers"][0]["value"], got["answers"][0]["known"]) == ("Daniela", False)


PHONE = [q("phone", "Phone")]


def approve_all(got):
    """What approving a stopped application in the app gives the runner: its answers, all checked."""
    return new_app(approved=[dict(a, known=True) for a in got["answers"]], asked=got["questions"])


def test_a_form_over_pages_is_filled_page_by_page_and_sent_at_the_end(tmp_path):
    app = new_app()
    session = FakeSession(KNOWN[:2], pages=[KNOWN[2:], PHONE])
    runner.run(app, ctx(tmp_path, session))
    got = store.get_application(app["id"])
    assert got["status"] == "submitted" and session.submitted and session.page == 2
    assert [[a["qid"] for a in fill] for fill in session.fills] == [["first_name", "email"], ["p2:resume"],
                                                                      ["p3:phone"]]
    assert [x["id"] for x in got["questions"]] == ["first_name", "email", "p2:resume", "p3:phone"]


def test_a_new_answer_on_a_later_page_stops_there_and_approval_goes_on_from_it(tmp_path):
    store.put_doc("field_bank", [dict(f, confirmed=f["key"] != "work_authorization") for f in bank.load()])
    authorized = [q("authorized", "Are you legally authorized to work in Israel?", "choice", options=["Yes", "No"])]
    app = new_app()
    session = FakeSession(KNOWN, pages=[authorized, PHONE])
    runner.run(app, ctx(tmp_path, session))
    got = store.get_application(app["id"])
    assert got["status"] == "review" and "1 new answer to check" in got["needs"]
    assert session.page == 1 and len(session.fills) == 2 and not session.submitted
    assert [a["qid"] for a in got["answers"]] == ["first_name", "email", "resume", "p2:authorized"]

    again = approve_all(got)
    session = FakeSession(KNOWN, pages=[authorized, PHONE])
    runner.run(again, ctx(tmp_path, session))
    assert store.get_application(again["id"])["status"] == "submitted" and session.page == 2
    assert [a["value"] for a in session.fills[1]] == [got["answers"][3]["value"]]
    assert [a["value"] for a in session.fills[2]] == ["050-1234567"]


def test_a_dry_run_walks_every_page_and_never_submits(tmp_path):
    app = new_app(dry_run=True)
    session = FakeSession(KNOWN, pages=[PHONE, []])
    runner.run(app, ctx(tmp_path, session))
    assert store.get_application(app["id"])["status"] == "filled" and session.page == 2 and not session.submitted


def test_review_stops_at_the_end_and_approval_sends_even_past_a_page_without_questions(tmp_path):
    """A last page with nothing to answer (a summary to check before Submit) is not a page you haven't seen."""
    app = new_app(mode="review")
    session = FakeSession(KNOWN, pages=[PHONE, []])
    runner.run(app, ctx(tmp_path, session))
    got = store.get_application(app["id"])
    assert got["status"] == "review" and session.page == 2 and not session.submitted

    again = approve_all(got)
    store.update_application(again["id"], mode="review")
    again = store.get_application(again["id"])
    session = FakeSession(KNOWN, pages=[PHONE, []])
    runner.run(again, ctx(tmp_path, session))
    assert store.get_application(again["id"])["status"] == "submitted" and session.submitted


def test_approval_on_an_untrusted_site_stops_again_for_pages_you_have_not_seen(tmp_path):
    store.put_doc("recipes", {"recorded": [], "trusted": {}})
    store.put_doc("field_bank", [dict(f, confirmed=f["key"] != "work_authorization") for f in bank.load()])
    authorized = [q("authorized", "Are you legally authorized to work in Israel?", "choice", options=["Yes", "No"])]
    app = new_app()
    runner.run(app, ctx(tmp_path, FakeSession(KNOWN, pages=[authorized, PHONE])))
    again = approve_all(store.get_application(app["id"]))
    session = FakeSession(KNOWN, pages=[authorized, PHONE])
    runner.run(again, ctx(tmp_path, session))
    got = store.get_application(again["id"])
    assert got["status"] == "review" and session.page == 2 and not session.submitted
    assert runner.UNTRUSTED in got["needs"] and got["questions"][-1]["id"] == "p3:phone"

    last = approve_all(got)
    session = FakeSession(KNOWN, pages=[authorized, PHONE])
    runner.run(last, ctx(tmp_path, session))
    assert store.get_application(last["id"])["status"] == "submitted" and session.submitted


def test_approved_answers_are_used_when_submitting(tmp_path):
    approved = [{"qid": "first_name", "value": "Danielle", "field": "first_name", "source": "bank", "known": True,
                 "save": "job"},
                {"qid": "email", "value": "dana@example.com", "field": "email", "source": "profile", "known": True,
                 "save": ""},
                {"qid": "resume", "value": "{{resume}}", "field": "resume", "source": "file", "known": True,
                 "save": ""}]
    app = new_app(approved=approved)
    assert app["status"] == "submitting"
    session = FakeSession(KNOWN)
    runner.run(app, ctx(tmp_path, session))
    assert store.get_application(app["id"])["status"] == "submitted"
    assert [a["value"] for a in session.filled_with] == ["Danielle", "dana@example.com", "{{resume}}"]


def test_form_changed_after_approval_goes_back_to_review(tmp_path):
    approved = [{"qid": x["id"], "value": v, "field": x["id"], "source": "bank", "known": True, "save": ""}
                for x, v in zip(KNOWN, ["Dana", "dana@example.com", "{{resume}}"])]
    app = new_app(approved=approved)
    session = FakeSession(KNOWN + [q("why_acme", "Why do you want to join Acme?", "long_text")])
    runner.run(app, ctx(tmp_path, session))
    got = store.get_application(app["id"])
    assert got["status"] == "review" and not session.submitted and session.filled_with
    assert "The form changed since you approved it: 1 new question." in got["needs"]
    assert [a["value"] for a in got["answers"][:3]] == ["Dana", "dana@example.com", "{{resume}}"]


AUTHORIZED = "Are you authorized to work in the UK?"  # no bank field has this wording


def test_option_renamed_after_approval_goes_back_to_review(tmp_path):
    """An approved option the form no longer offers is a changed question: back to you, never a failed run."""
    before = KNOWN + [q("auth", AUTHORIZED, "choice", options=["Yes", "No"])]
    approved = [{"qid": x["id"], "value": v, "field": "", "source": "bank", "known": True, "save": "job"}
                for x, v in zip(before, ["Dana", "dana@example.com", "{{resume}}", "Yes"])]
    app = new_app(approved=approved, asked=before)
    session = FakeSession(KNOWN + [q("auth", AUTHORIZED, "choice", options=["Yes, I am", "No"])])
    runner.run(app, ctx(tmp_path, session))
    got = store.get_application(app["id"])
    assert got["status"] == "review" and not session.submitted
    assert "The form changed since you approved it: 1 changed question." in got["needs"]
    assert got["answers"][3]["value"] != "Yes"


@pytest.mark.parametrize("kind, options", [("choice", ["Yes", "No"]), ("text", [])])
@pytest.mark.parametrize("required, status", [(False, "submitted"), (True, "review")])
def test_an_answer_approved_as_blank_fits_while_the_question_is_optional(tmp_path, kind, options, required, status):
    """Leaving an optional question blank is an answer too: the form didn't change, so you aren't asked again."""
    before = KNOWN + [q("extra", "Anything you'd like to add", kind, False, options)]
    approved = [{"qid": x["id"], "value": v, "field": "", "source": "bank", "known": True, "save": ""}
                for x, v in zip(before, ["Dana", "dana@example.com", "{{resume}}", ""])]
    app = new_app(approved=approved, asked=before)
    asked_ai = []
    session = FakeSession(KNOWN + [q("extra", "Anything you'd like to add", kind, required, options)])
    context = ctx(tmp_path, session)
    context.client = lambda: asked_ai.append(1)
    runner.run(app, context)
    assert store.get_application(app["id"])["status"] == status and session.submitted is (not required)
    assert bool(asked_ai) is required


def test_retry_does_not_reuse_an_answer_whose_option_is_gone(tmp_path):
    before = [q("auth", AUTHORIZED, "choice", options=["Yes", "No"])]
    app = new_app(asked=before)
    store.update_application(app["id"], answers=[{"qid": "auth", "value": "Yes", "field": "", "source": "bank",
                                                  "known": True, "save": "job"}])
    app = store.get_application(app["id"])
    session = FakeSession(KNOWN + [q("auth", AUTHORIZED, "choice", options=["Yes, I am", "No"])])
    runner.run(app, ctx(tmp_path, session))
    got = store.get_application(app["id"])
    assert got["status"] == "review" and not session.submitted and got["answers"][3]["value"] != "Yes"


def test_password_box_after_submit_is_unsure_never_run_again(tmp_path):
    """A password box after Submit is often an offer to make an account: it may have been sent already."""
    app = new_app()
    session = FakeSession(KNOWN, submit_result="", challenges=["", "login"], signs_in="signed in")
    runner.run(app, ctx(tmp_path, session))
    got = store.get_application(app["id"])
    assert got["status"] == "unsure" and session.submitted
    assert store.get_job(app["job_id"])["sent_version_id"] is None


def test_no_confirmation_is_unsure_and_job_not_marked(tmp_path):
    app = new_app()
    session = FakeSession(KNOWN, submit_result="")
    runner.run(app, ctx(tmp_path, session))
    got = store.get_application(app["id"])
    assert got["status"] == "unsure" and got["needs"] == "No confirmation came after Submit. Check whether it was sent."
    assert store.get_job(app["job_id"])["sent_version_id"] is None and ("unsure", True) in events(app["id"])


def test_form_error_goes_back_to_review(tmp_path):
    app = new_app()
    session = FakeSession(KNOWN, submit_result="error", errors=["Email is not valid", "Phone"])
    runner.run(app, ctx(tmp_path, session))
    got = store.get_application(app["id"])
    assert got["status"] == "review" and "The form shows an error after Submit" in got["needs"]
    assert store.list_events(app["id"])[-1]["message"].endswith("The form says: Email is not valid; Phone")
    assert store.get_job(app["job_id"])["sent_version_id"] is None


def test_unattended_challenge_needs_you_and_closes(tmp_path):
    app = new_app()
    session = FakeSession(KNOWN, challenges=["captcha"])
    runner.run(app, ctx(tmp_path, session))
    got = store.get_application(app["id"])
    assert (got["status"], got["waiting_for"]) == ("needs_you", "captcha")
    assert got["needs"].startswith("A captcha appeared") and session.closed and session.filled_with is None


def test_a_captcha_the_app_clears_lets_the_run_go_on(tmp_path):
    app = new_app()
    session = FakeSession(KNOWN, challenges=["captcha", ""], solves="Solved the picture puzzle with Nemotron.")
    runner.run(app, ctx(tmp_path, session))
    got = store.get_application(app["id"])
    assert got["status"] == "submitted" and session.captcha_tries == 1 and session.challenges == []
    assert "Solved the picture puzzle with Nemotron." in [e["message"] for e in store.list_events(app["id"])]


def test_a_captcha_the_app_cannot_clear_still_needs_you(tmp_path):
    app = new_app()
    session = FakeSession(KNOWN, challenges=["captcha"])
    runner.run(app, ctx(tmp_path, session))
    got = store.get_application(app["id"])
    assert (got["status"], got["waiting_for"], session.captcha_tries) == ("needs_you", "captcha", 1)


@pytest.mark.parametrize("attended", [False, True])
def test_a_sign_in_with_the_saved_password_lets_the_run_go_on(tmp_path, attended):
    app = new_app(attended=attended)
    session = FakeSession(KNOWN, challenges=["login", ""], signs_in="signed in")
    runner.run(app, ctx(tmp_path, session))
    got = store.get_application(app["id"])
    assert (got["status"], got["waiting_for"], session.sign_ins) == ("submitted", "", 1)
    assert runner.SIGNED_IN in [e["message"] for e in store.list_events(app["id"])]


@pytest.mark.parametrize("result, says", [("", "no password saved"), ("refused", "didn't work")])
def test_a_sign_in_that_cannot_be_done_needs_you_and_says_why(tmp_path, result, says):
    app = new_app()
    session = FakeSession(KNOWN, challenges=["login"] * 5, signs_in=result)
    runner.run(app, ctx(tmp_path, session))
    got = store.get_application(app["id"])
    assert (got["status"], got["waiting_for"], session.sign_ins) == ("needs_you", "login", 1) and says in got["needs"]


def test_a_captcha_after_signing_in_is_cleared_and_the_password_never_tried_twice(tmp_path):
    session = FakeSession(KNOWN, challenges=["login", "captcha", ""], signs_in="signed in", solves="Clicked the box.")
    app = new_app()
    runner.run(app, ctx(tmp_path, session))
    assert store.get_application(app["id"])["status"] == "submitted" and session.captcha_tries == 1
    app = new_app()
    session = FakeSession(KNOWN, challenges=["login", "captcha", "login"], signs_in="signed in", solves="Clicked the box.")
    runner.run(app, ctx(tmp_path, session))
    got = store.get_application(app["id"])
    assert (got["status"], got["waiting_for"], session.sign_ins) == ("needs_you", "login", 1)


def test_attended_code_is_entered_then_confirmed(tmp_path):
    app = new_app(attended=True)
    session = FakeSession(KNOWN, submit_result="", challenges=["", "code"], outcome="confirmed")
    runner.run(app, ctx(tmp_path, session, replies=["code:123456"]))
    got = store.get_application(app["id"])
    assert session.codes == ["123456"] and got["status"] == "submitted"
    assert (got["waiting_for"], got["attended"]) == ("", False)


def test_attended_captcha_waits_until_solved(tmp_path):
    app = new_app(attended=True)
    session = FakeSession(KNOWN, challenges=["captcha", "captcha", "captcha", ""])
    runner.run(app, ctx(tmp_path, session))
    assert store.get_application(app["id"])["status"] == "submitted" and session.challenges == []


def test_nobody_answers_in_ten_minutes(tmp_path):
    app = new_app(attended=True)
    session = FakeSession(KNOWN, challenges=["captcha"] * 400)
    runner.run(app, ctx(tmp_path, session))
    got = store.get_application(app["id"])
    assert (got["status"], got["error"]) == ("failed", "Nobody answered in 10 minutes.") and session.closed


def test_code_never_typed_after_submit_is_unsure(tmp_path):
    app = new_app(attended=True)
    session = FakeSession(KNOWN, submit_result="", challenges=["", "code"])
    runner.run(app, ctx(tmp_path, session))
    got = store.get_application(app["id"])
    assert (got["status"], got["error"]) == ("unsure", "Nobody answered in 10 minutes.") and session.closed


def test_cancel_while_waiting(tmp_path):
    app = new_app(attended=True)
    session = FakeSession(KNOWN, challenges=["captcha"] * 5)
    runner.run(app, ctx(tmp_path, session, replies=[None, "cancel"]))
    got = store.get_application(app["id"])
    assert (got["status"], got["waiting_for"]) == ("cancelled", "") and not session.submitted and session.closed


def test_deleted_version_fails_cleanly(tmp_path):
    job_id = store.create_job(title="Backend Dev", company="Acme", apply_url=URL)
    version = store.save_version(job_id, {"id": "c1", "title": "Dev", "posting": "", "posting_keywords": [],
                                          "resume": {}})
    store.create_application(job_id, version["id"], mode="auto", dry_run=False)
    store.delete_version(version["id"])
    app = store.claim_application()
    context = ctx(tmp_path, FakeSession(KNOWN))
    runner.run(app, context)
    got = store.get_application(app["id"])
    assert (got["status"], got["error"]) == ("failed", "The job or its saved resume was deleted.")
    assert context.driver.opened == []


def test_no_link_fails_with_a_hint(tmp_path):
    app = new_app()
    store.update_job(app["job_id"], apply_url="")
    store.update_application(app["id"], apply_url="")
    app = store.get_application(app["id"])
    runner.run(app, ctx(tmp_path, FakeSession(KNOWN)))
    assert store.get_application(app["id"])["error"] == "No link to apply at: add the application form link on the job."


def test_page_without_a_form_fails_and_is_never_submitted(tmp_path):
    app = new_app(dry_run=True)
    session = FakeSession([])
    runner.run(app, ctx(tmp_path, session))
    got = store.get_application(app["id"])
    assert (got["status"], got["error"]) == ("failed", runner.NO_FORM)
    assert runner.NO_FORM == "No application form was found on the page: check the form link, or record a macro for this site."
    assert not session.submitted and session.closed


def test_recorded_macro_with_no_values_to_fill_still_runs(tmp_path):
    """A macro that only clicks (the site keeps your CV) asks nothing: no questions is not "no form" for it."""
    key = "recorded:acme_careers"
    store.put_doc("recipes", {"recorded": [{"key": key, "name": "Acme careers", "pattern": "job-boards.greenhouse.io/acme/*",
                                            "steps": [{"action": "click", "page": "page", "frames": [],
                                                       "target": [{"by": "role", "value": "button", "name": "Send CV"}],
                                                       "value": ""}], "submit_step": 0, "created_at": ""}],
                              "trusted": {key: 1}})
    app = new_app()
    session = FakeSession([])
    runner.run(app, ctx(tmp_path, session))
    got = store.get_application(app["id"])
    assert (got["status"], got["recipe"]) == ("submitted", key) and session.submitted


def test_ai_not_set_up_stops_with_message(tmp_path):
    app = new_app()
    session = FakeSession(KNOWN + [q("color", "What is your favourite colour?")])
    runner.run(app, ctx(tmp_path, session, client=None))
    got = store.get_application(app["id"])
    assert got["status"] == "review" and "AI provider is not set up" in got["needs"]
    assert NOT_SET_UP.rstrip(".") in got["needs"] and "1 required question has no answer" in got["needs"]


NO_WINDOW = "Chrome did not open its DevTools port in 15 seconds."


def test_a_window_that_will_not_open_goes_on_hidden(tmp_path, monkeypatch):
    monkeypatch.setattr(browser, "has_display", lambda: True)  # Show browser is on by default
    app = new_app()
    context = ctx(tmp_path, StartFailed(NO_WINDOW), FakeSession(KNOWN))
    runner.run(app, context)
    assert [headed for _, _, headed in context.driver.opened] == [True, False]
    assert store.get_application(app["id"])["status"] == "submitted"
    assert any("hidden" in e["message"] for e in store.list_events(app["id"]))


@pytest.mark.parametrize("attended", [False, True])
def test_a_window_known_not_to_open_is_only_tried_again_when_you_are_watching(tmp_path, monkeypatch, attended):
    monkeypatch.setattr(browser, "has_display", lambda: True)
    app = new_app(attended=attended)
    context = ctx(tmp_path, FakeSession(KNOWN))
    context.driver.no_window = True
    runner.run(app, context)
    assert [headed for _, _, headed in context.driver.opened] == [attended]
    assert store.get_application(app["id"])["status"] == "submitted"


def test_a_window_that_will_not_open_fails_a_run_you_are_watching(tmp_path, monkeypatch):
    monkeypatch.setattr(browser, "has_display", lambda: True)
    app = new_app(attended=True)
    context = ctx(tmp_path, StartFailed(NO_WINDOW))
    runner.run(app, context)
    assert [headed for _, _, headed in context.driver.opened] == [True]
    got = store.get_application(app["id"])
    assert (got["status"], got["error"]) == ("failed", NO_WINDOW)


def test_crash_fails_with_a_screenshot_and_closes(tmp_path):
    app = new_app()
    session = FakeSession(KNOWN, fail_on="fill")
    runner.run(app, ctx(tmp_path, session))
    got = store.get_application(app["id"])
    assert (got["status"], got["error"]) == ("failed", "the page broke during fill") and session.closed
    assert ("failed", True) in events(app["id"])


def test_cancelled_from_the_app_while_preparing_is_not_sent(tmp_path):
    app = new_app()
    session = FakeSession(KNOWN, on_questions=lambda: store.update_application(app["id"], status="cancelled"))
    runner.run(app, ctx(tmp_path, session))
    assert store.get_application(app["id"])["status"] == "cancelled" and not session.submitted
    assert session.filled_with is None and session.closed


def test_put_back_in_the_queue_while_running_stops_this_run_and_leaves_it_queued(tmp_path):
    app = new_app()  # cancelled and tried again (or I'm here) while this run was still busy
    session = FakeSession(KNOWN, on_questions=lambda: store.update_application(app["id"], status="queued",
                                                                              attended=True))
    runner.run(app, ctx(tmp_path, session))
    got = store.get_application(app["id"])
    assert (got["status"], got["attended"]) == ("queued", True) and got["error"] == ""
    assert session.filled_with is None and not session.submitted and session.closed
    assert [kind for kind, _ in events(app["id"])] == ["opened"]


def test_a_submit_that_could_not_be_clicked_fails_and_was_never_sent(tmp_path):
    app = new_app()
    session = FakeSession(KNOWN, not_sent="Submit stays greyed out: the form still misses something.")
    runner.run(app, ctx(tmp_path, session))
    got = store.get_application(app["id"])
    assert (got["status"], got["error"]) == ("failed", "Submit stays greyed out: the form still misses something.")
    assert store.get_job(app["job_id"])["sent_version_id"] is None


def test_crash_after_the_submit_click_is_unsure_never_failed(tmp_path):
    app = new_app()
    session = FakeSession(KNOWN, fail_on="submit")
    runner.run(app, ctx(tmp_path, session))
    got = store.get_application(app["id"])
    assert got["status"] == "unsure" and got["needs"].startswith("No confirmation came after Submit")
    assert "the page broke during submit" in got["error"]


# ---------------------------------------------------------------- failures handed over, and runs with a fix
class Recover:
    """Stands in for the self-repair: keeps the failures it is handed and gives each back unrepaired (or `leaves`)."""

    def __init__(self, leaves="same"):
        self.failures, self.leaves = [], leaves

    def __call__(self, app, ctx, failure):
        self.failures.append(failure)
        return failure if self.leaves == "same" else self.leaves


def failing(tmp_path, session, **app_fields):
    app, recover = new_app(**app_fields), Recover()
    context = ctx(tmp_path, session)
    context.recover = recover
    runner.run(app, context)
    return store.get_application(app["id"]), recover.failures


def test_a_failure_is_handed_over_with_its_evidence_before_the_page_closes(tmp_path):
    got, failures = failing(tmp_path, FakeSession(KNOWN, fail_on="fill"))
    [failure] = failures
    assert (failure.status, failure.message, failure.repairable) == ("failed", "the page broke during fill", True)
    assert failure.evidence.title == "Apply" and failure.shot and "RuntimeError" in failure.trace
    assert [x["id"] for x in failure.questions] == ["first_name", "email", "resume"]
    assert failure.answers[0]["value"] == "Dana"
    assert got["status"] == "failed" and got["error"] == "the page broke during fill"  # nothing repaired it


@pytest.mark.parametrize("session, status, repairable", [
    (dict(not_sent="No submit button was found on the form."), "failed", True),
    (dict(submit_result="error", errors=["Phone"]), "review", True),
    (dict(submit_result=""), "unsure", False),
    (dict(fail_on="submit"), "unsure", False),   # a crash after the click: it may have been sent
])
def test_only_a_failure_that_sent_nothing_is_repairable(tmp_path, session, status, repairable):
    got, [failure] = failing(tmp_path, FakeSession(KNOWN, **session))
    assert (failure.status, failure.repairable, got["status"]) == (status, repairable, status)


def test_a_browser_that_will_not_start_is_handed_over_as_not_repairable(tmp_path):
    got, [failure] = failing(tmp_path, StartFailed(NO_WINDOW))
    assert (failure.repairable, failure.evidence, got["error"]) == (False, None, NO_WINDOW)


def test_a_page_that_did_not_open_is_handed_over_with_what_the_driver_saw(tmp_path):
    seen = Evidence(url=URL, title="Closed", form_shot=b"\x89PNG closed")
    got, [failure] = failing(tmp_path, OpenFailed("Workday's application did not open.", seen))
    assert failure.repairable and failure.evidence is seen and failure.shot == b"\x89PNG closed"
    assert got["error"] == "Workday's application did not open."


def test_what_needs_a_person_is_not_handed_over(tmp_path):
    assert failing(tmp_path, FakeSession(KNOWN, challenges=["captcha"]))[1] == []
    got, failures = failing(tmp_path, FakeSession(KNOWN, challenges=["captcha"] * 400), attended=True)
    assert (got["error"], failures) == (runner.TIMED_OUT, [])
    app, recover = new_app(), Recover()
    store.update_job(app["job_id"], apply_url="")
    store.update_application(app["id"], apply_url="")
    context = ctx(tmp_path, FakeSession(KNOWN))
    context.recover = recover
    runner.run(store.get_application(app["id"]), context)
    assert store.get_application(app["id"])["error"] == runner.NO_LINK and recover.failures == []


def test_a_page_where_nothing_can_work_fails_plainly_and_is_not_handed_over(tmp_path):
    got, failures = failing(tmp_path, browser.DeadEnd("This job is no longer posted."))
    assert (got["status"], got["error"], failures) == ("failed", "This job is no longer posted.", [])


def test_a_repaired_failure_leaves_what_the_repair_wrote(tmp_path):
    app = new_app()
    context = ctx(tmp_path, FakeSession(KNOWN, fail_on="fill"))
    context.recover = lambda app, ctx, failure: store.update_application(app["id"], status="submitted")
    runner.run(app, context)
    got = store.get_application(app["id"])
    assert (got["status"], got["error"]) == ("submitted", "")


STEPS = {"kind": "steps", "answers": []}


def fixed_run(tmp_path, session, fix, **app_fields):
    app = new_app(**app_fields)
    store.update_application(app["id"], fix=fix)
    context = ctx(tmp_path, session)
    runner.run(store.get_application(app["id"]), context)
    return store.get_application(app["id"]), context


def test_a_kept_fix_is_used_and_does_not_count_as_trust_in_the_recipe(tmp_path):
    got, context = fixed_run(tmp_path, FakeSession(KNOWN), STEPS)
    assert got["status"] == "submitted" and context.driver.fixes == [STEPS]
    assert sites.load()["trusted"]["greenhouse"] == 1


def test_a_fix_that_changes_an_answer_stops_for_review_once_then_is_sent(tmp_path):
    fix = {"kind": "steps", "answers": [{"qid": "first_name", "value": "Dana Rose"}]}
    session = FakeSession(KNOWN)
    got, _ = fixed_run(tmp_path, session, fix)
    assert got["status"] == "review" and not session.submitted
    changed = got["answers"][0]
    assert (changed["value"], changed["known"]) == ("Dana Rose", False)
    assert session.filled_with[0]["value"] == "Dana Rose" and "1 new answer to check" in got["needs"]
    assert got["fix"] == STEPS  # shown to you: from here on your own answer counts
    store.update_application(got["id"], status="submitting", answers=[dict(a, known=True) for a in got["answers"]])
    again = FakeSession(KNOWN)
    runner.run(store.get_application(got["id"]), ctx(tmp_path, again))
    assert store.get_application(got["id"])["status"] == "submitted"
    assert again.filled_with[0]["value"] == "Dana Rose"


def test_a_fix_can_change_an_answer_you_approved_but_you_see_it_first(tmp_path):
    approved = [{"qid": x["id"], "value": v, "field": x["id"], "source": "bank", "known": True, "save": ""}
                for x, v in zip(KNOWN, ["Dana", "dana@example.com", "{{resume}}"])]
    fix = {"kind": "steps", "answers": [{"qid": "email", "value": "other@example.com"}]}
    session = FakeSession(KNOWN)
    got, _ = fixed_run(tmp_path, session, fix, approved=approved, asked=KNOWN)
    assert got["status"] == "review" and not session.submitted
    assert [a["known"] for a in got["answers"]] == [True, False, True]


def test_a_value_the_fix_put_in_on_its_own_stops_for_review_once(tmp_path):
    held = [[], [{"qid": "first_name", "label": "First Name", "value": "Dana", "ticked": False},
                 {"qid": "source", "label": "How did you hear", "value": "Friend", "ticked": False}]]
    session = FakeSession(KNOWN, values=held)
    got, _ = fixed_run(tmp_path, session, STEPS)
    assert got["status"] == "review" and not session.submitted
    assert "“Friend” in “How did you hear”" in got["needs"]
    store.update_application(got["id"], status="submitting", answers=[dict(a, known=True) for a in got["answers"]])
    runner.run(store.get_application(got["id"]), ctx(tmp_path, FakeSession(KNOWN, values=held)))
    assert store.get_application(got["id"])["status"] == "submitted"  # you have seen it


def test_a_fix_whose_page_already_thanks_you_is_unsure_and_never_run_again(tmp_path):
    session = FakeSession(KNOWN, sent_early=True)
    got, _ = fixed_run(tmp_path, session, STEPS)
    assert got["status"] == "unsure" and not session.submitted


def test_a_failed_run_forgets_its_fix(tmp_path):
    got, _ = fixed_run(tmp_path, FakeSession(KNOWN, fail_on="fill"), STEPS)
    assert (got["status"], got["fix"]) == ("failed", None)


def test_a_fix_is_kept_when_a_captcha_stops_the_run(tmp_path):
    fix = {"kind": "steps", "answers": [{"qid": "email", "value": "other@example.com"}]}
    got, _ = fixed_run(tmp_path, FakeSession(KNOWN, challenges=["captcha"]), fix)
    assert (got["status"], got["fix"]) == ("needs_you", fix)


# ---------------------------------------------------------------- a careful site (LinkedIn): rarely, watched, by you
CAREFUL_URL = "https://careful.example/jobs/1"


class Careful(Recipe):
    key, name, careful = "careful", "Careful", True

    def matches(self, url):
        return "careful.example" in url


@pytest.fixture
def careful(monkeypatch):
    """A desktop, and a site whose recipe is careful, trusted as much as a site can be."""
    monkeypatch.setattr(sites, "BUILTIN", [Greenhouse(), Careful()])
    monkeypatch.setattr(browser, "has_display", lambda: True)
    sites.trust("careful")


def careful_run(tmp_path, *sessions, replies=(), no_window=False, **app_fields):
    app = new_app(**app_fields)
    store.update_application(app["id"], apply_url=CAREFUL_URL)
    context = ctx(tmp_path, *sessions, replies=replies)
    context.driver.no_window = no_window
    runner.run(store.get_application(app["id"]), context)
    return store.get_application(app["id"]), context


@pytest.mark.parametrize("known_locked", [False, True])
def test_a_careful_site_is_always_opened_in_a_shown_window(tmp_path, careful, known_locked):
    store.put_doc("apply_settings", {"show_browser": False})
    got, context = careful_run(tmp_path, FakeSession(KNOWN), no_window=known_locked)
    assert context.driver.opened == [("careful", CAREFUL_URL, True)] and got["status"] == "review"


def test_a_careful_site_is_never_opened_hidden(tmp_path, careful, monkeypatch):
    got, context = careful_run(tmp_path, StartFailed(NO_WINDOW))
    assert (got["status"], got["error"]) == ("failed", runner.NEEDS_WINDOW)
    assert [headed for _, _, headed in context.driver.opened] == [True]
    monkeypatch.setattr(browser, "has_display", lambda: False)
    got, context = careful_run(tmp_path)
    assert (got["error"], context.driver.opened) == (runner.NEEDS_WINDOW, [])


def test_a_careful_site_is_opened_for_two_applications_a_day(tmp_path, careful):
    first, _ = careful_run(tmp_path, FakeSession(KNOWN))
    careful_run(tmp_path, FakeSession(KNOWN))
    got, context = careful_run(tmp_path)
    assert got["status"] == "failed" and "2 applications a day" in got["error"] and context.driver.opened == []
    again = ctx(tmp_path, FakeSession(KNOWN))  # one of today's two may be opened again: to send it, once approved
    runner.run(store.get_application(first["id"]), again)
    assert len(again.driver.opened) == 1
    with store.engine().begin() as c:  # a day later
        c.execute(store.application_events.update().values(at=dt.datetime.now(dt.UTC) - dt.timedelta(hours=25)))
    assert careful_run(tmp_path, FakeSession(KNOWN))[0]["status"] == "review"


def test_a_careful_site_always_stops_for_you_and_sends_what_you_approved(tmp_path, careful):
    session = FakeSession(KNOWN)
    got, _ = careful_run(tmp_path, session)  # Automatic mode, every answer known, a site with approved submissions
    assert got["status"] == "review" and not session.submitted and runner.ALWAYS_REVIEWED in got["needs"]
    session = FakeSession(KNOWN)
    app = approve_all(got)
    store.update_application(app["id"], apply_url=CAREFUL_URL)
    runner.run(store.get_application(app["id"]), ctx(tmp_path, session))
    assert store.get_application(app["id"])["status"] == "submitted" and session.submitted


@pytest.mark.parametrize("check", ["captcha", "login", "code"])
def test_a_careful_sites_checks_are_left_to_you_in_the_open_window(tmp_path, careful, check):
    session = FakeSession(KNOWN, challenges=[check] * 4, solves="Solved it.", signs_in="signed in")
    got, context = careful_run(tmp_path, session)
    assert (session.captcha_tries, session.sign_ins, session.codes) == (0, 0, [])
    assert got["status"] == "review" and len(context.driver.opened) == 1  # you did it, and the run went on
    assert runner.CHECK_IS_YOURS in [e["message"] for e in store.list_events(got["id"])]


def test_a_careful_sites_check_nobody_does_needs_you(tmp_path, careful):
    session = FakeSession(KNOWN, challenges=["captcha"] * 400)
    got, _ = careful_run(tmp_path, session)
    assert (got["status"], got["waiting_for"], got["needs"]) == ("needs_you", "login", runner.CHECK_IS_YOURS)
    assert session.captcha_tries == 0 and session.closed


def test_a_careful_sites_check_nobody_does_after_submit_is_unsure(tmp_path, careful):
    got, _ = careful_run(tmp_path, FakeSession(KNOWN))
    app = approve_all(got)
    store.update_application(app["id"], apply_url=CAREFUL_URL)
    session = FakeSession(KNOWN, submit_result="", challenges=["", *["captcha"] * 400])
    runner.run(store.get_application(app["id"]), ctx(tmp_path, session))
    assert store.get_application(app["id"])["status"] == "unsure" and session.submitted


@pytest.mark.parametrize("dry_run, status", [(False, "unsure"), (True, "failed")])
def test_a_job_you_already_applied_to_can_be_marked_as_sent(tmp_path, dry_run, status):
    got, failures = failing(tmp_path, browser.AlreadySent("You already applied to this job."), dry_run=dry_run)
    assert (got["status"], got["error"], failures) == (status, "You already applied to this job.", [])
    assert dry_run or got["needs"] == "You already applied to this job."


# ---------------------------------------------------------------- a batch: the resume is built here, one more try
def in_batch(title="Backend Dev", turn=IN_BATCH):
    """A job and its application in a batch, queued with no resume yet: the application's id."""
    job_id = store.create_job(title=title, company="Acme", apply_url=URL, posting="We build APIs.")
    return store.create_application(job_id, None, mode="auto", dry_run=False, batch=1, turn=turn)["id"]


def batch_app(turn=IN_BATCH, **fields):
    """Like new_app, but one of a batch (see in_batch); `fields` are changed before it is claimed."""
    app_id = in_batch(turn=turn)
    if fields:
        store.update_application(app_id, **fields)
    return store.claim_application()


def once(tmp_path, app, session, recover=None):
    context = ctx(tmp_path, session)
    context.recover = recover
    runner.run(app, context)
    return store.get_application(app["id"])


def test_a_batch_job_builds_its_resume_first(tmp_path):
    app = batch_app()
    got = once(tmp_path, app, FakeSession(KNOWN))
    assert got["status"] == "submitted" and got["version_id"]
    assert store.get_job(app["job_id"])["sent_version_id"] == got["version_id"]
    assert [kind for kind, _ in events(app["id"])] == ["resume", "opened", "submitted"]


def test_a_repair_in_the_same_run_uses_the_resume_already_built(tmp_path):
    app = batch_app()
    context = ctx(tmp_path, FakeSession(KNOWN, fail_on="fill"), FakeSession(KNOWN))
    context.recover = lambda app, context, failure: runner.attempt(store.get_application(app["id"]), context,
                                                                    approving=False)
    runner.run(app, context)
    assert store.get_application(app["id"])["status"] == "submitted"
    assert len(store.list_versions(job_id=app["job_id"])) == 1


def test_an_approved_job_whose_resume_was_deleted_gets_no_new_one(tmp_path):
    got = once(tmp_path, batch_app(status="approved"), FakeSession(KNOWN))
    assert (got["status"], got["error"], got["version_id"]) == ("failed", runner.GONE, None)


def test_a_failed_batch_job_gets_one_more_try_and_is_then_stuck(tmp_path):
    app, broken = batch_app(), dict(fail_on="fill")
    got = once(tmp_path, app, FakeSession(KNOWN, **broken))
    assert (got["status"], got["turn"], got["needs"]) == ("queued", AGAIN, runner.ONE_MORE_TRY)
    assert got["error"] == "the page broke during fill" and ("failed", True) in events(app["id"])
    got = once(tmp_path, store.claim_application(), FakeSession(KNOWN, **broken))
    assert (got["status"], got["turn"], got["needs"]) == ("failed", AGAIN, "") and store.claim_application() is None


def test_a_job_running_when_you_stop_its_batch_gets_no_second_try(tmp_path):
    session = FakeSession(KNOWN, on_questions=lambda: store.stop_batch(1), fail_on="fill")
    got = once(tmp_path, batch_app(), session)
    assert (got["status"], got["needs"], got["error"]) == ("failed", "", "the page broke during fill")
    assert store.claim_application() is None


def test_the_second_try_can_send_it(tmp_path):
    app = batch_app()
    first = once(tmp_path, app, StartFailed(NO_WINDOW))
    assert first["status"] == "queued" and first["version_id"]
    got = once(tmp_path, store.claim_application(), FakeSession(KNOWN))
    assert (got["status"], got["needs"], got["error"]) == ("submitted", "", "")
    assert got["version_id"] == first["version_id"]


def test_an_approved_job_keeps_its_answers_for_the_second_try(tmp_path):
    answers = [dict(qid="first_name", value="Dana", field="first_name", source="profile", known=True, save="")]
    app = new_app(approved=answers, asked=KNOWN)
    store.update_application(app["id"], batch=1, turn=IN_BATCH)
    got = once(tmp_path, {**app, "batch": 1, "turn": IN_BATCH}, FakeSession(KNOWN, fail_on="fill"))
    assert (got["status"], got["turn"], got["answers"]) == ("approved", AGAIN, answers)


def mark_as_sent(app):
    """What picking the version under "The resume you sent" does."""
    store.update_job(app["job_id"], sent_at=dt.datetime.now(dt.UTC))


@pytest.mark.parametrize("waits", ["queued", "approved", "second try"])
def test_a_job_you_marked_as_sent_while_it_waited_is_not_sent(tmp_path, waits):
    app = batch_app(mode="review" if waits == "approved" else "auto")
    if waits == "approved":
        got = once(tmp_path, app, FakeSession(KNOWN))
        store.update_application(app["id"], status="approved", answers=[dict(a, known=True) for a in got["answers"]])
    elif waits == "second try":
        once(tmp_path, app, FakeSession(KNOWN, fail_on="fill"))
    else:
        store.update_application(app["id"], status="queued")
    mark_as_sent(app)
    versions, context = store.list_versions(), ctx(tmp_path, FakeSession(KNOWN))
    runner.run(store.claim_application(), context)
    got = store.get_application(app["id"])
    assert (got["status"], got["needs"], got["error"]) == ("cancelled", "", "")
    assert context.driver.opened == [] and store.list_versions() == versions  # no browser, and no resume
    last = store.list_events(app["id"])[-1]
    assert (last["kind"], last["message"]) == ("cancelled", runner.SENT_BY_YOU)
    assert store.claim_application() is None


def test_a_job_marked_as_sent_does_not_stop_the_batchs_next_one(tmp_path):
    ids = in_batch("Marked"), in_batch("Not marked")
    mark_as_sent(store.get_application(ids[0]))
    for _ in ids:
        once(tmp_path, store.claim_application(), FakeSession(KNOWN))
    assert [store.get_application(i)["status"] for i in ids] == ["cancelled", "submitted"]


def test_what_you_ask_for_yourself_is_sent_whatever_the_job_is_marked_as(tmp_path):
    app = batch_app(BY_HAND)
    mark_as_sent(app)
    assert once(tmp_path, app, FakeSession(KNOWN))["status"] == "submitted"


@pytest.mark.parametrize("session, status", [
    (FakeSession(KNOWN, submit_result=""), "unsure"),                  # it may have been sent
    (browser.DeadEnd("This job is no longer posted."), "failed"),      # nothing could work
    (FakeSession(KNOWN, challenges=["code"]), "needs_you"),
])
def test_no_second_try_where_it_cannot_help(tmp_path, session, status):
    got = once(tmp_path, batch_app(), session)
    assert (got["status"], got["turn"]) == (status, IN_BATCH)


@pytest.mark.parametrize("turn", [IN_BATCH, AGAIN])
@pytest.mark.parametrize("change", [dict(status="cancelled"), dict(status="queued", turn=BY_HAND)],
                         ids=["cancel", "retry"])
def test_a_failure_never_overrides_what_you_did_while_the_page_broke(tmp_path, turn, change):
    app = batch_app(turn, diagnosis={"tries": [{"kind": "steps"}]})

    def you_step_in_and_the_page_breaks():  # at once, so no later look at the status on the way can notice
        store.update_application(app["id"], **change)
        raise RuntimeError("the page broke")

    session = FakeSession(KNOWN, on_questions=you_step_in_and_the_page_breaks)
    got = once(tmp_path, app, session, lambda app, context, failure: failure)  # a repair that didn't notice either
    assert (got["status"], got["turn"], got["error"]) == (change["status"], change.get("turn", turn), "")
    assert "failed" not in [kind for kind, _ in events(app["id"])]


def test_a_job_sent_by_hand_gets_no_second_try(tmp_path):
    got = once(tmp_path, new_app(), FakeSession(KNOWN, fail_on="fill"))
    assert (got["status"], got["turn"]) == ("failed", BY_HAND)


def test_a_batch_job_without_a_link_gets_no_second_try(tmp_path):
    app = batch_app()
    store.update_job(app["job_id"], apply_url="")
    got = once(tmp_path, app, FakeSession(KNOWN))
    assert (got["status"], got["turn"], got["error"]) == ("failed", IN_BATCH, runner.NO_LINK)


@pytest.mark.parametrize("turn", [IN_BATCH, LAST])
def test_a_careful_site_gets_no_second_try(tmp_path, careful, turn):
    got = once(tmp_path, batch_app(turn, apply_url=CAREFUL_URL), FakeSession(KNOWN, fail_on="fill"))
    assert (got["status"], got["turn"]) == ("failed", turn)


@pytest.mark.parametrize("tries, repairs", [([{"kind": "steps"}], 1), ([], 2)])
def test_the_second_try_gets_fixes_only_if_none_were_tried(tmp_path, tries, repairs):
    asked = []

    def recover(app, context, failure):
        asked.append(app["turn"])
        store.update_application(app["id"], diagnosis={"tries": tries})
        return failure

    once(tmp_path, batch_app(), FakeSession(KNOWN, fail_on="fill"), recover)
    once(tmp_path, store.claim_application(), FakeSession(KNOWN, fail_on="fill"), recover)
    assert len(asked) == repairs


class Hangs(FakeSession):
    """Its page stops answering in `fill` or `submit`, and the worker gives up on it."""
    def __init__(self, during, **kwargs):
        super().__init__(KNOWN, **kwargs)
        self.during, self.gone = during, False

    def give_up(self):
        self.gone = True
        timing.doing().give_up()

    def fill(self, *args):
        super().fill(*args)
        if self.during == "fill":
            self.give_up()

    def submit(self):
        if self.during == "submit":
            self.give_up()
        return super().submit()

    def already_sent(self):
        if self.gone:
            raise RuntimeError("Target closed")
        return super().already_sent()


@pytest.mark.parametrize("during, status, turn", [("fill", "queued", AGAIN), ("submit", "unsure", IN_BATCH)])
def test_a_page_that_hangs_gets_no_fixes(tmp_path, during, status, turn):
    recover = Recover()
    got = once(tmp_path, batch_app(), Hangs(during), recover)
    assert (got["status"], got["turn"], recover.failures) == (status, turn, []) and "stopped answering" in got["error"]


def test_a_cancel_made_while_the_page_hung_holds(tmp_path):
    app = batch_app()

    class Cancelled(Hangs):
        def give_up(self):
            store.update_application(app["id"], status="cancelled")
            super().give_up()
    got = once(tmp_path, app, Cancelled("fill"))
    assert (got["status"], got["turn"]) == ("cancelled", IN_BATCH)


class HangsWhenAsked(Hangs):
    """Its page stops answering when asked for `asked` (a Session method)."""
    def __init__(self, asked, **kwargs):
        super().__init__("", **kwargs)
        self.asked_for = asked

    def _ask(self, name):
        if self.gone:
            raise RuntimeError("Target closed")
        if name == self.asked_for:
            self.give_up()

    def evidence(self):
        self._ask("evidence")
        return super().evidence()

    def values(self):
        self._ask("values")
        return super().values()

    def challenge(self):
        self._ask("challenge")
        return super().challenge()

    def screenshot(self):
        self._ask("screenshot")
        return super().screenshot()


HUNG_AFTER = "The page stopped answering (picture). "  # what goes before the failure whose evidence was being taken


def test_a_hang_while_the_evidence_is_taken_makes_it_a_hang(tmp_path):
    """A page that hangs in `fill` ends it with Playwright's own time limit; only the next question to it is stuck."""
    recover = Recover()
    got = once(tmp_path, batch_app(), HangsWhenAsked("evidence", fail_on="fill"), recover)
    assert (got["status"], got["turn"], recover.failures) == ("queued", AGAIN, [])
    assert got["error"] == HUNG_AFTER + "the page broke during fill"
    assert store.list_events(got["id"])[-1]["message"] == got["error"]


@pytest.mark.parametrize("session, fix, status, needs", [
    (dict(fail_on="submit"), None, "unsure", runner.NO_CONFIRMATION),
    (dict(submit_result=""), None, "unsure", runner.NO_CONFIRMATION),
    (dict(fail_on="fill"), {"kind": "steps", "answers": []}, "unsure", runner.CANNOT_TELL),  # the fix may have sent it
    (dict(submit_result="error"), None, "review", runner.FORM_ERROR),
])
def test_a_hang_while_the_evidence_is_taken_never_sends_again(tmp_path, session, fix, status, needs):
    recover = Recover()
    got = once(tmp_path, batch_app(fix=fix), HangsWhenAsked("evidence", **session), recover)
    assert (got["status"], got["turn"], got["needs"], recover.failures) == (status, IN_BATCH, needs, [])
    assert "stopped answering" in store.list_events(got["id"])[-1]["message"] and store.claim_application() is None


@pytest.mark.parametrize("asked, fix", [("values", {"kind": "steps", "answers": []}), ("challenge", None)])
def test_a_page_that_hangs_on_a_question_is_ended(tmp_path, asked, fix):
    got = once(tmp_path, batch_app(fix=fix), HangsWhenAsked(asked))
    assert (got["status"], got["turn"]) == ("queued", AGAIN) and "stopped answering" in got["error"]


def test_a_picture_that_hangs_is_left_out(tmp_path):
    app = batch_app(dry_run=True)
    got = once(tmp_path, app, HangsWhenAsked("screenshot"))
    assert got["status"] == "filled" and ("filled", False) in events(app["id"])


class CannotTell(FakeSession):
    """A page that, after a fix's fill or Next, can't be asked whether it was sent early."""
    def __init__(self, at, how):
        super().__init__(KNOWN, pages=[[q("phone", "Phone")]])
        self.at, self.how, self.went = at, how, False

    def next_page(self):
        self.went = True
        return super().next_page()

    def already_sent(self):
        if self.went != (self.at == "next page"):
            return False
        if self.how == "hangs":
            timing.doing().give_up()
            return False
        raise RuntimeError("Target closed")


@pytest.mark.parametrize("at", ["fill", "next page"])
@pytest.mark.parametrize("how", ["raises", "hangs"])
def test_a_fix_whose_page_cannot_be_asked_leaves_it_unsure(tmp_path, at, how):
    got = once(tmp_path, batch_app(fix={"kind": "steps", "answers": []}), CannotTell(at, how), Recover())
    assert (got["status"], got["turn"], got["needs"]) == ("unsure", IN_BATCH, runner.CANNOT_TELL)
    assert store.claim_application() is None


class Breaks(FakeSession):
    """Its page stops answering, or breaks, at the `nth` call of `asked`, and can't be asked anything after that."""
    def __init__(self, asked, nth, how="hangs", **kwargs):
        super().__init__(KNOWN, **kwargs)
        self.asked_for, self.nth, self.how, self.calls, self.gone = asked, nth, how, 0, False

    def _ask(self, name):
        if self.gone:
            raise RuntimeError("Target closed")
        self.calls += name == self.asked_for
        if name == self.asked_for and self.calls == self.nth:
            self.gone = True
            if self.how == "breaks":
                raise RuntimeError("the page broke")
            timing.doing().give_up()

    def questions(self):
        self._ask("questions")
        return super().questions()

    def values(self):
        self._ask("values")
        return super().values()

    def already_sent(self):
        self._ask("already_sent")
        return super().already_sent()


SECOND_PAGE = [[q("phone", "Phone")]]
FIX = {"kind": "steps", "answers": []}
# after page 1's fill: its second look at the values, page 2's questions, page 2's first look at the values
AFTER_A_FILL = [("values", 2, ()), ("questions", 2, SECOND_PAGE), ("values", 3, SECOND_PAGE)]


@pytest.mark.parametrize("asked, nth, pages", AFTER_A_FILL)
@pytest.mark.parametrize("how", ["hangs", "breaks"])
def test_a_run_that_breaks_after_a_fix_filled_is_unsure(tmp_path, asked, nth, pages, how):
    recover = Recover()
    got = once(tmp_path, batch_app(fix=FIX), Breaks(asked, nth, how, pages=pages), recover)
    assert (got["status"], got["turn"], got["needs"]) == ("unsure", IN_BATCH, runner.CANNOT_TELL)
    assert store.claim_application() is None
    if how == "hangs":  # nothing to diagnose
        assert recover.failures == []
    else:  # the report keeps what broke
        assert "the page broke" in recover.failures[0].trace


class ThanksLate(FakeSession):
    """Says nothing was sent right after the fill, and thanks you by the time the run has broken on page 2."""
    def questions(self):
        if self.page:
            self.sent_early = True
            raise RuntimeError("the page broke")
        return super().questions()


def test_a_late_thank_you_is_seen_when_the_run_breaks(tmp_path):
    got = once(tmp_path, batch_app(fix=FIX), ThanksLate(KNOWN, pages=SECOND_PAGE))
    assert (got["status"], got["needs"]) == ("unsure", runner.SENT_EARLY) and store.claim_application() is None


@pytest.mark.parametrize("sent, status, turn", [(True, "unsure", IN_BATCH), (False, "queued", AGAIN)])
def test_a_fix_that_finds_no_submit_asks_whether_it_sent(tmp_path, sent, status, turn):
    """The thank-you may have taken the form's place, Submit and all, after the look that followed the fill."""
    class NoSubmit(FakeSession):
        def submit(self):
            self.sent_early = sent
            return super().submit()
    got = once(tmp_path, batch_app(fix=FIX), NoSubmit(KNOWN, not_sent="No submit button was found on the form."))
    assert (got["status"], got["turn"]) == (status, turn)
    if sent:
        assert got["needs"] == runner.SENT_EARLY and store.claim_application() is None
