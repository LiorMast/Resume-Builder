"""The folder a failure leaves behind (needs Postgres for the application it describes)."""
import json
import stat

import pytest

from backend import store
from backend.apply import report, runner
from backend.apply.evidence import Evidence
from tests.test_apply_runner import KNOWN, new_app, seeded  # noqa: F401

pytestmark = pytest.mark.usefixtures("db")


@pytest.fixture(autouse=True)
def folder(tmp_path, monkeypatch):
    monkeypatch.setenv("APPLY_DIAGNOSES_DIR", str(tmp_path / "diagnoses"))
    return tmp_path / "diagnoses"


def failure(message="No submit button was found on the form."):
    return runner.Failure("failed", message, {"error": message}, repairable=True, trace="Traceback: NotSent",
                          questions=KNOWN[:1], answers=[{"qid": "first_name", "value": "Dana", "source": "bank"}],
                          evidence=Evidence(url="https://x.example/job", title="Job", form_shot=b"\x89PNG form",
                                            window_shot=b"\x89PNG window", html={"form": "<form>hi</form>"},
                                            values=[{"qid": "", "label": "Name", "value": "Dana", "ticked": False}],
                                            console=["warning: late"], network=[{"method": "POST", "status": 422}]))


def started(tmp_path):
    app = new_app()
    store.update_application(app["id"], recipe="greenhouse")
    (tmp_path / "scratch").mkdir()
    (tmp_path / "scratch" / "Dana_CV.pdf").write_bytes(b"%PDF")
    return report.Report(store.get_application(app["id"]), failure(), tmp_path / "scratch")


def test_the_folder_holds_everything_about_the_failure(tmp_path, folder):
    r = started(tmp_path)
    assert r.folder.parent == folder and r.folder.name.endswith("-greenhouse")
    assert stat.S_IMODE(folder.stat().st_mode) == 0o700
    names = {str(p.relative_to(r.folder)) for p in r.folder.rglob("*") if p.is_file()}
    assert {"report.md", "report.json", "recipe.py", "Dana_CV.pdf", "try-0/form.png", "try-0/window.png",
            "try-0/form.html", "try-0/values.json", "try-0/console.log", "try-0/network.json",
            "try-0/error.txt"} <= names
    data = json.loads((r.folder / "report.json").read_text())
    assert data["job"]["company"] == "Acme" and data["failure"]["answers"][0]["value"] == "Dana"
    assert data["settings"]["mode"] == "auto" and data["app_commit"]
    text = (r.folder / "report.md").read_text()
    assert "No submit button was found" in text and "Backend Dev" in text


def test_each_try_is_added_as_it_happens(tmp_path):
    r = started(tmp_path)
    r.diagnosed({"cause": "The button is a div.", "sent": "no", "permanent_fix": "Look for role-less buttons."})
    r.tried("steps", "Click the div.", {"kind": "steps", "submit": []}, "failed", failure("Still no button."))
    r.tried("code", "New submit_button.", {"kind": "code", "answers": []}, "submitted", None,
            code="class New: pass\n", original="class Old: pass\n")
    r.finish("submitted")
    assert json.loads((r.folder / "try-1" / "fix.json").read_text())["kind"] == "steps"
    assert "Still no button." in (r.folder / "try-1" / "error.txt").read_text()
    assert (r.folder / "try-1" / "form.png").exists() and not (r.folder / "try-2" / "form.png").exists()
    diff = (r.folder / "try-2" / "recipe.diff").read_text()
    assert "-class Old: pass" in diff and "+class New: pass" in diff
    text = (r.folder / "report.md").read_text()
    for said in ("The button is a div.", "Click the div.", "Still no button.", "New submit_button.",
                 "Look for role-less buttons.", "submitted"):
        assert said in text
    assert r.summary() == {
        "folder": str(r.folder), "cause": "The button is a div.", "sent": "no",
        "permanent_fix": "Look for role-less buttons.", "result": "submitted", "note": "",
        "tries": [{"kind": "steps", "what": "Click the div.", "result": "failed", "message": "Still no button."},
                  {"kind": "code", "what": "New submit_button.", "result": "submitted", "message": ""}]}


def test_two_failures_in_one_minute_get_their_own_folders(tmp_path):
    first = started(tmp_path)
    second = report.Report(first.app, failure(), tmp_path / "scratch")
    assert first.folder != second.folder


def test_a_macro_is_kept_as_its_steps_and_a_failure_without_a_page_still_reports(tmp_path):
    key = "recorded:acme"
    store.put_doc("recipes", {"recorded": [{"key": key, "name": "Acme", "pattern": "x/*", "steps": [],
                                            "submit_step": 0}], "trusted": {}})
    app = new_app()
    store.update_application(app["id"], recipe=key)
    bare = runner.Failure("failed", "Chrome did not open.", {"error": "Chrome did not open."})
    r = report.Report(store.get_application(app["id"]), bare, tmp_path)
    assert json.loads((r.folder / "macro.json").read_text())["key"] == key
    assert "Chrome did not open." in (r.folder / "try-0" / "error.txt").read_text()


@pytest.mark.parametrize("status, words", [
    ("submitted", "sent"), ("review", "waits for your review"), ("failed", "did not get through"), ("unsure", "may have been sent"),
    ("filled", "dry run")])
def test_the_report_ends_in_words(tmp_path, status, words):
    report = started(tmp_path)
    report.finish(status)
    assert words in (report.folder / "report.md").read_text().split("## Result")[1].split("##")[0]
