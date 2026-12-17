"""Recorded macros: reading Playwright's recorder output (never running it), binding values to the field bank, the
recipe routes, and replaying steps in a real browser."""
import sys
import time
from pathlib import Path

import pytest

from backend import store
from backend.apply import recorder
from backend.apply.recorder import PASSWORD_WARNING, bind_values, parse_codegen
from humanbrowser.chrome import Found
from tests.test_api import _job, client  # noqa: F401  (the app with a profile, parts and keywords)

FIXTURES = Path(__file__).parent / "fixtures" / "apply"
SAMPLE = (FIXTURES / "codegen_sample.py").read_text()


def _step(action, target=(), value="", page="page", frames=()):
    return {"action": action, "page": page, "frames": list(frames), "target": list(target), "value": value}


def _role(role, name="", **more):
    part = {"by": "role", "value": role}
    if name:
        part["name"] = name
    return {**part, **more}


STEPS = [
    _step("goto", value="https://jobs.example.co.il/job/1234"),
    _step("click", [_role("button", "שלח קורות חיים")]),
    _step("click", [{"by": "label", "value": "Email"}]),
    _step("fill", [{"by": "label", "value": "Email"}], "dana@example.com"),
    _step("fill", [{"by": "placeholder", "value": "Phone"}], " 050-1234567 "),
    _step("fill", [{"by": "label", "value": "Password"}], "hunter2"),
    _step("fill", [{"by": "text", "value": "How did you hear about us"}], "A friend"),
    _step("upload", [{"by": "css", "value": 'input[type="file"]'}], "CV.pdf"),
    _step("fill", [{"by": "label", "value": "City"}], "Haifa", frames=["#apply-frame"]),
    _step("fill", [{"by": "css", "value": "div", "has_text_re": "^Notice period$"}, _role("textbox", nth=1)], "30 days"),
    _step("select", [_role("combobox", "Country")], "Israel"),
    _step("check", [_role("checkbox", "I agree", exact=True)]),
    _step("popup", value="page1"),
    _step("click", [_role("link", "Terms")]),
    _step("click", [_role("button", "Accept", nth=0)], page="page1"),
    _step("wait", [{"by": "text", "value": "Accepted"}], page="page1"),
    _step("click", [_role("button", "Send")]),
]
SAVED = STEPS[:5] + STEPS[6:]  # what the review screen saves: the password step left out


def test_parse_steps_and_frames_and_popup():
    steps, _ = parse_codegen(SAMPLE)
    assert steps == STEPS


def test_unsupported_lines_are_reported():
    _, unsupported = parse_codegen(SAMPLE)
    assert any("evaluate" in line for line in unsupported)
    assert any("os.system" in line for line in unsupported)
    assert any(line == "import os" for line in unsupported)
    assert not any("close()" in line or "launch" in line or "new_page" in line or "run(" in line for line in unsupported)


def test_parse_never_executes():
    Path("/tmp/rb-pwned").unlink(missing_ok=True)
    parse_codegen(SAMPLE)
    assert not Path("/tmp/rb-pwned").exists()


def test_parse_reports_a_syntax_error_without_steps():
    steps, unsupported = parse_codegen("page.goto(")
    assert steps == [] and unsupported and "read" in unsupported[0]


def _field(key, value="", source="own"):
    return {"key": key, "label": key.replace("_", " ").capitalize(), "aliases": [], "kind": "text", "value": value,
            "source": source, "sensitive": False, "confirmed": True, "questions": []}


def test_bind_values_placeholders_and_password_warning():
    fields = [_field("email", source="profile:basics.email"), _field("phone", source="profile:basics.phone"),
              _field("city", "Haifa"), _field("country", "Israel"), _field("notice_period"),
              _field("resume")]
    profile = {"basics": {"email": "dana@example.com", "phone": "050-1234567"}}
    steps, literals, warnings = bind_values(STEPS, fields, profile)
    assert len(steps) == len(STEPS) - 1 and not any(s["value"] == "hunter2" for s in steps)
    assert warnings == [PASSWORD_WARNING]
    values = [s["value"] for s in steps]
    assert values[3:9] == ["{{email}}", "{{phone}}", "A friend", "{{resume}}", "{{city}}", "30 days"]
    assert values[9] == "{{country}}"
    assert literals == [{"step": 5, "value": "A friend"}, {"step": 8, "value": "30 days"}]
    assert STEPS[3]["value"] == "dana@example.com"  # the input is left as it was


def test_clean_steps_refuses_what_it_cannot_replay():
    assert recorder.clean_steps(SAVED) == SAVED
    for bad in ([{**STEPS[1], "action": "evaluate"}], [{**STEPS[1], "target": [{"by": "xpath", "value": "//a"}]}],
                [{**STEPS[0], "value": "javascript:alert(1)"}], [{**STEPS[1], "page": "page.context"}],
                [{**STEPS[1], "target": []}], "steps", [{**STEPS[9], "target": [{"by": "css", "value": "div",
                                                                                "has_text_re": "("}]}]):
        with pytest.raises(ValueError):
            recorder.clean_steps(bad)


# ---------------------------------------------------------------- routes (needs Postgres)
@pytest.mark.usefixtures("db")
def test_recipe_routes(client, monkeypatch):  # noqa: F811
    entry = {"name": "Example jobs", "pattern": "jobs.example.co.il/*", "steps": SAVED, "submit_step": 15}
    r = client.post("/api/recipes", json=entry)
    assert r.status_code == 201, r.json
    assert r.json["key"] == "recorded:example_jobs"

    listed = client.get("/api/recipes").json
    assert {"key": "greenhouse", "name": "Greenhouse", "trusted": False} in listed["builtin"]
    [saved] = listed["recorded"]
    assert (saved["key"], saved["pattern"], saved["submit_step"], saved["trusted"]) == (
        "recorded:example_jobs", "jobs.example.co.il/*", 15, False)
    assert saved["steps"] == SAVED

    for bad in ({**entry, "name": "  "}, {**entry, "pattern": ""}, {**entry, "submit_step": 99},
                {**entry, "submit_step": 0}, {**entry, "steps": [{"action": "evaluate"}]}):
        assert client.post("/api/recipes", json=bad).status_code == 400

    job_id = _job(client)["job"]["id"]
    r = client.post("/api/recipes/recorded:example_jobs/test", json={"job_id": job_id})
    assert r.status_code == 201, r.json
    assert (r.json["recipe"], r.json["dry_run"], r.json["status"]) == ("recorded:example_jobs", True, "queued")
    assert client.post("/api/recipes/recorded:nope/test", json={"job_id": job_id}).status_code == 404
    assert client.post("/api/recipes/recorded:example_jobs/test", json={"job_id": 999999}).status_code == 404

    assert client.delete("/api/recipes/greenhouse").status_code == 400
    assert client.delete("/api/recipes/recorded:example_jobs").status_code == 200
    assert client.get("/api/recipes").json["recorded"] == []
    assert client.delete("/api/recipes/recorded:example_jobs").status_code == 404

    monkeypatch.delenv("DISPLAY", raising=False)
    monkeypatch.delenv("WAYLAND_DISPLAY", raising=False)
    for path in ("/api/recipes/record", "/api/recipes/sign-in"):
        r = client.post(path, json={"url": "https://jobs.example.co.il/"})
        assert r.status_code == 409 and "desktop" in r.json["error"]
    assert client.post("/api/recipes/record", json={"url": "file:///etc/passwd"}).status_code == 400
    assert client.get("/api/recipes/record/nope").status_code == 404


def test_recording_reads_the_file_and_deletes_it(monkeypatch, tmp_path):
    """The recorder's exit is handled without a real browser: the codegen command is replaced by one that writes the
    sample, and the finished recording holds its steps; the temp folder is gone."""
    monkeypatch.setenv("DISPLAY", ":0")
    monkeypatch.setattr(recorder.browser, "profile_dir", lambda: tmp_path)
    monkeypatch.setattr(recorder, "bank_and_profile", lambda: ([_field("city", "Haifa")], {}))
    folders = []

    def fake_command(kind, url, out):
        folders.append(out.parent)
        return [sys.executable, "-c", f"import pathlib; pathlib.Path({str(out)!r}).write_text({SAMPLE!r})"]

    monkeypatch.setattr(recorder, "_command", fake_command)
    rec_id = recorder.start_recording("https://jobs.example.co.il/job/1234")
    deadline = time.monotonic() + 20
    while recorder.recording(rec_id)["status"] == "recording" and time.monotonic() < deadline:
        time.sleep(0.1)
    got = recorder.recording(rec_id)
    assert got["status"] == "done", got
    assert got["steps"][7]["value"] == "{{city}}" and got["warnings"] == [PASSWORD_WARNING]
    assert got["url"] == "https://jobs.example.co.il/job/1234"
    assert any("evaluate" in u for u in got["unsupported"])
    assert not folders[0].exists()


@pytest.mark.parametrize("channel", ["chrome", ""])
def test_the_windows_use_the_apps_browser(monkeypatch, tmp_path, channel):
    """Sign in opens the app's Chrome as a person would (no automation switches); the recorder runs on that browser."""
    monkeypatch.setattr(recorder.browser, "profile_dir", lambda: tmp_path)
    monkeypatch.setattr(recorder.chrome, "find", lambda *a, **k: Found("/opt/google/chrome/chrome", channel))
    sign_in = recorder._command("open", "https://accounts.google.com", None)
    assert sign_in[0] == "/opt/google/chrome/chrome" and sign_in[-1] == "https://accounts.google.com"
    assert f"--user-data-dir={tmp_path}" in sign_in and "--remote-debugging-port=0" not in sign_in
    assert not [a for a in sign_in if a.startswith(("--enable-automation", "--headless"))]
    record = recorder._command("codegen", "https://jobs.example", tmp_path / "out.py")
    assert record[1:4] == ["-m", "playwright", "codegen"]
    assert (["--channel", "chrome"] == record[record.index("--channel"):][:2]) if channel else "--channel" not in record


# ---------------------------------------------------------------- replay (real Chromium)
@pytest.fixture(scope="module")
def chromium():
    pytest.importorskip("playwright.sync_api")
    from playwright.sync_api import sync_playwright
    pw = sync_playwright().start()
    try:
        instance = pw.chromium.launch(headless=True)
    except Exception as e:  # Chromium not downloaded on this machine
        pw.stop()
        pytest.skip(f"Chromium is not available: {e}")
    yield instance
    instance.close()
    pw.stop()


@pytest.mark.browser
def test_run_steps_on_fixture(chromium, tmp_path):
    page = chromium.new_page()
    resume = tmp_path / "Dana_CV.pdf"
    resume.write_bytes(b"%PDF-1.4\n")
    steps = [
        _step("goto", value=(FIXTURES / "generic_apply.html").as_uri()),
        _step("click", [_role("button", "Apply now")]),
        _step("fill", [{"by": "label", "value": "First name"}], "{{first_name}}"),
        _step("fill", [{"by": "label", "value": "Email"}], "{{email}}"),
        _step("upload", [{"by": "label", "value": "Resume"}], "{{resume}}"),
        _step("click", [_role("button", "Submit application")]),
        _step("wait", [{"by": "text", "value": "Thank you for applying"}]),
    ]
    values = {"first_name": "Dana", "email": "dana@example.com"}
    files = {"{{resume}}": resume}
    assert recorder.run_steps(page, steps, values, files, stop=5) is page
    form = page.evaluate("() => [...new FormData(document.forms.apply)].map(([k, v]) => [k, v.name ?? v])")
    assert ["first_name", "Dana"] in form and ["email", "dana@example.com"] in form and ["resume", "Dana_CV.pdf"] in form
    recorder.run_steps(page, steps, values, files, start=5)
    assert "Thank you for applying" in page.inner_text("body")

    with pytest.raises(recorder.FillError, match="phone"):
        recorder.run_steps(page, [_step("fill", [{"by": "label", "value": "Phone"}], "{{phone}}")], values, files)
    page.close()


@pytest.mark.browser
def test_run_steps_follows_a_popup(chromium):
    context = chromium.new_context()
    pages = {"https://example.test/": '<a href="/terms" target="_blank">Terms</a>',
             "https://example.test/terms": '<button onclick="this.textContent=\'Accepted\'">Accept</button>'}
    context.route("https://example.test/**", lambda route: route.fulfill(
        body=pages[route.request.url], content_type="text/html"))
    page = context.new_page()
    steps = [_step("goto", value="https://example.test/"), _step("popup", value="page1"),
             _step("click", [_role("link", "Terms")]), _step("click", [_role("button", "Accept")], page="page1"),
             _step("wait", [{"by": "text", "value": "Accepted"}], page="page1")]
    last = recorder.run_steps(page, steps, {}, {})
    assert last is not page and last.url == "https://example.test/terms"
    assert last.get_by_role("button").inner_text() == "Accepted"
    context.close()


PASSWORD_TARGETS = ([{"by": "css", "value": 'input[name="pass"]'}], [_role("textbox", "Pwd")],
                    [{"by": "css", "value": "#user_passwd"}], [{"by": "css", "value": 'input[type="password"]'}],
                    [{"by": "label", "value": "סיסמתך"}])


def test_password_fills_under_other_names_are_dropped():
    passport = _step("fill", [{"by": "label", "value": "Passport number"}], "12345678")
    steps, _, warnings = bind_values([_step("fill", t, "hunter2") for t in PASSWORD_TARGETS] + [passport], [], {})
    assert steps == [passport] and warnings == [PASSWORD_WARNING]


def test_clean_steps_refuses_a_password_fill():
    for target in PASSWORD_TARGETS:
        with pytest.raises(ValueError, match="password"):
            recorder.clean_steps([_step("fill", target, "hunter2")])
