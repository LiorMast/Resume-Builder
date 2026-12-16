"""The app's Chrome: started without automation switches, Playwright attached over its DevTools port."""
import http.server
import os
import shutil
import threading
import time
from pathlib import Path
from types import SimpleNamespace

import pytest

from backend.apply import browser, chrome


@pytest.fixture
def google_chrome(monkeypatch):
    monkeypatch.setattr(chrome, "executable", lambda: ("/opt/google/chrome/chrome", "chrome"))
    monkeypatch.setattr(chrome, "user_agent", lambda path: "Mozilla/5.0 Chrome/150.0.0.0")


def test_a_shown_chrome_has_no_automation_switches(google_chrome):
    argv = chrome.command(Path("/p"), headed=True, debug=True, url="https://example.com")
    assert argv[0] == "/opt/google/chrome/chrome" and argv[-1] == "https://example.com"
    assert "--user-data-dir=/p" in argv and "--remote-debugging-port=0" in argv
    assert "--password-store=basic" in argv  # how Playwright opened the profile: its sign-ins stay readable
    assert not [a for a in argv if a.startswith(("--enable-automation", "--headless", "--no-sandbox", "--user-agent"))]


def test_a_hidden_chrome_on_a_screen_of_its_own_is_chrome_as_shown(google_chrome):
    argv = chrome.command(Path("/p"), headed=False, debug=True, display=":7")
    assert not [a for a in argv if a.startswith(("--headless", "--user-agent", "--screen-info"))]
    assert {"--ozone-platform=x11", "--window-position=0,0", "--window-size=1366,768"} <= set(argv)
    assert "--use-angle=vulkan" in argv  # WebGL on the graphics card: Chrome leaves it off on Xvfb


def test_without_xvfb_there_is_no_screen_of_its_own(monkeypatch):
    monkeypatch.setattr(chrome.shutil, "which", lambda name: None)
    assert chrome._screen() is None


def test_a_headless_chrome_says_it_is_chrome(google_chrome):
    argv = chrome.command(Path("/p"), headed=False, debug=False)
    assert "--headless=new" in argv and "--user-agent=Mozilla/5.0 Chrome/150.0.0.0" in argv
    assert "--window-size=1366,768" in argv and "--screen-info={1366x768}" in argv  # a screen the window fits on
    assert "--use-angle=gl-egl" in argv  # WebGL on the real graphics card, as a shown Chrome has
    assert "--remote-debugging-port=0" not in argv and argv[-1] == "about:blank"


def test_playwrights_chromium_runs_without_the_sandbox(monkeypatch):
    """Ubuntu's AppArmor lets only Google Chrome make its sandbox; Playwright passes --no-sandbox for its own build."""
    monkeypatch.setattr(chrome, "executable", lambda: ("/cache/chromium/chrome", ""))
    assert "--no-sandbox" in chrome.command(Path("/p"), headed=True, debug=True)


def test_user_agent_is_chromes_own_without_headless(monkeypatch):
    out = SimpleNamespace(stdout="Google Chrome for Testing 159.0.8154.6\n")
    monkeypatch.setattr(chrome.subprocess, "run", lambda *a, **k: out)
    assert chrome.user_agent("/test/ua/chrome") == ("Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
                                                    "(KHTML, like Gecko) Chrome/159.0.0.0 Safari/537.36")


# ---------------------------------------------------------------- on a real Chrome
@pytest.fixture
def site(tmp_path):
    """A local page (127.0.0.1 counts as a secure origin, as a real site would be)."""
    (tmp_path / "index.html").write_text("<p>hello</p>")
    handler = lambda *a: http.server.SimpleHTTPRequestHandler(*a, directory=str(tmp_path))  # noqa: E731
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{server.server_port}/"
    server.shutdown()


@pytest.mark.browser
def test_the_browser_looks_like_a_person_s(tmp_path, monkeypatch, site):
    try:
        chrome.executable()
    except chrome.StartFailed as e:
        pytest.skip(f"No Chrome or Chromium on this machine: {e}")
    monkeypatch.setenv("APPLY_BROWSER_DIR", str(tmp_path / "profile"))
    shared = browser.Browser()
    try:
        page = shared.page(headed=False)
        page.goto(site)
        seen = page.evaluate("() => ({webdriver: navigator.webdriver, ua: navigator.userAgent, "
                             "chrome: typeof window.chrome, fits: screen.width >= outerWidth && "
                             "screen.height >= outerHeight})")
        process = shared._chrome
    finally:
        shared.close()
    assert seen["webdriver"] is False and "Headless" not in seen["ua"] and seen["chrome"] == "object"
    assert seen["fits"]  # headless Chrome's own screen (800×600) is smaller than its window
    assert process.poll() is not None  # closing the app's browser ends Chrome
    os.close(browser.lock_profile(tmp_path / "profile"))  # and lets go of the profile


@pytest.mark.browser
def test_a_chrome_you_closed_is_started_again(tmp_path, monkeypatch, site):
    try:
        chrome.executable()
    except chrome.StartFailed as e:
        pytest.skip(f"No Chrome or Chromium on this machine: {e}")
    monkeypatch.setenv("APPLY_BROWSER_DIR", str(tmp_path / "profile"))
    shared = browser.Browser()
    try:
        shared.page(headed=False)
        first = shared._chrome
        first.terminate()  # as closing its window would
        first.wait(10)
        page = shared.page(headed=False)
        page.goto(site)
        assert shared._chrome is not first and page.inner_text("p") == "hello"
    finally:
        shared.close()


@pytest.mark.browser
def test_a_hidden_chrome_runs_on_an_invisible_screen_that_ends_with_it(tmp_path, monkeypatch, site):
    if not shutil.which("Xvfb"):
        pytest.skip("Xvfb is not installed")
    try:
        chrome.executable()
    except chrome.StartFailed as e:
        pytest.skip(f"No Chrome or Chromium on this machine: {e}")
    monkeypatch.setenv("APPLY_BROWSER_DIR", str(tmp_path / "profile"))
    shared = browser.Browser()
    try:
        page = shared.page(headed=False)
        page.goto(site)
        seen = page.evaluate("""async () => ({ua: navigator.userAgent, fits: screen.width >= outerWidth,
            full: (await navigator.userAgentData.getHighEntropyValues(["fullVersionList"])).fullVersionList.length})""")
        environ = Path(f"/proc/{shared._chrome.pid}/environ").read_bytes().split(b"\0")
        display = next(v for v in environ if v.startswith(b"DISPLAY=")).decode().split("=", 1)[1]
    finally:
        shared.close()
    assert "Headless" not in seen["ua"] and seen["full"] > 0 and seen["fits"]  # nothing headless to cover up
    socket = Path(f"/tmp/.X11-unix/X{display.lstrip(':')}")
    for _ in range(50):  # Xvfb ends by itself once Chrome lets go of it
        if not socket.exists():
            break
        time.sleep(0.1)
    assert not socket.exists()
