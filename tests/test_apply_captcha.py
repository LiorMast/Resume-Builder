"""Captcha check boxes: found by their frames' addresses and clicked as a person would.

Offline, the widgets are stand-ins served at the real widgets' addresses; the `network` tests (run with
`pytest -m network`) load the real ones with their providers' always-pass test keys."""
import http.server
import threading

import pytest

pytest.importorskip("playwright.sync_api")

from backend.apply import browser, captcha, chrome  # noqa: E402

ANCHOR = "https://www.google.com/recaptcha/api2/anchor?ar=1&k=test&co=x&hl=en&size=normal&cb=1"
HCAPTCHA = "https://newassets.hcaptcha.com/captcha/v1/abc/static/hcaptcha.html#frame=checkbox&id=0&sitekey=test"
TURNSTILE = "https://challenges.cloudflare.com/cdn-cgi/challenge-platform/h/b/turnstile/if/ov2/av0/rcv0/0/x/normal"


@pytest.mark.parametrize("url, kind", [
    (ANCHOR, "recaptcha"),
    ("https://www.recaptcha.net/recaptcha/enterprise/anchor?ar=1&k=x&size=normal", "recaptcha"),
    ("https://www.google.com/recaptcha/api2/anchor?ar=1&k=x&size=invisible&cb=1", ""),  # the score badge: no box
    ("https://www.google.com/recaptcha/api2/bframe?k=x", ""),                          # the picture puzzle
    (HCAPTCHA, "hcaptcha"),
    ("https://newassets.hcaptcha.com/captcha/v1/abc/static/hcaptcha.html#frame=challenge&id=0", ""),
    (TURNSTILE, "turnstile"),
    ("https://jobs.example/?next=https://challenges.cloudflare.com/", ""),
    ("about:blank", ""),
])
def test_kind_of(url, kind):
    assert captcha.kind_of(url) == kind


# ---------------------------------------------------------------- stand-in widgets on real Chromium
def _box(on_click: str) -> str:
    return ('<body style="margin:0"><span id={id} role=checkbox aria-checked=false onclick="' + on_click + '" '
            'style="position:absolute;left:12px;top:24px;width:28px;height:28px;border:2px solid #999"></span></body>')


TICKS = "this.setAttribute('aria-checked', 'true')"
FRAMES = {
    ANCHOR: _box(TICKS).replace("{id}", "recaptcha-anchor"),
    HCAPTCHA.split("#")[0]: _box(TICKS).replace("{id}", "checkbox"),
    TURNSTILE: ('<body style="margin:0"><div onclick="parent.postMessage(\'solved\', \'*\')" '
                'style="position:absolute;left:14px;top:20px;width:28px;height:28px"></div></body>'),
}
HOST = {
    "recaptcha": f'<iframe src="{ANCHOR}" style="width:304px;height:78px;border:0"></iframe>',
    "hcaptcha": f'<iframe src="{HCAPTCHA}" style="width:303px;height:78px;border:0"></iframe>',
    # Turnstile keeps its frame in a closed shadow root and its answer in a field beside it
    "turnstile": ('<div class="cf-turnstile" id=ts><input type=hidden name=cf-turnstile-response></div><script>'
                  'document.getElementById("ts").attachShadow({mode: "closed"}).innerHTML = '
                  f'`<iframe src="{TURNSTILE}" style="width:300px;height:65px;border:0"></iframe><slot></slot>`;'
                  'addEventListener("message", (e) => { if (e.data === "solved") '
                  'document.querySelector("[name=cf-turnstile-response]").value = "token"; });</script>'),
}


@pytest.fixture(scope="module")
def chromium():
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


def _open(chromium, html: str, frames: dict[str, str]):
    page = chromium.new_page()

    def serve(route):
        url = route.request.url
        if url == "https://jobs.example/apply":
            return route.fulfill(content_type="text/html", body=f"<p>Apply</p>{html}")
        body = next((b for prefix, b in frames.items() if url.startswith(prefix)), None)
        return route.fulfill(content_type="text/html", body=body) if body else route.abort()

    page.route("**/*", serve)
    page.goto("https://jobs.example/apply")
    page.wait_for_load_state("load")
    return page


@pytest.mark.browser
@pytest.mark.parametrize("kind", ["recaptcha", "hcaptcha", "turnstile"])
def test_a_box_is_found_clicked_and_ticked(chromium, kind):
    page = _open(chromium, HOST[kind], FRAMES)
    try:
        assert [k for k, _ in captcha.pending(page)] == [kind]
        assert browser.detect_challenge(page) == "captcha"
        assert captcha.click_boxes(page) is True
        assert captcha.pending(page) == [] and browser.detect_challenge(page) == ""
    finally:
        page.close()


@pytest.mark.browser
def test_a_box_that_turns_into_a_puzzle_is_left_for_you(chromium, monkeypatch):
    monkeypatch.setattr(captcha, "SOLVE_WAIT", 1)
    page = _open(chromium, HOST["recaptcha"], {ANCHOR: _box("").replace("{id}", "recaptcha-anchor")})
    try:
        assert captcha.click_boxes(page) is False and browser.detect_challenge(page) == "captcha"
    finally:
        page.close()


@pytest.mark.browser
def test_a_box_parked_off_the_page_is_not_shown(chromium):
    # GotFriends keeps a send-CV drawer, reCAPTCHA and all, past the page's left edge until its tab is pressed
    drawer = '<div style="position:fixed;left:-460px;top:400px">' + HOST["recaptcha"] + "</div>"
    page = _open(chromium, drawer + '<div style="height:3000px"></div>', FRAMES)
    try:
        assert captcha.pending(page) == [] and browser.detect_challenge(page) == ""
    finally:
        page.close()


@pytest.mark.browser
def test_a_box_below_the_fold_is_still_shown(chromium):
    page = _open(chromium, '<div style="height:2000px"></div>' + HOST["recaptcha"], FRAMES)
    try:
        assert [k for k, _ in captcha.pending(page)] == ["recaptcha"]
    finally:
        page.close()


@pytest.mark.browser
def test_no_box_means_nothing_to_click(chromium):
    page = _open(chromium, '<div style="visibility:hidden">' + HOST["recaptcha"] + "</div>", FRAMES)
    try:
        assert captcha.pending(page) == [] and captcha.click_boxes(page) is False
    finally:
        page.close()


# ---------------------------------------------------------------- the real widgets (network)
REAL = {  # each provider's test key: a box that passes when clicked
    "recaptcha": '<script src="https://www.google.com/recaptcha/api.js" async defer></script>'
                 '<div class="g-recaptcha" data-sitekey="6LeIxAcTAAAAAJcZVRqyHh71UMIEGNQ_MXjiZKhI"></div>',
    "hcaptcha": '<script src="https://js.hcaptcha.com/1/api.js" async defer></script>'
                '<div class="h-captcha" data-sitekey="10000000-ffff-ffff-ffff-000000000001"></div>',
    "turnstile": '<script src="https://challenges.cloudflare.com/turnstile/v0/api.js" async defer></script>'
                 '<div class="cf-turnstile" data-sitekey="3x00000000000000000000FF"></div>',
}
ANSWER = {"recaptcha": "g-recaptcha-response", "hcaptcha": "h-captcha-response", "turnstile": "cf-turnstile-response"}


@pytest.mark.network
@pytest.mark.parametrize("kind", list(REAL))
def test_the_real_box_is_clicked_and_answered(kind, tmp_path, monkeypatch):
    try:
        chrome.executable()
    except chrome.StartFailed as e:
        pytest.skip(f"No Chrome or Chromium on this machine: {e}")
    (tmp_path / "index.html").write_text(f"<form>{REAL[kind]}</form>")
    handler = lambda *a: http.server.SimpleHTTPRequestHandler(*a, directory=str(tmp_path))  # noqa: E731
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    monkeypatch.setenv("APPLY_BROWSER_DIR", str(tmp_path / "profile"))
    shared = browser.Browser()
    try:
        page = shared.page(headed=browser.has_display())
        page.goto(f"http://127.0.0.1:{server.server_port}/")
        for _ in range(40):  # the widget's frame (Turnstile's is in a closed shadow root: only the frame list has it)
            if any(captcha.kind_of(f.url) == kind for f in page.frames):
                break
            page.wait_for_timeout(500)
        page.wait_for_timeout(3000)  # the widget draws its box
        assert [k for k, _ in captcha.pending(page)] == [kind]
        assert captcha.click_boxes(page) is True
        assert page.evaluate(f"() => document.querySelector('[name={ANSWER[kind]}]').value") != ""
    finally:
        shared.close()
        server.shutdown()
