"""One application through its states, with a scripted browser (needs Postgres)."""
import pytest

from backend import store
from backend.apply import bank, browser, files, runner, sites
from backend.apply.ai import NOT_SET_UP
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
    session = FakeSession(KNOWN, submit_result="", challenges=["", "login"])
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
