"""Signing in with the password Chrome saved for a site: real Chrome, a made-up account, a site on this computer."""
import http.server
import threading
from urllib.parse import parse_qs

import pytest

pytest.importorskip("playwright.sync_api")

import humanbrowser  # noqa: E402
from backend.apply import driver, evidence, signin, sites  # noqa: E402

pytestmark = pytest.mark.browser
USER, PASSWORD = "dana@example.com", "made-up-Pa55"
FIELDS = "<label>Email <input name=user></label><label>Password <input name=pw type=password></label>"
PAGES = {
    "/plain": f"<form method=post action=/in>{FIELDS}<button>Log in</button></form>",
    # as on Workday: drawn late, the button hidden from readers under a layer that takes the click
    "/covered": f"""<body><button onclick="document.title = 'wrong button'">Sign In</button><div id=app></div><script>setTimeout(() => {{
        app.innerHTML = `<form method=post action=/in>{FIELDS}<div style="position:relative;width:90px;height:30px">
        <button id=real aria-hidden=true tabindex=-2 style="width:90px;height:30px">Sign In</button>
        <div role=button aria-label="Sign In" onclick="real.click()" style="position:absolute;inset:0"></div></div></form>`}}, 700)</script>""",
    "/greyed": f"""<form method=post action=/in>{FIELDS}<button id=go disabled>התחברות</button></form><script>
        document.forms[0].addEventListener("input", () => {{ go.disabled = !(document.forms[0].pw.value); }})</script>""",
    "/refuses": f"<form method=post action=/no>{FIELDS}<button>Sign in</button></form>",
    "/create": f"<form method=post action=/in>{FIELDS}<label>Again <input name=pw2 type=password></label>"
               "<button>Create account and sign in</button></form>",
    "/apply": f"<form method=post action=/in>{FIELDS}<textarea name=why></textarea><button>Submit application</button></form>",
}


@pytest.fixture(scope="module")
def site():
    """The pages above, and what was posted: {"port", "posted": [(path, user, password)]}."""
    posted = []

    class Handler(http.server.BaseHTTPRequestHandler):
        def _page(self, body):
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.end_headers()
            self.wfile.write(body.encode())

        def do_GET(self):
            self._page(PAGES.get(self.path, ""))

        def do_POST(self):
            sent = parse_qs(self.rfile.read(int(self.headers["Content-Length"])).decode())
            posted.append((self.path, sent.get("user", [""])[0], sent.get("pw", [""])[0]))
            self._page("<h1>Your application</h1>" if self.path == "/in" else "Wrong password." + PAGES["/refuses"])

        def log_message(self, *args):
            pass
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield {"port": server.server_port, "posted": posted}
    server.shutdown()


@pytest.fixture(scope="module")
def chrome(site, tmp_path_factory):
    """Chrome on a profile of its own, with the made-up account saved for 127.0.0.1."""
    try:
        session = humanbrowser.launch(tmp_path_factory.mktemp("profile"), headed=False)
    except humanbrowser.StartFailed as e:
        pytest.skip(f"Chrome is not available: {e}")
    try:
        page = session.new_page()
        page.goto("chrome://password-manager/passwords")
        page.locator("#addPasswordButton").click()
        dialog = page.locator("add-password-dialog")
        for box, value in (("website", f"http://127.0.0.1:{site['port']}/plain"), ("username", USER), ("password", PASSWORD)):
            dialog.locator(f"#{box}Input input").fill(value)
        dialog.locator("#addButton").click()
        page.get_by_text("127.0.0.1").first.wait_for()
        page.close()
        yield session
    finally:
        session.close()


@pytest.fixture
def tab(chrome, site):
    site["posted"].clear()
    page = chrome.new_page()
    yield page
    page.close()


def at(site, path, host="127.0.0.1"):
    return f"http://{host}:{site['port']}{path}"


@pytest.mark.parametrize("path", ["/plain", "/covered", "/greyed"])
def test_the_saved_password_signs_in(tab, site, path):
    tab.goto(at(site, path))
    assert signin.sign_in(tab) == "signed in"
    assert site["posted"] == [("/in", USER, PASSWORD)] and "Your application" in tab.content()


def test_a_password_the_site_refuses_is_sent_once(tab, site, monkeypatch):
    monkeypatch.setattr(signin, "RESULT_WAIT_MS", 2500)
    tab.goto(at(site, "/refuses"))
    assert signin.sign_in(tab) == "refused" and len(site["posted"]) == 1  # more could lock the account


@pytest.mark.parametrize("path, host", [("/plain", "localhost"), ("/create", "127.0.0.1"), ("/apply", "127.0.0.1")])
def test_nothing_is_pressed_without_a_saved_password_or_a_sign_in_form(tab, site, monkeypatch, path, host):
    """localhost is another site to Chrome; the others make an account, or send an application."""
    monkeypatch.setattr(signin, "FILL_WAIT_MS", 2000)
    tab.goto(at(site, path, host))
    assert signin.sign_in(tab) == "" and site["posted"] == []


def test_a_report_never_holds_what_signing_in_sent(tab, site):
    watcher = evidence.Watcher(tab)
    tab.goto(at(site, "/plain"))
    session = driver.PlaywrightSession.__new__(driver.PlaywrightSession)  # past opening a form, which this page isn't
    session.page, session.watcher, session.recipe = tab, watcher, sites.GENERIC
    assert session.sign_in() == "signed in" and len(site["posted"]) == 1
    assert watcher.network() == []
    tab.evaluate("fetch('/later', {method: 'POST', body: 'user=x'})")
    tab.wait_for_timeout(300)
    assert [r["url"] for r in watcher.network()] == [at(site, "/later")]  # and it listens again
