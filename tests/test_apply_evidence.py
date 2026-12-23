"""Evidence of a failed run, read from real pages (skipped without Chromium)."""
import http.server
import threading
from pathlib import Path

import pytest

pytest.importorskip("playwright.sync_api")

from backend.apply import browser, evidence  # noqa: E402
from tests.test_apply_browser import chromium, page, playwright  # noqa: E402, F401  (the browser fixtures)

pytestmark = pytest.mark.browser
FIXTURES = Path(__file__).parent / "fixtures" / "apply"


@pytest.fixture
def oddco():
    """The odd form on a local server that keeps what was posted, refusing it while `refuse` is set."""
    got = {"posts": [], "refuse": ""}

    class Site(http.server.BaseHTTPRequestHandler):
        def reply(self, code, text):
            self.send_response(code)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Set-Cookie", "session=cookie-secret")
            self.end_headers()
            self.wfile.write(text.encode())

        def do_GET(self):
            found = self.path.startswith("/job")
            self.reply(200 if found else 404, (FIXTURES / "odd_form.html").read_text() if found else "gone")

        def do_POST(self):
            got["posts"].append(self.rfile.read(int(self.headers["Content-Length"])).decode())
            self.reply(422 if got["refuse"] else 200, got["refuse"] or "ok")

        def log_message(self, *args):
            pass

    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Site)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    got["url"] = f"http://127.0.0.1:{server.server_port}/job"
    yield got
    server.shutdown()


def test_values_are_what_the_form_holds(page):  # noqa: F811
    page.goto((FIXTURES / "generic_form.html").as_uri())
    page.fill("#first_name", "Dana")
    page.select_option("#years", "3-5")
    page.check("input[name=authorized][value=yes]")
    browser.read_form(page.main_frame)  # tags each control with its question
    held = {v["qid"]: v for v in browser.read_values(page.main_frame)}
    assert held["first_name"]["value"] == "Dana" and held["first_name"]["label"] == "First name *"
    assert held["years"]["value"] == "3-5" and held["authorized"]["value"] == "Yes"
    assert "email" not in held and not held["authorized"]["ticked"]  # empty; a radio button's value is its option


def test_values_name_a_ticked_box_and_leave_passwords_out(page):  # noqa: F811
    page.set_content('<label><input type=checkbox checked> I agree</label><input type=password value=hunter2>'
                     '<button aria-pressed=true>Yes</button><button aria-pressed=false>No</button>')
    held = browser.read_values(page.main_frame)
    assert [(v["label"], v["value"], v["ticked"]) for v in held] == [("I agree", "Yes", True), ("Yes", "Yes", True)]


def test_evidence_shows_the_page_its_console_and_what_was_sent(page, oddco):  # noqa: F811
    oddco["refuse"] = "Phone is missing"
    watcher = evidence.Watcher(page)
    page.goto(oddco["url"])
    page.fill("#first_name", "Dana")
    page.click("#go")
    page.wait_for_selector("[role=alert]")
    seen = evidence.capture(page, page.main_frame, watcher)
    assert (seen.title, seen.url) == ("Join Oddco", oddco["url"]) and seen.chrome
    assert seen.form_shot.startswith(b"\x89PNG") and seen.window_shot.startswith(b"\x89PNG")
    assert "Launch my candidacy" in seen.html["form"] and "Shadow note" in seen.html["form"]
    assert {"qid": "", "label": "First name *", "value": "Dana", "ticked": False} in seen.values
    assert seen.errors == ["Phone is missing"]
    assert any("form widget loaded late" in line for line in seen.console)
    [post] = [n for n in seen.network if n["method"] == "POST"]
    assert (post["status"], post["reply"]) == (422, "Phone is missing") and "first_name=Dana" in post["sent"]


def test_evidence_never_holds_passwords_or_cookies(page, oddco):  # noqa: F811
    watcher = evidence.Watcher(page)
    page.goto(oddco["url"])
    page.evaluate("fetch('/login', {method: 'POST', body: 'user=dana&password=hunter2'})")
    page.wait_for_timeout(300)
    seen = repr(evidence.capture(page, page.main_frame, watcher))
    assert "hunter2" not in seen and "cookie-secret" not in seen and "/login" in seen


def test_evidence_survives_a_page_that_is_gone(chromium):  # noqa: F811
    tab = chromium.new_page()
    watcher = evidence.Watcher(tab)
    frame = tab.main_frame
    tab.close()
    seen = evidence.capture(tab, frame, watcher)
    assert (seen.form_shot, seen.html, seen.values) == (None, {}, [])
