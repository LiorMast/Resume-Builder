"""The app's Chrome, started as an ordinary program: none of the switches automation tools add (--enable-automation
and the rest), so sites' bot checks see a normal browser. Playwright attaches to it over its DevTools port, the way
SeleniumBase's stealthy Playwright mode does. The sign-in window is the same Chrome without the port.

Hidden, Chrome runs as when shown, on an invisible screen of its own (Xvfb), so there is nothing headless to give it
away. Without Xvfb it runs headless, with what headless gives away covered up.
"""
from __future__ import annotations

import functools
import os
import re
import select
import shutil
import subprocess
import sys
import time
from pathlib import Path

GOOGLE_CHROME = Path("/opt/google/chrome/chrome")  # where its package (and Playwright's "chrome" channel) puts it
START_WAIT = 15        # seconds Chrome may take to open its DevTools port
STOP_WAIT = 10         # seconds Chrome may take to save and quit
PORT_FILE = "DevToolsActivePort"
LOG_FILE = "chrome.log"
IN_USE = "existing browser session"  # what Chrome prints when another Chrome already has the profile open
WIDTH, HEIGHT = 1366, 768  # the hidden window, and the screen it says it is on

_screens: dict[subprocess.Popen, subprocess.Popen] = {}  # a hidden Chrome → the invisible screen it runs on


class StartFailed(Exception):
    """Chrome could not be found or stopped before it was ready; the message says why."""


@functools.cache
def executable() -> tuple[str, str]:
    """Google Chrome when it's installed, else Playwright's Chromium; and the channel Playwright's tools call it by.
    Playwright is asked in a child process, so it can't clash with a Playwright already running in this thread."""
    if GOOGLE_CHROME.exists():
        return str(GOOGLE_CHROME), "chrome"
    ask = "from playwright.sync_api import sync_playwright as s; p = s().start(); print(p.chromium.executable_path); p.stop()"
    found = subprocess.run([sys.executable, "-c", ask], capture_output=True, text=True, timeout=60).stdout.strip()
    if not found or not Path(found).exists():
        raise StartFailed("No browser: install Google Chrome with `.venv/bin/playwright install chrome`.")
    return found, ""


@functools.cache
def user_agent(path: str) -> str:
    """What this Chrome calls itself when shown. Hidden it says "HeadlessChrome", the first thing bot checks look at."""
    version = subprocess.run([path, "--version"], capture_output=True, text=True, timeout=30).stdout
    found = re.search(r"(\d+)\.\d+\.\d+\.\d+", version)
    if found is None:
        raise StartFailed(f"Could not read the browser's version from “{version.strip()}”.")
    return (f"Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) "
            f"Chrome/{found.group(1)}.0.0.0 Safari/537.36")


def command(profile: Path, *, headed: bool, debug: bool, url: str = "about:blank",
            display: str | None = None) -> list[str]:
    """The command line for Chrome on `profile`; `debug` opens the DevTools port Playwright attaches to, and `display`
    is the invisible screen a hidden Chrome runs on (headless without one)."""
    path, channel = executable()
    argv = [path, f"--user-data-dir={profile}", "--no-first-run", "--no-default-browser-check",
            "--password-store=basic",  # how Playwright opened this profile: keeps its saved sign-ins readable
            "--disable-blink-features=AutomationControlled"]  # navigator.webdriver stays false, hidden too
    if not channel:
        argv.append("--no-sandbox")  # Ubuntu's AppArmor lets only Google Chrome sandbox itself; Playwright does this
    if debug:
        argv.append("--remote-debugging-port=0")  # any free port; Chrome writes it to DevToolsActivePort
    if display:  # hidden on a screen of its own: Chrome as when shown, where nobody sees it
        argv += ["--ozone-platform=x11", "--window-position=0,0", f"--window-size={WIDTH},{HEIGHT}",
                 "--use-angle=vulkan"]  # WebGL on the graphics card: Chrome leaves it off on Xvfb
    elif not headed:  # headless Chrome tells on itself unless told otherwise:
        argv += ["--headless=new", f"--user-agent={user_agent(path)}",  # its own says HeadlessChrome
                 f"--window-size={WIDTH},{HEIGHT}", f"--screen-info={{{WIDTH}x{HEIGHT}}}",  # an 800×600 screen
                 "--use-angle=gl-egl"]  # no WebGL; this draws it on the graphics card, as a shown Chrome does
    return [*argv, url]


def _screen() -> tuple[subprocess.Popen, str] | None:
    """An invisible X screen (Xvfb) the hidden window's size, and its display name. None without Xvfb, or when it
    won't start. It ends by itself once Chrome, its only client, lets go of it (-terminate)."""
    if not shutil.which("Xvfb"):
        return None
    read, write = os.pipe()
    try:  # -displayfd: Xvfb picks a free display and writes its number once it is ready for Chrome
        proc = subprocess.Popen(["Xvfb", "-displayfd", str(write), "-screen", "0", f"{WIDTH}x{HEIGHT}x24",
                                 "-nolisten", "tcp", "-terminate"], pass_fds=(write,),
                                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    finally:
        os.close(write)
    said, deadline = b"", time.monotonic() + START_WAIT
    try:  # up to the newline, which may come in a write of its own: closing before it is fatal to Xvfb
        while not said.endswith(b"\n") and select.select([read], [], [], max(0.0, deadline - time.monotonic()))[0]:
            if not (part := os.read(read, 16)):
                break  # Xvfb ended
            said += part
    finally:
        os.close(read)
    number = said.decode().strip()
    if not said.endswith(b"\n") or not number.isdigit():
        stop(proc)
        return None
    return proc, f":{number}"


def launch(profile: Path, *, headed: bool) -> tuple[subprocess.Popen, str]:
    """Start Chrome on the profile with its DevTools port open; returns the process and the port's address."""
    port_file = profile / PORT_FILE
    port_file.unlink(missing_ok=True)
    screen = None if headed else _screen()
    display = screen[1] if screen else None
    try:
        with open(profile / LOG_FILE, "w") as log:  # a file, not a pipe: a pipe nobody reads would stall Chrome
            proc = subprocess.Popen(command(profile, headed=headed, debug=True, display=display),
                                    env={**os.environ, "DISPLAY": display} if display else None,
                                    stdout=subprocess.DEVNULL, stderr=log)
        deadline = time.monotonic() + START_WAIT
        while time.monotonic() < deadline:
            lines = port_file.read_text().splitlines() if port_file.exists() else []
            if len(lines) >= 2 and lines[0].isdigit():  # the port, then the browser's path: written in full
                if screen:
                    _screens[proc] = screen[0]
                return proc, f"http://127.0.0.1:{lines[0]}"
            if proc.poll() is not None:
                said = (profile / LOG_FILE).read_text().strip()[-500:]
                raise StartFailed(said or f"Chrome stopped as it started (exit code {proc.returncode}).")
            time.sleep(0.1)
        stop(proc)
        raise StartFailed(f"Chrome did not open its DevTools port in {START_WAIT} seconds.")
    except BaseException:
        if screen:  # Chrome may never have reached it, so it wouldn't end by itself
            stop(screen[0])
        raise


def stop(proc: subprocess.Popen) -> None:
    """Quit Chrome as closing its window would, so it saves its cookies; force it if it takes too long. Its invisible
    screen goes with it, fully, before another can take its display number."""
    if proc.poll() is None:
        proc.terminate()
        try:
            proc.wait(STOP_WAIT)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait()
    if screen := _screens.pop(proc, None):
        stop(screen)
