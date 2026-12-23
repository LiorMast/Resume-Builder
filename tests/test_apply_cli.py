"""flask apply-dry-run: fill a job's form in the foreground and print what was filled (scripted browser)."""
import shutil

import pytest

from backend import store
from backend.apply import files, runner, worker
from tests.fake_browser import FakeDriver, FakeSession
from tests.test_api import client  # noqa: F401  (the app with a profile and library)

pytestmark = pytest.mark.usefixtures("db")


def test_apply_dry_run_prints_answers_and_saves_a_screenshot(client, tmp_path, monkeypatch):  # noqa: F811
    monkeypatch.setattr(files, "to_pdf", lambda resume: b"%PDF")
    session = FakeSession([{"id": "first_name", "label": "First Name", "kind": "text", "required": True,
                            "options": [], "name": "first_name", "accept": "", "locator": "#first_name"}])
    monkeypatch.setattr(worker, "context", lambda: runner.Context(
        driver=FakeDriver([session]), client=lambda: None, wait=lambda *a: None, folder=tmp_path / "scratch"))
    (tmp_path / "scratch").mkdir()
    job_id = store.create_job(title="Backend Dev", company="Acme", posting="Python and Kubernetes.",
                              apply_url="https://jobs.example.com/apply/1")
    result = client.application.test_cli_runner().invoke(args=["apply-dry-run", str(job_id)])
    assert result.exit_code == 0, result.output
    assert "filled" in result.output and "First Name [text, required] = 'Test' (profile, known)" in result.output
    shot = result.output.split("Screenshot: ")[1].strip()
    assert open(shot, "rb").read().startswith(b"\x89PNG") and not session.submitted
    app = store.list_applications()[0]
    assert (app["status"], app["dry_run"]) == ("filled", True) and not (tmp_path / "scratch").exists()
    shutil.os.remove(shot)


def test_a_failed_dry_run_says_why_and_where_the_report_is(client, tmp_path, monkeypatch):  # noqa: F811
    def fails(app_id):
        store.update_application(app_id, status="failed", error="No form was found.",
                                 diagnosis={"cause": "The job is closed.", "note": "", "folder": "/reports/app1"})
    monkeypatch.setattr(worker, "run_in_foreground", fails)
    job_id = store.create_job(title="Backend Dev", company="Acme", posting="Python and Kubernetes.",
                              apply_url="https://jobs.example.com/apply/1")
    output = client.application.test_cli_runner().invoke(args=["apply-dry-run", str(job_id)]).output
    assert "Diagnosis: The job is closed." in output and "Report: /reports/app1" in output
