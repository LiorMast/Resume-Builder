"""The self-repair: a failed application is diagnosed, fixed and tried again (needs Postgres)."""
import datetime as dt
import json
import threading
from pathlib import Path

import pytest

from backend import store
from backend.apply import healing, runner, sites, timing
from backend.apply.browser import BrowserBusy
from backend.apply.model import AGAIN, IN_BATCH
from tests.fake_browser import FakeSession
from tests.fake_llm import FakeClient
from tests.test_apply_fixes import GOOD, reply, step
from tests.test_apply_runner import (CAREFUL_URL, KNOWN, NO_WINDOW, SECOND_PAGE, Breaks, HangsWhenAsked,  # noqa: F401
                                     StartFailed, batch_app, careful, ctx, new_app, q, seeded)
from tools.llm import LLMStop

pytestmark = pytest.mark.usefixtures("db")
BROKEN = dict(not_sent="No submit button was found on the form.")


@pytest.fixture(autouse=True)
def folder(tmp_path, monkeypatch):
    monkeypatch.setenv("APPLY_DIAGNOSES_DIR", str(tmp_path / "diagnoses"))
    return tmp_path / "diagnoses"


def limits(tries, code):
    store.put_doc("apply_settings", {"fix_tries": tries, "code_tries": code})


def steps(what="Click the div.", **parts):
    return reply(**{"submit": [step()], "what": what, **parts})


def code(what="A new submit_button.", text=GOOD, **parts):
    return {**{k: v for k, v in reply(what=what, **parts).items() if k not in (
        "after_open", "fields", "after_fill", "next", "submit")}, "code": text}


def heal(tmp_path, sessions, replies, app=None, **app_fields):
    app, client = app or new_app(**app_fields), FakeClient(replies)
    context = ctx(tmp_path, *sessions)
    context.recover = lambda *args: healing.recover(*args, client=client)
    (tmp_path / "scratch").mkdir(exist_ok=True)
    context.folder = tmp_path / "scratch"
    runner.run(app, context)
    return store.get_application(app["id"]), client, context


def kinds(client):
    return ["code" if "code" in c["schema"]["properties"] else "steps" if "submit" in c["schema"]["properties"] else ""
            for c in client.calls]


def test_a_fix_that_works_sends_the_application(tmp_path):
    works = FakeSession(KNOWN)
    got, client, context = heal(tmp_path, [FakeSession(KNOWN, **BROKEN), works], [steps()])
    assert got["status"] == "submitted" and works.submitted and got["needs"] == ""
    assert context.driver.fixes[0] is None and context.driver.fixes[1]["submit"][0]["action"] == "click"
    found = got["diagnosis"]
    assert (found["cause"], found["result"], found["permanent_fix"]) == ("c", "submitted", "p")
    assert found["tries"] == [{"kind": "steps", "what": "Click the div.", "result": "submitted", "message": ""}]
    assert Path(found["folder"], "report.md").exists()
    assert sites.load()["trusted"]["greenhouse"] == 1
    said = [e["message"] for e in store.list_events(got["id"])]
    assert BROKEN["not_sent"] in said and any("Click the div." in m for m in said)


def test_repair_steps_come_first_then_rewritten_code_up_to_the_limit(tmp_path):
    got, client, context = heal(tmp_path, [FakeSession(KNOWN, **BROKEN) for _ in range(4)],
                                [steps("One."), steps("Two."), code("Three.")])
    assert kinds(client) == ["steps", "steps", "code"]  # 3 tries by default, the last one with code
    assert (got["status"], got["error"], got["fix"]) == ("failed", BROKEN["not_sent"], None)
    assert [t["what"] for t in got["diagnosis"]["tries"]] == ["One.", "Two.", "Three."]
    assert context.driver.fixes[3]["kind"] == "code" and Path(context.driver.fixes[3]["path"]).read_text() == GOOD
    assert "One." in client.calls[1]["user"] and "Two." in client.calls[2]["user"]  # each try knows the earlier ones


@pytest.mark.parametrize("tries, code_tries, expected", [(2, 2, ["code", "code"]), (2, 0, ["steps", "steps"]),
                                                         (1, 0, ["steps"]), (0, 0, [""])])
def test_the_limits_set_how_many_tries_and_which_kind(tmp_path, tries, code_tries, expected):
    limits(tries, code_tries)
    got, client, _ = heal(tmp_path, [FakeSession(KNOWN, **BROKEN) for _ in range(tries + 1)],
                          [code() if kind == "code" else steps() for kind in expected])
    assert kinds(client) == expected and got["status"] == "failed" and got["diagnosis"]["cause"] == "c"
    assert len(got["diagnosis"]["tries"]) == tries


def test_what_may_have_been_sent_is_diagnosed_and_never_sent_again(tmp_path):
    first = FakeSession(KNOWN, submit_result="")
    got, client, context = heal(tmp_path, [first], [reply(sent="yes", cause="The page says it was received.")])
    assert got["status"] == "unsure" and kinds(client) == [""] and len(context.driver.opened) == 1
    assert "The page says it was received." in got["needs"] and got["needs"].startswith(runner.NO_CONFIRMATION)


def test_a_try_that_ends_unsure_stops_the_repair(tmp_path):
    got, client, context = heal(tmp_path, [FakeSession(KNOWN, **BROKEN), FakeSession(KNOWN, submit_result="")],
                                [steps(), reply(sent="unknown")])
    assert got["status"] == "unsure" and len(context.driver.opened) == 2 and kinds(client) == ["steps", ""]


def test_a_try_nobody_answered_ends_the_repair_and_keeps_its_cause(tmp_path):
    asks = FakeSession(KNOWN, challenges=["login"] * 1000)
    got, client, context = heal(tmp_path, [FakeSession(KNOWN, **BROKEN), asks], [steps(cause="No Submit there.")],
                                attended=True)
    assert (got["status"], got["error"]) == ("failed", runner.TIMED_OUT) and len(context.driver.opened) == 2
    assert kinds(client) == ["steps"] and got["diagnosis"]["cause"] == "No Submit there."


@pytest.mark.parametrize("sent, status, runs", [("no", "submitted", 2), ("unknown", "review", 1), ("yes", "unsure", 1)])
def test_a_refused_form_is_sent_again_only_when_it_was_clearly_not_sent(tmp_path, sent, status, runs):
    refused = FakeSession(KNOWN, submit_result="error", errors=["Phone"])
    got, _, context = heal(tmp_path, [refused, FakeSession(KNOWN)], [steps(sent=sent)])
    assert got["status"] == status and len(context.driver.opened) == runs


def test_a_changed_answer_waits_for_you_and_is_then_sent_with_the_fix(tmp_path):
    got, _, _ = heal(tmp_path, [FakeSession(KNOWN, fail_on="fill"), FakeSession(KNOWN)],
                     [steps(answers=[{"qid": "first_name", "value": "Danielle"}])])
    assert got["status"] == "review" and got["answers"][0]["value"] == "Danielle"
    assert got["diagnosis"]["result"] == "review" and got["fix"]["submit"]
    store.update_application(got["id"], status="submitting", answers=[dict(a, known=True) for a in got["answers"]])
    last = FakeSession(KNOWN)
    context = ctx(tmp_path, last)
    runner.run(store.get_application(got["id"]), context)
    assert store.get_application(got["id"])["status"] == "submitted" and context.driver.fixes[0]["submit"]
    assert last.filled_with[0]["value"] == "Danielle"


def test_a_refused_fix_counts_as_a_try_and_claude_is_told_why(tmp_path):
    bad = code(text=GOOD.replace("import re\n", "import re\nimport os\n"))
    limits(2, 2)
    got, client, context = heal(tmp_path, [FakeSession(KNOWN, **BROKEN), FakeSession(KNOWN)], [bad, code()])
    assert got["status"] == "submitted" and len(context.driver.opened) == 2  # the refused one never ran
    first, second = got["diagnosis"]["tries"]
    assert first["result"] == "refused" and "import os" in first["message"] and second["result"] == "submitted"
    assert "import os" in client.calls[1]["user"]
    kept = Path(got["diagnosis"]["folder"], "try-1", "recipe.py").read_text()
    assert "import os" in kept  # kept to look at


def test_giving_up_ends_it_with_the_reason(tmp_path):
    got, client, context = heal(tmp_path, [FakeSession(KNOWN, **BROKEN)], [steps(give_up="The job is closed.")])
    assert got["status"] == "failed" and len(context.driver.opened) == 1 and got["diagnosis"]["tries"] == []
    assert got["diagnosis"]["note"] == "The job is closed."


SEEN = dict(sent="yes", cause="The page says it was received.")


@pytest.mark.parametrize("parts, tries, note", [
    (dict(give_up="The job is closed."), 3, "The job is closed."),
    (SEEN, 3, f"{healing.SENT['yes']} {SEEN['cause']}"),
    (SEEN, 0, f"{healing.SENT['yes']} {SEEN['cause']}"),
], ids=["gave up", "sent", "sent, no tries wanted"])
def test_a_batch_job_that_was_sent_or_cannot_work_gets_no_second_try(tmp_path, parts, tries, note):
    limits(tries, min(tries, 1))
    got, _, context = heal(tmp_path, [FakeSession(KNOWN, **BROKEN)], [steps(**parts)], app=batch_app())
    assert (got["status"], got["turn"], got["needs"]) == ("failed", IN_BATCH, "")
    assert len(context.driver.opened) == 1 and got["diagnosis"]["tries"] == []
    assert got["diagnosis"]["note"] == note and store.claim_application() is None


def test_a_browser_that_will_not_start_is_diagnosed_but_not_retried(tmp_path):
    got, client, context = heal(tmp_path, [StartFailed(NO_WINDOW)], [reply(cause="The desktop was locked.")])
    assert got["error"] == NO_WINDOW and kinds(client) == [""] and got["diagnosis"]["cause"] == "The desktop was locked."


@pytest.mark.parametrize("trouble", [LLMStop("claude -p: Not logged in"), RuntimeError("odd")])
def test_without_claude_the_report_is_still_kept(tmp_path, trouble):
    got, _, _ = heal(tmp_path, [FakeSession(KNOWN, **BROKEN)], [trouble])
    assert (got["status"], got["error"]) == ("failed", BROKEN["not_sent"])
    assert str(trouble) in got["diagnosis"]["note"]
    assert json.loads(Path(got["diagnosis"]["folder"], "report.json").read_text())["note"] == got["diagnosis"]["note"]


def test_a_report_that_cannot_be_written_never_hides_the_failure(tmp_path, monkeypatch):
    monkeypatch.setenv("APPLY_DIAGNOSES_DIR", "/proc/nowhere")
    got, client, _ = heal(tmp_path, [FakeSession(KNOWN, **BROKEN)], [])
    assert (got["status"], got["error"]) == ("failed", BROKEN["not_sent"]) and client.calls == []


def test_a_report_that_breaks_after_a_try_keeps_how_the_try_ended(tmp_path, monkeypatch):
    """Unsure must stay unsure: falling back on the first failure would let Retry send it twice."""
    def full(*args, **kwargs):
        raise OSError("No space left on device")
    monkeypatch.setattr("backend.apply.report.Report.tried", full)
    got, _, _ = heal(tmp_path, [FakeSession(KNOWN, **BROKEN), FakeSession(KNOWN, submit_result="")], [steps()])
    assert got["status"] == "unsure"


def test_cancelling_while_claude_thinks_stops_it(tmp_path):
    def cancel(call):
        [app] = store.list_applications()
        assert app["status"] == "preparing" and "try 1 of 3" in app["needs"]
        store.update_application(app["id"], status="cancelled")
        return steps()
    got, _, context = heal(tmp_path, [FakeSession(KNOWN, **BROKEN)], [cancel])
    assert got["status"] == "cancelled" and len(context.driver.opened) == 1


def test_a_captcha_on_a_try_waits_for_you_with_the_fix_kept(tmp_path):
    got, _, _ = heal(tmp_path, [FakeSession(KNOWN, **BROKEN), FakeSession(KNOWN, challenges=["captcha"])], [steps()])
    assert got["status"] == "needs_you" and got["fix"]["submit"] and got["diagnosis"]["result"] == "needs_you"


def test_an_approved_application_stays_approved_through_a_repair(tmp_path):
    approved = [{"qid": x["id"], "value": v, "field": x["id"], "source": "bank", "known": True, "save": "job"}
                for x, v in zip(KNOWN, ["Danielle", "dana@example.com", "{{resume}}"])]
    works = FakeSession(KNOWN)
    got, _, _ = heal(tmp_path, [FakeSession(KNOWN, **BROKEN), works], [steps()], mode="review", approved=approved,
                     asked=KNOWN)
    assert got["status"] == "submitted" and works.filled_with[0]["value"] == "Danielle"


def test_a_dry_run_is_repaired_but_never_sent(tmp_path):
    works = FakeSession(KNOWN)
    got, _, _ = heal(tmp_path, [FakeSession(KNOWN, fail_on="fill"), works], [steps()], dry_run=True)
    assert got["status"] == "filled" and not works.submitted


def test_a_browser_taken_by_another_app_hands_the_application_back(tmp_path):
    with pytest.raises(BrowserBusy):
        heal(tmp_path, [FakeSession(KNOWN, **BROKEN), BrowserBusy("busy")], [steps()])


def test_the_worker_repairs_with_claude_whatever_the_ai_provider(monkeypatch):
    import shutil

    from backend.apply import worker
    context = worker.context()
    shutil.rmtree(context.folder)
    assert context.recover is healing.recover
    asked = []
    monkeypatch.setattr("tools.llm.make_client", lambda provider, **kw: asked.append(provider) or "client")
    store.put_doc("llm_provider", "nvidia")
    assert healing.claude() == "client" and asked == ["claude"]


# ---------------------------------------------------------------- you say it failed
def ended(status, **fields):
    """An application whose run is over, with the picture its run left."""
    app = new_app()
    store.update_application(app["id"], status=status, recipe="greenhouse", questions=KNOWN[:1],
                             answers=[{"qid": "first_name", "value": "Dana", "source": "bank", "known": True}], **fields)
    store.add_event(app["id"], status, "Sent.", b"\x89PNG the last page")
    return store.get_application(app["id"])


def report_failed(app, *replies, details="No email came, and their portal shows no CV."):
    client = FakeClient(replies)
    store.update_application(app["id"], status="failed", fix=None)
    healing.reported(app, details, client=client)
    return store.get_application(app["id"]), client


def test_what_you_say_failed_is_diagnosed_from_your_words_and_what_the_run_left():
    got, client = report_failed(ended("submitted"), steps())
    [call] = client.calls
    assert "their portal shows no CV" in call["user"] and '"answer": "Dana"' in call["user"]
    found = got["diagnosis"]
    assert (got["status"], found["cause"], found["result"]) == ("failed", "c", "failed")
    folder = Path(found["folder"])
    assert "their portal shows no CV" in (folder / "report.md").read_text()
    assert (folder / "try-0" / "form.png").read_bytes() == b"\x89PNG the last page"


def test_the_fix_waits_for_retry_and_nothing_is_sent_before(tmp_path):
    got, _ = report_failed(ended("submitted"), steps())
    assert got["fix"]["submit"] and got["diagnosis"]["tries"] == [
        {"kind": "steps", "what": "Click the div.", "result": "ready", "message": ""}]
    store.update_application(got["id"], status="submitting")  # Retry: every answer is approved
    context = ctx(tmp_path, FakeSession(KNOWN[:1]))
    runner.run(store.get_application(got["id"]), context)
    assert context.driver.fixes[0]["submit"] and store.get_application(got["id"])["status"] == "submitted"


@pytest.mark.parametrize("tries, code_tries, expected", [(1, 1, "code"), (0, 0, "")])
def test_the_limits_set_the_kind_of_fix_for_retry(tries, code_tries, expected):
    limits(tries, code_tries)
    got, client = report_failed(ended("submitted"), code() if expected else reply())
    assert kinds(client) == [expected] and (got["fix"] or {}).get("kind", "") == expected
    if expected:
        assert Path(got["fix"]["path"]).read_text() == GOOD


def test_a_fix_for_retry_that_is_refused_is_kept_out(tmp_path):
    got, _ = report_failed(ended("submitted"), reply())  # a fix that changes nothing
    [tried] = got["diagnosis"]["tries"]
    assert got["fix"] is None and (tried["result"], tried["message"]) == ("refused", "the fix changes nothing.")


def test_what_an_unsure_run_left_in_its_report_is_shown_again(tmp_path):
    first = FakeSession(KNOWN, submit_result="", errors=["Upload a CV"])
    unsure, _, _ = heal(tmp_path, [first], [reply(sent="unknown")])
    left = Path(unsure["diagnosis"]["folder"], "try-0")
    (left / "form.html").write_text("<form>the odd form</form>")
    (left / "network.json").write_text('[{"method": "POST", "status": 422}]')
    got, client = report_failed(unsure, steps())
    asked = client.calls[0]["user"]
    assert "the odd form" in asked and '"status": 422' in asked and "Upload a CV" in asked
    assert got["diagnosis"]["folder"] != unsure["diagnosis"]["folder"]


@pytest.mark.parametrize("ran_again", [False, True])
def test_the_report_counts_only_when_it_is_of_the_last_run(tmp_path, ran_again):
    """An unsure application is marked as sent by you (its report is of that run) or sent by a later run."""
    app, _, _ = heal(tmp_path, [FakeSession(KNOWN, submit_result="")], [reply(sent="unknown")])
    Path(app["diagnosis"]["folder"], "try-0", "form.html").write_text("<form>the odd form</form>")
    if ran_again:
        store.update_application(app["id"], status="submitting")
        runner.run(store.get_application(app["id"]), ctx(tmp_path, FakeSession(KNOWN)))
    store.update_application(app["id"], status="submitted")
    _, client = report_failed(store.get_application(app["id"]), steps())
    assert ("the odd form" in client.calls[0]["user"]) is not ran_again


def test_claude_thinking_it_was_sent_after_all_warns_you_and_makes_no_fix():
    got, _ = report_failed(ended("unsure"), steps(sent="yes", cause="The page says thank you."))
    assert got["status"] == "failed" and got["fix"] is None and got["diagnosis"]["tries"] == []
    assert got["diagnosis"]["note"] == healing.MAYBE_SENT


def test_the_fix_an_application_was_sent_with_is_known_to_claude():
    used = {"kind": "steps", "answers": [], "submit": [step(name="Launch")]}
    _, client = report_failed(ended("submitted", fix=used), steps())
    assert "Launch" in client.calls[0]["user"].split("## EARLIER TRIES")[1].split("## THE RECIPE")[0]


def test_retrying_while_claude_thinks_leaves_the_new_run_alone():
    app = ended("submitted")

    def retry(call):
        store.update_application(app["id"], status="queued")
        return steps()
    got, _ = report_failed(app, retry)
    assert (got["status"], got["fix"], got["diagnosis"]) == ("queued", None, None)


@pytest.mark.parametrize("trouble", ["claude", "disk"])
def test_a_reported_failure_stays_failed_without_a_diagnosis(monkeypatch, trouble):
    if trouble == "disk":
        monkeypatch.setenv("APPLY_DIAGNOSES_DIR", "/proc/nowhere")
    got, _ = report_failed(ended("submitted"), LLMStop("claude -p: Not logged in"))
    assert got["status"] == "failed" and got["fix"] is None
    if trouble == "claude":
        assert "Not logged in" in got["diagnosis"]["note"]
    else:
        assert store.list_events(got["id"])[-1]["kind"] == "diagnosis"


def test_a_careful_site_is_diagnosed_but_never_run_again(tmp_path, careful):  # noqa: F811
    app, client = new_app(), FakeClient([reply()])
    store.update_application(app["id"], apply_url=CAREFUL_URL)
    context = ctx(tmp_path, FakeSession(KNOWN, fail_on="fill"))
    context.recover = lambda *args: healing.recover(*args, client=client)
    runner.run(store.get_application(app["id"]), context)
    got = store.get_application(app["id"])
    assert got["status"] == "failed" and len(context.driver.opened) == 1 and kinds(client) == [""]
    assert got["diagnosis"]["cause"] == "c" and got["fix"] is None


@pytest.mark.parametrize("asked, status, turn", [("questions", "queued", AGAIN), ("values", "unsure", IN_BATCH)])
def test_a_hang_during_a_repair_try_ends_the_repair_undiagnosed(tmp_path, asked, status, turn):
    """Before the fix filled anything the batch job keeps its second try; after, it may have been sent."""
    hung = Breaks(asked, 1 if asked == "questions" else 2)
    got, client, _ = heal(tmp_path, [FakeSession(KNOWN, **BROKEN), hung], [steps()], app=batch_app())
    assert len(client.calls) == 1 and (got["status"], got["turn"]) == (status, turn)


def test_a_hang_while_a_repair_trys_evidence_is_taken_ends_the_repair(tmp_path):
    hung = HangsWhenAsked("evidence", fail_on="questions")
    got, client, _ = heal(tmp_path, [FakeSession(KNOWN, **BROKEN), hung], [steps()], app=batch_app())
    assert len(client.calls) == 1 and (got["status"], got["turn"]) == ("queued", AGAIN)


def test_what_may_have_been_sent_is_submitting_while_claude_looks(tmp_path):
    """Should the app stop then, it becomes unsure rather than going back in the queue."""
    seen = []

    def look(call):
        [app] = store.list_applications()
        seen.append(app["status"])
        store.repair_stale(dt.timedelta(seconds=-1))  # the app stopped, and started again
        seen.append(store.get_application(app["id"])["status"])
        assert store.claim_application() is None
        return reply(sent="unknown")
    broken = Breaks("questions", 2, "breaks", pages=SECOND_PAGE)
    got, _, _ = heal(tmp_path, [FakeSession(KNOWN, **BROKEN), broken], [steps(), look], app=batch_app())
    assert seen == ["submitting", "unsure"] and got["status"] == "unsure"


def test_a_diagnosis_leaves_the_step_of_a_new_run_to_be_watched():
    """Marked as failed while its picture still hangs: Claude's look mustn't take the step's place."""
    app = ended("submitted")
    seen = []

    def look(call):
        seen.append(timing.doing(app["id"]).step)
        return reply(sent="no")
    with timing.run(app["id"]), timing.step("picture"):
        other = threading.Thread(target=report_failed, args=(app, look))
        other.start()
        other.join(30)
        seen.append(timing.doing(app["id"]).step)
    assert seen == ["picture", "picture"]
