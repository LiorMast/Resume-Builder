"""The apply log: where a run's time goes, step by step, and nothing personal in it."""
import logging
import threading

import pytest

from backend.apply import ai, runner, timing
from tests.fake_browser import FakeSession
from tests.fake_llm import FakeClient
from tests.test_apply_runner import KNOWN, ctx, new_app, q, seeded  # noqa: F401  (seeded: the runner tests' data)
from tools.llm import NvidiaClient, call_json


@pytest.fixture
def log(tmp_path, monkeypatch):
    """What the log says, read when called."""
    monkeypatch.setenv("APPLY_LOG_DIR", str(tmp_path / "logs"))
    return lambda: (tmp_path / "logs" / "apply.log").read_text(encoding="utf-8")


@pytest.fixture
def clock(monkeypatch):
    """A clock the test moves on itself."""
    now = [100.0]
    monkeypatch.setattr(timing, "clock", lambda: now[0])
    return lambda seconds: now.__setitem__(0, now[0] + seconds)


def test_a_run_ends_with_where_its_time_went(log, clock):
    with timing.run(43):
        with timing.step("load page"):
            clock(4)
        for _ in range(2):  # the pages of one form count together
            with timing.step("fill"):
                clock(10)
        clock(1.5)  # nothing says what this was
    assert "#43 done in 25.5 s: fill 20.0 · load page 4.0 · other 1.5" in log()


def test_a_step_shows_while_it_is_still_going(log, clock):
    with timing.run(43):
        with timing.step("AI draft", "3 questions"):
            assert log().rstrip().endswith("#43 AI draft (3 questions)…")
            clock(5)
        assert log().rstrip().endswith("#43 AI draft: 5.0 s")


def test_a_step_that_fails_says_so_without_its_message(log, clock):
    with pytest.raises(ValueError), timing.run(43), timing.step("fill"):
        clock(2)
        raise ValueError("No option “Dana Levi”")
    assert "#43 fill: 2.0 s, ValueError" in log() and "Dana Levi" not in log()


def test_steps_outside_a_run_are_logged_too(log, clock):
    with timing.run(43):
        pass
    with timing.step("fill"):
        clock(1)
    assert "fill: 1.0 s" in log() and "#43 fill" not in log()


def test_two_runs_at_once_are_told_apart(log):
    """A failure you reported is diagnosed in a thread of its own while the worker goes on."""
    def other():
        with timing.run(7), timing.step("diagnosis"):
            pass
    with timing.run(43):
        thread = threading.Thread(target=other)
        thread.start()
        thread.join()
        with timing.step("fill"):
            pass
    lines = log().splitlines()
    assert sum("#7 diagnosis:" in line for line in lines) == 1 == sum("#43 fill:" in line for line in lines)
    assert "diagnosis" not in next(line for line in lines if "#43 done" in line)


def test_the_log_is_private_to_you(log, tmp_path):
    with timing.run(43):
        pass
    assert (tmp_path / "logs").stat().st_mode & 0o777 == 0o700


def test_a_log_that_cannot_be_written_never_stops_a_run(tmp_path, monkeypatch):
    (tmp_path / "taken").write_text("a file where the folder should go")
    monkeypatch.setenv("APPLY_LOG_DIR", str(tmp_path / "taken"))
    with timing.run(43), timing.step("fill"):
        done = True
    assert done


def test_each_failed_try_of_an_ai_request_is_logged(log):
    def silent(req, timeout=None):
        raise TimeoutError("The read operation timed out")
    client = NvidiaClient(api_key="k", models=["nv-a"], opener=silent, sleep=lambda s: None, max_retries=1, timeout=45)
    with timing.run(43), pytest.raises(RuntimeError):
        call_json(client, system="S", user="U", schema={})
    assert log().count("#43 NVIDIA nv-a: The read operation timed out") == 2


@pytest.mark.usefixtures("db")
def test_an_application_logs_its_steps_but_no_answers(tmp_path, log):
    client = FakeClient([{"matches": [{"qid": "why", "field": "none"}]},
                         {"answers": [{"qid": "why", "value": "Because of the secret sauce."}]}])
    app = new_app()
    runner.run(app, ctx(tmp_path, FakeSession(KNOWN + [q("why", "Why Acme, of all places?", "long_text")]),
                        client=client))
    said, tag = log(), f"#{app['id']} "
    for step in ("read questions", "AI match", "AI draft", "resume file", "fill"):
        assert f"{tag}{step}:" in said, step
    assert f"{tag}now review" in said and f"{tag}done in" in said
    for private in ("Dana", "dana@example.com", "050", "secret sauce", "of all places"):
        assert private not in said


@pytest.mark.usefixtures("db")
def test_a_sent_application_logs_its_submit(tmp_path, log):
    app = new_app()
    runner.run(app, ctx(tmp_path, FakeSession(KNOWN)))
    assert f"#{app['id']} submit:" in log() and f"#{app['id']} now submitted" in log()


def test_ai_steps_say_how_many_questions_and_which_model(log):
    client = FakeClient([{"picks": []}])
    client.model = "some-model"
    with timing.run(43):
        ai._call(client, "AI pick", 2, "S", "U", "picks", "option")
    assert "#43 AI pick (2 questions, some-model)…" in log()


def test_the_log_does_not_repeat_itself_elsewhere(log, caplog):
    """One handler however many runs there were."""
    for _ in range(3):
        with timing.run(43):
            pass
    assert log().count("#43 done in") == 3
    assert logging.getLogger("backend.apply").level <= logging.INFO


def test_the_step_under_way_can_be_asked_for(log, clock):
    with timing.run(43):
        assert timing.doing(43) is None
        with timing.step("fill"):
            clock(12)
            assert (timing.doing(43).step, timing.doing().seconds, timing.doing(7)) == ("fill", 12.0, None)
        assert timing.doing(43) is None


@pytest.mark.parametrize("raises", [False, True])  # the freed call may fail, or its error be swallowed
def test_a_step_given_up_on_ends_as_hung(log, raises):
    with timing.run(43), pytest.raises(timing.Hung, match="stopped answering"), timing.step("fill"):
        timing.doing().give_up()
        if raises:
            raise RuntimeError("Target closed")


def test_a_run_that_is_not_watched_leaves_the_step_under_way_alone(log):
    """A diagnosis of an application may still be running when it is tried again."""
    began, leave = threading.Event(), threading.Event()

    def diagnose():
        with timing.run(43, watched=False), timing.step("Claude's diagnosis"):
            began.set()
            leave.wait(5)
    other = threading.Thread(target=diagnose)
    with timing.run(43), timing.step("fill"):
        other.start()
        assert began.wait(5) and timing.doing().step == "fill"
        leave.set()
        other.join()
        assert timing.doing().step == "fill"
