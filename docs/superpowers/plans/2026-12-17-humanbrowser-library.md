# humanbrowser Library Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Move Resume Builder's bot-check code (clean Chrome launch, human-paced input, captcha boxes, picture puzzles) into a standalone library, `humanbrowser`, that can also attach to a browser it didn't start, has a platform seam for Windows, and takes new captcha kinds as plug-ins; switch Resume Builder over to it; and make `claude -p` Resume Builder's Claude provider in place of Bedrock.

**Architecture:** Layers, each depending only on the ones before it: `platforms` (OS differences) → `chrome` (process, no Playwright) → `session` (launch/attach, Playwright over DevTools) → `human` (input) → `vision` (model clients) → `captchas` (a `Captcha` interface, a registry, and a shared `BoxCaptcha` for box-then-puzzle kinds). Almost all code is ported from `backend/apply/` with its tests; the defaults stay today's measured values.

**Tech Stack:** Python ≥ 3.10, Playwright (sync API), Pillow, stdlib `urllib` for the vision clients, pytest.

**Spec:** `docs/superpowers/specs/2026-12-17-humanbrowser-library-design.md` (Resume Builder repo). Background on every trick: `docs/superpowers/specs/2026-12-16-bot-checks-design.md`.

## Global Constraints

- Library repo: `/home/lior/Documents/Code_Projects/humanbrowser` (own git repo, fresh history), package `humanbrowser`. Below, `LIB` means that folder and `RB` means `/home/lior/Documents/Code_Projects/Resume Builder`.
- `requires-python = ">=3.10"`; dependencies `playwright` and `pillow` only; vision clients use the standard library only.
- Playwright's **sync** API only. No async, no other drivers or browsers.
- **Linux behaviour is unchanged**: the same Chrome command lines (pinned as exact lists in Task 2), the same clicks and pauses, the same model order per kind, the same limits. Defaults: window 1366×768, start wait 15 s, stop wait 10 s, box tick wait 10 s, box click timeout 5000 ms, Turnstile click 28 px from its frame's left, puzzle rounds 4, steps 12, looks 4, settle 2500 ms, new-picture wait 10 000 ms, show 1000 ms, gone 5000 ms, max points 6, model timeout 30 s, max tokens 4000.
- Only the puzzle's picture and its instruction go to a model.
- A captcha that didn't clear is never reported as cleared.
- No Resume Builder knowledge in the library: no `APPLY_BROWSER_DIR`, `resume-builder`, `GEMINI_MODEL`/`GEMINI_MODELS`, profile locations or app log wording beyond `Result.describe()`.
- Resume Builder's profile lock file keeps the name `resume-builder.lock`.
- Resume Builder's Claude provider is `"claude"` (`claude -p` with `--model claude-opus-5-5`, `--effort medium`, `--fallback-model claude-opus-4-8`), priced at $0; no `anthropic` SDK and no AWS variables remain.
- Code style follows Resume Builder's: `from __future__ import annotations`, plain-words docstrings saying why, 120-column lines.
- Tests: markers `browser` (needs Chromium; skipped without it) and `network` (real widgets; deselected by default with `-m "not network"`).
- Resume Builder work happens on its branch `humanbrowser-library`; its unrelated uncommitted feed changes (`backend/feed/*`, `tests/test_feed_sites.py`) are never staged.

## Review Focus

1. **`attach()` to an address where no Chrome listens** should fail with a plain `StartFailed` naming the address and leave no Playwright running (Task 3 test `test_attach_to_nothing_fails_plainly`).
2. **A registered kind that raises a Playwright error** mid-check or mid-clear (its frame detached) should count as not cleared, not crash the caller (Task 6 test `test_a_kind_that_errors_counts_as_not_cleared`).
3. **Xvfb installed but failing to start** should give a headless run, not a hang or a crash (Task 1 test `test_an_xvfb_that_fails_gives_no_hidden_screen`).
4. **Windows with some install folders' variables unset** (no `%ProgramFiles(x86)%` on 32-bit, no `%LocalAppData%` for a service) should skip those folders, not look in `None\Google\...` (Task 1 test `test_windows_skips_folders_whose_variable_is_unset`).
5. **A model answering out of range** (square 0 or 10 of 9, a string, a repeated square) should have those answers ignored and the rest clicked (Task 7 test `test_answers_out_of_range_are_ignored`).

---

### Task 1: Library scaffold, errors and platforms

**Files:**
- Create: `LIB/pyproject.toml`, `LIB/.gitignore`, `LIB/README.md` (title and one paragraph; filled in Task 7)
- Create: `LIB/humanbrowser/__init__.py` (empty for now), `LIB/humanbrowser/errors.py`
- Create: `LIB/humanbrowser/platforms/__init__.py`, `LIB/humanbrowser/platforms/linux.py`, `LIB/humanbrowser/platforms/windows.py`
- Test: `LIB/tests/test_platforms.py`

**Interfaces:**
- Produces:
  - `errors.StartFailed(Exception)`; `errors.ProfileBusy(StartFailed)`.
  - `platforms.Screen` (Protocol): `env: dict[str, str]`, `args: list[str]`, `close() -> None`.
  - `platforms.Lock` (Protocol): `release() -> None`.
  - `platforms.Platform` (Protocol): `name: str`, `ua_platform: str`, `chrome_paths() -> list[str]`, `chrome_version(path: str) -> str` (full, e.g. `"159.0.8154.6"`), `sandbox_args(google_chrome: bool) -> list[str]`, `hidden_screen(width: int, height: int, wait: float) -> Screen | None`, `headless_args() -> list[str]`, `stop(proc: subprocess.Popen, wait: float) -> None`, `lock(path: Path) -> Lock` (raises `ProfileBusy`).
  - `platforms.current() -> Platform`; `linux.Linux`, `windows.Windows` (no-argument constructors).

- [ ] **Step 1: Create the repo and its packaging**

`pyproject.toml`: setuptools build; `name = "humanbrowser"`, `version = "0.1.0"`, `requires-python = ">=3.10"`, `dependencies = ["playwright", "pillow"]`, `optional-dependencies.test = ["pytest"]`; `[tool.pytest.ini_options]` with `testpaths = ["tests"]`, `addopts = '-m "not network"'` and the two markers worded as in `RB/pytest.ini`. `.gitignore`: `.venv/`, `__pycache__/`, `*.egg-info/`, `.pytest_cache/`.

Run: `cd LIB && git init && python3 -m venv .venv && .venv/bin/pip install -e '.[test]'`
Expected: installs without error.

- [ ] **Step 2: Write the failing tests** in `tests/test_platforms.py`

```python
def test_this_machine_is_linux():
    assert platforms.current().name == "linux"

def test_an_unknown_system_is_not_supported(monkeypatch):
    monkeypatch.setattr(platforms.sys, "platform", "darwin")
    with pytest.raises(StartFailed, match="isn't supported yet"):
        platforms.current()

def test_linux_reads_chromes_version(monkeypatch):
    out = SimpleNamespace(stdout="Google Chrome for Testing 159.0.8154.6\n")
    monkeypatch.setattr(linux.subprocess, "run", lambda *a, **k: out)
    assert Linux().chrome_version("/x/chrome") == "159.0.8154.6"

def test_linux_switches():
    p = Linux()
    assert p.chrome_paths() == ["/opt/google/chrome/chrome"] and p.ua_platform == "X11; Linux x86_64"
    assert p.sandbox_args(google_chrome=False) == ["--no-sandbox"] and p.sandbox_args(google_chrome=True) == []
    assert p.headless_args() == ["--use-angle=gl-egl"]

def test_without_xvfb_there_is_no_hidden_screen(monkeypatch):
    monkeypatch.setattr(linux.shutil, "which", lambda name: None)
    assert Linux().hidden_screen(1366, 768, 15) is None

def test_an_xvfb_that_fails_gives_no_hidden_screen(tmp_path, monkeypatch):   # Review Focus 3
    fake = tmp_path / "Xvfb"; fake.write_text("#!/bin/sh\nexit 1\n"); fake.chmod(0o755)
    monkeypatch.setenv("PATH", f"{tmp_path}:{os.environ['PATH']}")
    started = time.monotonic()
    assert Linux().hidden_screen(1366, 768, 15) is None and time.monotonic() - started < 5

@pytest.mark.skipif(not shutil.which("Xvfb"), reason="Xvfb is not installed")
def test_a_hidden_screen_is_an_xvfb_display_that_closes():
    screen = Linux().hidden_screen(1366, 768, 15)
    socket = Path(f"/tmp/.X11-unix/X{screen.env['DISPLAY'].lstrip(':')}")
    assert re.fullmatch(r":\d+", screen.env["DISPLAY"]) and socket.exists()
    assert screen.args == ["--ozone-platform=x11", "--window-position=0,0", "--window-size=1366,768",
                           "--use-angle=vulkan"]
    screen.close()
    assert not socket.exists()

def test_a_profile_lock_is_held_until_released(tmp_path):
    held = Linux().lock(tmp_path / "x.lock")
    with pytest.raises(ProfileBusy):
        Linux().lock(tmp_path / "x.lock")
    held.release()
    Linux().lock(tmp_path / "x.lock").release()

def test_windows_looks_for_chrome_where_it_installs(monkeypatch):
    monkeypatch.setenv("ProgramFiles", r"C:\PF"); monkeypatch.setenv("ProgramFiles(x86)", r"C:\PF86")
    monkeypatch.setenv("LocalAppData", r"C:\Users\me\AppData\Local")
    assert Windows().chrome_paths() == [r"C:\PF\Google\Chrome\Application\chrome.exe",
                                        r"C:\PF86\Google\Chrome\Application\chrome.exe",
                                        r"C:\Users\me\AppData\Local\Google\Chrome\Application\chrome.exe"]

def test_windows_skips_folders_whose_variable_is_unset(monkeypatch):   # Review Focus 4
    for name in ("ProgramFiles", "ProgramFiles(x86)"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("LocalAppData", r"C:\L")
    assert Windows().chrome_paths() == [r"C:\L\Google\Chrome\Application\chrome.exe"]

def test_windows_reads_the_version_from_the_folder_beside_chrome(tmp_path):
    for name in ("130.0.1.2", "131.0.6778.86", "SetupMetrics"):
        (tmp_path / name).mkdir()
    assert Windows().chrome_version(str(tmp_path / "chrome.exe")) == "131.0.6778.86"
    with pytest.raises(StartFailed):
        Windows().chrome_version(str(tmp_path / "empty" / "chrome.exe"))

def test_windows_switches():
    p = Windows()
    assert p.name == "windows" and p.ua_platform == "Windows NT 10.0; Win64; x64"
    assert p.sandbox_args(google_chrome=False) == [] and p.headless_args() == ["--use-angle=d3d11"]
    assert p.hidden_screen(1366, 768, 15) is None

def test_windows_lock_uses_msvcrt(tmp_path, monkeypatch):
    calls = []
    def locking(fd, mode, size):
        calls.append(mode)
        if mode == 1 and calls.count(1) > 1:
            raise OSError("locked")
    monkeypatch.setitem(sys.modules, "msvcrt", SimpleNamespace(LK_NBLCK=1, LK_UNLCK=0, locking=locking))
    held = Windows().lock(tmp_path / "x.lock")
    with pytest.raises(ProfileBusy):
        Windows().lock(tmp_path / "x.lock")
    held.release()
    assert calls == [1, 1, 0]

def test_windows_stop_terminates_then_kills():
    proc = Mock(); proc.poll.return_value = None
    proc.wait.side_effect = [subprocess.TimeoutExpired("chrome", 10), 0]
    Windows().stop(proc, 10)
    proc.terminate.assert_called_once(); proc.kill.assert_called_once()
```

- [ ] **Step 3: Run them to see them fail**

Run: `cd LIB && .venv/bin/pytest tests/test_platforms.py -q`
Expected: FAIL (`ModuleNotFoundError: humanbrowser.platforms`).

- [ ] **Step 4: Implement `errors.py` and the `platforms` package**

- `current()` picks by `sys.platform` (`"linux"` → `Linux()`, `"win32"` → `Windows()`), else `StartFailed(f"{sys.platform} isn't supported yet.")`.
- `Linux`: port from `RB/backend/apply/chrome.py` — `user_agent`'s `--version` call (return the full `\d+\.\d+\.\d+\.\d+` match; `StartFailed` when none), `_screen` (becomes `hidden_screen`, returning an `XvfbScreen(proc, env={"DISPLAY": ":N"}, args=[...])` whose `close()` is `stop(proc, wait)`), `stop` (SIGTERM, wait, kill), and `RB/backend/apply/browser.py:lock_profile` (`os.open` mode 0o600 + `fcntl.flock(LOCK_EX | LOCK_NB)`, `BlockingIOError` → `ProfileBusy`) as a `FileLock` whose `release()` closes the descriptor. `fcntl` is imported inside `lock` so the module imports on Windows.
- `Windows`: `chrome_paths` builds with `ntpath.join` from `%ProgramFiles%`, `%ProgramFiles(x86)%`, `%LocalAppData%` in that order, skipping unset ones; `chrome_version` takes the highest `\d+\.\d+\.\d+\.\d+` folder name beside `chrome.exe` (compare as int tuples), else `StartFailed`; `stop` is terminate → wait → kill (docstring: not graceful, Chrome may not save cookies); `lock` uses `msvcrt.locking(fd, LK_NBLCK, 1)` (`OSError` → close and `ProfileBusy`), `release()` unlocks with `LK_UNLCK` and closes. `msvcrt` is imported inside `lock`.

- [ ] **Step 5: Run the tests to see them pass**

Run: `cd LIB && .venv/bin/pytest tests/test_platforms.py -q`
Expected: all pass (the Xvfb test passes here: Xvfb is installed).

- [ ] **Step 6: Commit**

```bash
cd LIB && git add -A && git commit -m "Platforms: Linux as Resume Builder runs it, Windows groundwork" \
  -m "The code comes from Resume Builder's backend/apply at commit 3947193."
```

---

### Task 2: The Chrome launcher

**Files:**
- Create: `LIB/humanbrowser/chrome.py`
- Test: `LIB/tests/test_chrome.py`

**Interfaces:**
- Consumes: Task 1's `Platform`, `Screen`, `current()`, `StartFailed`, `ProfileBusy`.
- Produces:
  - `Options` (frozen dataclass): `executable: str | None = None`, `width: int = 1366`, `height: int = 768`, `extra_args: tuple[str, ...] = ()`, `start_wait: float = 15`, `stop_wait: float = 10`.
  - `Found` (frozen dataclass): `path: str`, `channel: str` (`"chrome"` for Google Chrome, else `""`).
  - `find(options: Options = Options(), platform: Platform | None = None) -> Found`
  - `user_agent(path: str, platform: Platform | None = None) -> str`
  - `command(profile: Path, *, headed: bool, debug: bool, url: str = "about:blank", screen: Screen | None = None, options: Options = Options(), platform: Platform | None = None) -> list[str]`
  - `Chrome` (dataclass): `process: subprocess.Popen`, `endpoint: str` (`http://127.0.0.1:<port>`), `screen: Screen | None`, and `stop() -> None`.
  - `start(profile: Path, *, headed: bool, options: Options = Options(), platform: Platform | None = None) -> Chrome`
  - Constants `PORT_FILE = "DevToolsActivePort"`, `LOG_FILE = "chrome.log"`, `IN_USE = "existing browser session"`.

- [ ] **Step 1: Write the failing tests** in `tests/test_chrome.py`

`platform=None` means `platforms.current()`. The `google_chrome` fixture sets `chrome.find` to `lambda *a, **k: chrome.Found("/opt/google/chrome/chrome", "chrome")` and `chrome.user_agent` to `lambda *a, **k: "Mozilla/5.0 Chrome/150.0.0.0"` (as `RB/tests/test_apply_chrome.py:15-18` does).

```python
BASE = ["/opt/google/chrome/chrome", "--user-data-dir=/p", "--no-first-run", "--no-default-browser-check",
        "--password-store=basic", "--disable-blink-features=AutomationControlled"]
SCREEN_ARGS = ["--ozone-platform=x11", "--window-position=0,0", "--window-size=1366,768", "--use-angle=vulkan"]

def test_a_shown_chrome_has_no_automation_switches(google_chrome):
    assert chrome.command(Path("/p"), headed=True, debug=True, url="https://example.com") == \
        [*BASE, "--remote-debugging-port=0", "https://example.com"]

def test_a_hidden_chrome_on_a_screen_of_its_own_is_chrome_as_shown(google_chrome):
    screen = SimpleNamespace(env={"DISPLAY": ":7"}, args=SCREEN_ARGS)
    assert chrome.command(Path("/p"), headed=False, debug=True, screen=screen) == \
        [*BASE, "--remote-debugging-port=0", *SCREEN_ARGS, "about:blank"]

def test_a_headless_chrome_says_it_is_chrome(google_chrome):
    assert chrome.command(Path("/p"), headed=False, debug=False) == \
        [*BASE, "--headless=new", "--user-agent=Mozilla/5.0 Chrome/150.0.0.0", "--window-size=1366,768",
         "--screen-info={1366x768}", "--use-angle=gl-egl", "about:blank"]

def test_playwrights_chromium_runs_without_the_sandbox(monkeypatch):
    monkeypatch.setattr(chrome, "find", lambda *a, **k: chrome.Found("/cache/chromium/chrome", ""))
    assert chrome.command(Path("/p"), headed=True, debug=True)[6] == "--no-sandbox"

def test_extra_args_go_before_the_address(google_chrome):
    argv = chrome.command(Path("/p"), headed=True, debug=False, options=chrome.Options(extra_args=("--lang=he",)))
    assert argv[-2:] == ["--lang=he", "about:blank"]

def test_user_agent_is_chromes_own_without_headless(monkeypatch):
    monkeypatch.setattr(Linux, "chrome_version", lambda self, path: "159.0.8154.6")
    assert chrome.user_agent("/x/chrome") == ("Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
                                             "(KHTML, like Gecko) Chrome/159.0.0.0 Safari/537.36")

def test_windows_user_agent_and_hidden_run(monkeypatch):
    windows = Windows()
    monkeypatch.setattr(Windows, "chrome_version", lambda self, path: "131.0.6778.86")
    monkeypatch.setattr(chrome, "find", lambda *a, **k: chrome.Found(r"C:\PF\chrome.exe", "chrome"))
    assert chrome.user_agent(r"C:\PF\chrome.exe", windows) == ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36")
    argv = chrome.command(Path("/p"), headed=False, debug=True, platform=windows)
    assert "--headless=new" in argv and "--use-angle=d3d11" in argv and "--no-sandbox" not in argv

def test_a_given_executable_is_used(monkeypatch):
    assert chrome.find(chrome.Options(executable="/opt/google/chrome/chrome")) == \
        chrome.Found("/opt/google/chrome/chrome", "chrome")
    assert chrome.find(chrome.Options(executable="/x/chromium")).channel == ""

# on a real Chrome (marker browser; skip on StartFailed from chrome.find(), as RB's tests do)
def test_a_started_chrome_opens_its_devtools_port_and_stops(tmp_path):
    started = chrome.start(tmp_path / "p", headed=False)
    assert re.fullmatch(r"http://127\.0\.0\.1:\d+", started.endpoint) and started.process.poll() is None
    started.stop()
    assert started.process.poll() is not None

@pytest.mark.skipif(not shutil.which("Xvfb"), reason="Xvfb is not installed")
def test_two_hidden_chromes_get_screens_of_their_own(tmp_path):
    a, b = chrome.start(tmp_path / "a", headed=False), chrome.start(tmp_path / "b", headed=False)
    displays = {a.screen.env["DISPLAY"], b.screen.env["DISPLAY"]}
    a.stop(); b.stop()
    assert len(displays) == 2
    assert not any(Path(f"/tmp/.X11-unix/X{d.lstrip(':')}").exists() for d in displays)

@pytest.mark.skipif(not shutil.which("Xvfb"), reason="Xvfb is not installed")
def test_a_profile_another_chrome_has_open_is_busy(tmp_path):
    first = chrome.start(tmp_path / "p", headed=False)
    try:
        with pytest.raises(ProfileBusy):
            chrome.start(tmp_path / "p", headed=False)
    finally:
        first.stop()
```

- [ ] **Step 2: Run them to see them fail**

Run: `cd LIB && .venv/bin/pytest tests/test_chrome.py -q`
Expected: FAIL (`ImportError: humanbrowser.chrome`).

- [ ] **Step 3: Implement `chrome.py`**

Port `RB/backend/apply/chrome.py`, moving the OS parts to the platform:
- `find`: `options.executable` when given (channel `"chrome"` when it is one of `platform.chrome_paths()`); else the first existing `platform.chrome_paths()` entry; else Playwright's Chromium asked in a child process (as `executable()` does today). Cached per `(platform.name, options.executable)`.
- `user_agent`: `f"Mozilla/5.0 ({platform.ua_platform}) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/{major}.0.0.0 Safari/537.36"`.
- `command`: base flags, then `platform.sandbox_args(channel == "chrome")`, `--remote-debugging-port=0` when `debug`, then `screen.args` when a screen is given, else when not headed the headless flags with `options.width`/`height` plus `platform.headless_args()`, then `options.extra_args`, then `url`.
- `start`: `profile.mkdir(parents=True, exist_ok=True)`, a hidden screen from `platform.hidden_screen(width, height, start_wait)` when not headed, then today's `launch` loop (log file, `DevToolsActivePort` poll, `env` from `screen.env`). A Chrome that stops while starting raises `ProfileBusy` when its log contains `IN_USE`, else `StartFailed`. Any failure stops the screen.
- `Chrome.stop()`: `platform.stop(process, stop_wait)`, then `screen.close()`. No module-wide `_screens` dictionary.

- [ ] **Step 4: Run the tests to see them pass**

Run: `cd LIB && .venv/bin/pytest tests/test_chrome.py -q`
Expected: all pass.

- [ ] **Step 5: Commit**

```bash
cd LIB && git add -A && git commit -m "Chrome launcher: clean command lines, hidden screens per Chrome"
```

---

### Task 3: Sessions — launch and attach

**Files:**
- Create: `LIB/humanbrowser/session.py`
- Modify: `LIB/humanbrowser/__init__.py` (exports)
- Test: `LIB/tests/test_session.py`

**Interfaces:**
- Consumes: Task 2's `chrome.start`, `Chrome`, `Options`, `find`; Task 1's `Lock`, `current()`, `ProfileBusy`, `StartFailed`.
- Produces:
  - `LOCK_FILE = "humanbrowser.lock"`
  - `lock_profile(folder: Path, name: str = LOCK_FILE) -> Lock`
  - `Session`: attributes `browser` (Playwright `Browser`), `context` (its first `BrowserContext`), `chrome: Chrome | None` (None when attached); methods `new_page() -> Page`, `alive() -> bool`, `close() -> None` (idempotent).
  - `launch(profile: Path, *, headed: bool, options: Options = Options(), lock_file: str = LOCK_FILE, playwright: Playwright | None = None) -> Session`
  - `attach(endpoint: str, *, playwright: Playwright | None = None) -> Session`
  - `humanbrowser/__init__.py` exports `launch`, `attach`, `Session`, `lock_profile`, `ProfileBusy`, `StartFailed`.

- [ ] **Step 1: Write the failing tests** in `tests/test_session.py`

Port the `site` fixture from `RB/tests/test_apply_chrome.py:63-71`. All tests here are marked `browser` and skip when `chrome.find()` raises `StartFailed`.

```python
def test_the_browser_looks_like_a_person_s(tmp_path, site):
    # port of RB/tests/test_apply_chrome.py:74-95 on humanbrowser.launch(tmp_path / "p", headed=False)
    ...
    assert seen["webdriver"] is False and "Headless" not in seen["ua"] and seen["chrome"] == "object"
    assert seen["fits"] and session.chrome.process.poll() is not None   # after close()
    humanbrowser.lock_profile(tmp_path / "p").release()                 # close() let go of the profile

def test_a_hidden_chrome_runs_on_an_invisible_screen_that_ends_with_it(tmp_path, site):
    # port of RB/tests/test_apply_chrome.py:117-142; the display is session.chrome.screen.env["DISPLAY"]

def test_a_second_launch_on_one_profile_is_busy(tmp_path):
    pw = sync_playwright().start()   # one Playwright for both: two sync ones can't run in one thread
    first = humanbrowser.launch(tmp_path / "p", headed=False, playwright=pw)
    try:
        with pytest.raises(humanbrowser.ProfileBusy):
            humanbrowser.launch(tmp_path / "p", headed=False, playwright=pw)
        assert first.alive()
    finally:
        first.close()
        pw.stop()

def test_attach_to_a_chrome_started_elsewhere(tmp_path, site):
    elsewhere = chrome.start(tmp_path / "p", headed=False)
    try:
        session = humanbrowser.attach(elsewhere.endpoint)
        page = session.new_page(); page.goto(site)
        assert page.inner_text("p") == "hello" and session.chrome is None and session.alive()
        session.close()
        assert elsewhere.process.poll() is None          # attached, not owned: it keeps running
    finally:
        elsewhere.stop()

def test_attach_to_nothing_fails_plainly(tmp_path):     # Review Focus 1
    with pytest.raises(humanbrowser.StartFailed, match="127.0.0.1:9"):
        humanbrowser.attach("http://127.0.0.1:9")
    humanbrowser.launch(tmp_path / "p", headed=False).close()   # no Playwright was left running in this thread

def test_a_callers_playwright_is_kept(tmp_path):
    pw = sync_playwright().start()
    try:
        humanbrowser.launch(tmp_path / "a", headed=False, playwright=pw).close()
        humanbrowser.launch(tmp_path / "b", headed=False, playwright=pw).close()   # still usable
    finally:
        pw.stop()
```

- [ ] **Step 2: Run them to see them fail**

Run: `cd LIB && .venv/bin/pytest tests/test_session.py -q`
Expected: FAIL (`AttributeError: module 'humanbrowser' has no attribute 'launch'`).

- [ ] **Step 3: Implement `session.py`**

Port `Browser.page`/`close` from `RB/backend/apply/browser.py:60-104`, minus the downloads switch, the headed/hidden restart and the profile location (those stay in the app):
- `launch` order: `profile.mkdir(parents=True, exist_ok=True)`, lock, `chrome.start`, Playwright (its own unless given), `connect_over_cdp(chrome.endpoint)`, `browser.contexts[0]`. On any failure, undo what was taken, in reverse order, and re-raise.
- `attach`: Playwright (its own unless given), `connect_over_cdp(endpoint)`; a `PlaywrightError` stops its own Playwright and raises `StartFailed(f"Could not attach to {endpoint}: {e}")`. Docstring: the library can't change how that browser was started; if it carries automation switches, sites see them.
- `close()`: `browser.close()` (ignore `PlaywrightError`; attached, it only disconnects), `chrome.stop()` when launched, stop its own Playwright, release the lock.
- `alive()`: launched → `chrome.process.poll() is None`; attached → `browser.is_connected()`.

- [ ] **Step 4: Run the tests to see them pass**

Run: `cd LIB && .venv/bin/pytest tests/test_session.py tests/test_chrome.py -q`
Expected: all pass.

- [ ] **Step 5: Commit**

```bash
cd LIB && git add -A && git commit -m "Sessions: launch a clean Chrome or attach to one started elsewhere"
```

---

### Task 4: Human input

**Files:**
- Create: `LIB/humanbrowser/human.py`
- Test: `LIB/tests/test_human.py`, `LIB/tests/conftest.py` (the module-scoped `chromium` fixture, shared from here on)

**Interfaces:**
- Produces:
  - `Pace` (frozen dataclass; fields as `(low, high)` millisecond ranges unless noted): `step_ms=(5, 20)`, `before_press_ms=(60, 180)`, `press_ms=(40, 110)`, `before_drag_ms=(80, 200)`, `hold_ms=(100, 250)`, `key_ms=(35, 140)`, `word_gap_ms=(80, 250)`, `notice_closed_ms=(400, 700)`, `click_timeout_ms: float = 30_000`. `PACE = Pace()`.
  - `move(page, x, y, pace=PACE)`, `click_at(page, x, y, pace=PACE)`, `drag(page, x0, y0, x, y, pace=PACE)`, `click(target: Locator, timeout: float | None = None, pace=PACE)` (None → `pace.click_timeout_ms`), `type_keys(target: Locator, text: str, pace=PACE)`; all return None.
  - `CLOSE_WORDS: str` and `NOTICE_WORDS: str`: JavaScript regex sources (matched case-insensitively), defaults today's `CLOSE` pattern and `cookie|עוגי`.

- [ ] **Step 1: Write the failing tests**

Move the `chromium` fixture from `RB/tests/test_apply_human.py:24-35` into `tests/conftest.py`. Port all eight tests in `RB/tests/test_apply_human.py` with `from humanbrowser import human` as the only change. Add:

```python
QUICK = human.Pace(step_ms=(0, 0), before_press_ms=(0, 0), press_ms=(0, 0))

def test_a_quick_pace_still_travels_and_lands_inside(page):
    human.click(page.locator("#go"), pace=QUICK)
    assert page.evaluate("window.moves") >= 5
    assert page.evaluate("window.clicks") == [{"id": "go", "trusted": True, "inside": True}]

def test_close_words_can_be_replaced(page, monkeypatch):   # `overlay` is ported from RB/tests/test_apply_human.py:84-94
    overlay(page, "Ce site utilise des cookies.", "Fermer")
    monkeypatch.setattr(human, "CLOSE_WORDS", "^fermer$")
    human.click(page.locator("#go"))
    assert page.locator("#notice").count() == 0
    assert page.evaluate("window.clicks").pop() == {"id": "go", "trusted": True, "inside": True}
```

- [ ] **Step 2: Run them to see them fail**

Run: `cd LIB && .venv/bin/pytest tests/test_human.py -q`
Expected: FAIL (`ImportError: humanbrowser.human`).

- [ ] **Step 3: Implement `human.py`**

Port `RB/backend/apply/human.py`, with every pause read from `pace` and the notice script taking `[fx, fy, CLOSE_WORDS, NOTICE_WORDS]` (built with `new RegExp(source, "i")` in the page) so a replacement takes effect at the next click.

- [ ] **Step 4: Run the tests to see them pass**

Run: `cd LIB && .venv/bin/pytest tests/test_human.py -q`
Expected: all pass.

- [ ] **Step 5: Commit**

```bash
cd LIB && git add -A && git commit -m "Human input: pointer and keys at a person's pace"
```

---

### Task 5: Vision models

**Files:**
- Create: `LIB/humanbrowser/vision/__init__.py`, `gemini.py`, `openai.py`, `claude_code.py`
- Modify: `LIB/tests/conftest.py` (credentials fixture)
- Test: `LIB/tests/test_vision.py`

**Interfaces:**
- Produces:
  - `Ask = Callable[[bytes, str, dict], dict]` (PNG picture, prompt, JSON schema → reply).
  - `VisionError(Exception)`; `NoAnswer(VisionError)`.
  - `Model` (frozen dataclass): `name: str`, `ask: Ask`.
  - `NEMOTRON, CLAUDE, GEMINI = "Nemotron", "Claude", "Gemini"`; `SYSTEM = "You solve the picture puzzle a website shows, from a screenshot of it. Answer exactly as asked."`; `TIMEOUT = 30`; `MAX_TOKENS = 4000`; `CLAUDE_COMMAND = "claude"`.
  - `ordered(models: list[Model], prefer: Sequence[str], shift: int = 0) -> list[Model]`
  - `first_answer(models: list[Model], picture: bytes, prompt: str, schema: dict) -> tuple[dict, str]` (the reply and the model's name; raises `NoAnswer`).
  - `from_env(gemini_models: list[str] | None = None) -> list[Model]`
  - `gemini.FREE_MODELS = ["gemini-3.5-flash", "gemini-3.8-flash", "gemini-3.7-flash", "gemini-3.6-flash", "gemini-3-flash-preview", "gemini-flash-latest", "gemini-3.5-flash-lite"]`; `gemini.Gemini(key: str, models: list[str] = FREE_MODELS, *, timeout=TIMEOUT, system=SYSTEM, max_tokens=MAX_TOKENS, opener=None)`, callable as an `Ask`.
  - `openai.OpenAICompatible(url: str, key: str, model: str, *, timeout=TIMEOUT, max_retries=1, max_waits=2, system=SYSTEM, extra: dict | None = None, schema_in_system=False, opener=None, sleep=time.sleep)`, callable as an `Ask`; `openai.OMNI = "nvidia/nemotron-3-nano-omni-30b-a3b-reasoning"`; `openai.nemotron(key: str, **kw) -> OpenAICompatible`.
  - `claude_code.ClaudeCode(command: str = CLAUDE_COMMAND, *, timeout=TIMEOUT, system=SYSTEM, run=subprocess.run)`, callable as an `Ask`.

- [ ] **Step 1: Add the credentials fixture** to `tests/conftest.py`: autouse, deletes `NVIDIA_API_KEY` and `GEMINI_API_KEY`, and sets `humanbrowser.vision.CLAUDE_COMMAND` to `"claude-is-not-called-in-tests"`.

- [ ] **Step 2: Write the failing tests** in `tests/test_vision.py`

Copy the fake openers: Gemini's `Opener`/`ok_body` from `RB/tests/test_gemini.py:12-32`, and the OpenAI-style `Opener`/`ok_body` from `RB/tests/test_groq.py:15-37` (renamed `OAIOpener`/`oai_ok_body`). Port the two tests in `RB/tests/test_claude_code.py` (its `Run` and `result` helpers too), asking with `ClaudeCode(run=run, timeout=30, system="Solve it.")(b"PNG1", "Where?", SCHEMA)` and expecting `VisionError` where they expect `LLMRequestError`. Port `test_nvidia_drops_reasoning_and_code_fences` and `test_a_model_that_keeps_timing_out_hands_over_to_the_next` (`RB/tests/test_gemini.py:184-197`). Add:

```python
def test_gemini_sends_the_picture_after_the_text():
    opener = Opener([(200, ok_body({"ok": True}))])
    assert Gemini("k", ["m"], opener=opener)(b"\x89PNG one", "Which squares?", {"type": "object"}) == {"ok": True}
    body = json.loads(opener.requests[0].data)
    assert body["contents"][0]["parts"] == [{"text": "Which squares?"}, {"inline_data": {
        "mime_type": "image/png", "data": base64.b64encode(b"\x89PNG one").decode()}}]
    assert body["systemInstruction"]["parts"] == [{"text": vision.SYSTEM}]
    assert body["generationConfig"]["maxOutputTokens"] == 32768

@pytest.mark.parametrize("status, says", [(503, "high demand"), (429, "quota per day"), (404, "no longer available")])
def test_gemini_passes_a_busy_used_up_or_retired_model_to_the_next_at_once(status, says):
    opener = Opener([(status, {"error": {"message": says}}), (200, ok_body({"ok": 1}))])
    assert Gemini("k", ["a", "b"], opener=opener)(b"P", "U", {}) == {"ok": 1}
    assert [r.full_url.rsplit("/", 1)[1] for r in opener.requests] == ["a:generateContent", "b:generateContent"]

def test_gemini_failures_are_vision_errors():
    not_json = {"candidates": [{"finishReason": "STOP", "content": {"parts": [{"text": "not json"}]}}]}
    for replies in ([(503, {})], [(401, {})], [(200, {"candidates": []})], [(200, not_json)]):
        with pytest.raises(vision.VisionError):
            Gemini("k", ["only"], opener=Opener(replies))(b"P", "U", {})

def test_nemotron_follows_the_model_card_with_reasoning_off():
    opener = OAIOpener([(200, oai_ok_body({"squares": [1, 5]}))])
    assert nemotron("k", opener=opener)(b"\x89PNG one", "Which squares?", SCHEMA) == {"squares": [1, 5]}
    body = json.loads(opener.requests[0].data)
    assert body["model"] == OMNI and body["temperature"] == 1 and body["top_p"] == 0.95 and body["seed"] == 42
    assert body["max_tokens"] == 16384 and body["chat_template_kwargs"] == {"enable_thinking": False}
    assert json.dumps(SCHEMA) in body["messages"][0]["content"]
    assert body["messages"][1]["content"] == [{"type": "text", "text": "Which squares?"}, {"type": "image_url",
        "image_url": {"url": "data:image/png;base64," + base64.b64encode(b"\x89PNG one").decode()}}]

def test_an_openai_style_rate_limit_waits_then_gives_up():
    slept = []
    opener = OAIOpener([(429, {"error": {"message": "try again in 1s"}})] * 3)
    with pytest.raises(vision.VisionError):
        nemotron("k", opener=opener, sleep=slept.append)(b"P", "U", {})
    assert len(slept) == 2

def test_from_env_finds_the_models_set_up_here(monkeypatch):
    monkeypatch.setenv("NVIDIA_API_KEY", "n"); monkeypatch.setenv("GEMINI_API_KEY", "g")
    monkeypatch.setattr(vision, "CLAUDE_COMMAND", "claude")
    monkeypatch.setattr(vision.shutil, "which", lambda name: f"/usr/bin/{name}")
    models = vision.from_env()
    assert [m.name for m in models] == ["Nemotron", "Claude", "Gemini"]
    assert models[1].ask.command == "/usr/bin/claude" and models[1].ask.timeout == 30
    assert models[2].ask.models == gemini.FREE_MODELS
    assert vision.from_env(gemini_models=["x"])[2].ask.models == ["x"]

def test_from_env_without_keys_or_claude_is_empty():
    assert vision.from_env() == []

def test_a_kinds_order_puts_the_models_it_doesnt_name_last():
    a, b, c, x = (vision.Model(n, None) for n in "ABCX")
    assert [m.name for m in vision.ordered([a, b, c, x], ("C", "A"))] == ["C", "A", "B", "X"]
    assert [m.name for m in vision.ordered([a, b, c, x], ("C", "A"), shift=1)] == ["A", "B", "X", "C"]
    assert [m.name for m in vision.ordered([a, x], ("C", "A"))] == ["A", "X"]

def test_the_first_model_that_answers_is_used():
    def fails(*args):
        raise vision.VisionError("HTTP 500")
    def broken(*args):
        raise ValueError("not JSON")          # a caller's own model failing its own way
    models = [vision.Model("A", fails), vision.Model("B", broken), vision.Model("C", lambda *a: {"ok": 1})]
    assert vision.first_answer(models, b"P", "U", {}) == ({"ok": 1}, "C")
    with pytest.raises(vision.NoAnswer):
        vision.first_answer(models[:2], b"P", "U", {})
```

- [ ] **Step 3: Run them to see them fail**

Run: `cd LIB && .venv/bin/pytest tests/test_vision.py -q`
Expected: FAIL (`ImportError: humanbrowser.vision`).

- [ ] **Step 4: Implement the `vision` package**

Port from `RB/tools/llm.py`, keeping only what puzzles use, and raising `VisionError` for every failure:
- `Gemini`: `GeminiClient._post` and `complete_json` (lines 64-162), with no retries at all. Daily 429, 404, 503, any other 429 and timeouts move to the next model, and the client remembers that from then on. 401/403, other HTTP errors, refusals, truncation and bad JSON raise. No pacing.
- `OpenAICompatible`: `GroqClient._post`/`complete_json` and `NvidiaClient._body`/`_reply_text` (lines 203-353). The body is `model`, `messages` (system, then the text-and-picture user content), and a strict `response_format` JSON schema, then `**extra`. With `schema_in_system`, the schema is added to the system prompt as `NvidiaClient._body` does. `<think>` blocks and code fences are always stripped. `nemotron()` passes NVIDIA's URL, `OMNI`, `schema_in_system=True` and `extra={"temperature": 1, "top_p": 0.95, "seed": 42, "max_tokens": 16384, "stream": False, "chat_template_kwargs": {"enable_thinking": False}}`.
- `ClaudeCode`: `ClaudeCodeClient` (lines 387-416) unchanged except the errors.
- `first_answer` treats `VisionError`, `ValueError` and `OSError` as "next model".
- `from_env` builds new clients on every call, in the order Nemotron (`NVIDIA_API_KEY`), Claude (`shutil.which(CLAUDE_COMMAND)`, read at call time), Gemini (`GEMINI_API_KEY`, `gemini_models or FREE_MODELS`). Blank or whitespace-only keys count as unset.

- [ ] **Step 5: Run the tests to see them pass**

Run: `cd LIB && .venv/bin/pytest tests/test_vision.py -q`
Expected: all pass.

- [ ] **Step 6: Commit**

```bash
cd LIB && git add -A && git commit -m "Vision models: Gemini, Nemotron and Claude Code, or any callable"
```

---

### Task 6: Captchas — the interface, the registry and the boxes

**Files:**
- Create: `LIB/humanbrowser/captchas/__init__.py` (public API, re-exporting from `core`), `core.py`, `boxes.py`, `recaptcha.py`, `hcaptcha.py`, `turnstile.py`
- Test: `LIB/tests/test_captchas.py`, `LIB/tests/pages.py` (the stand-in widgets)

**Interfaces:**
- Consumes: `human.click`, `human.click_at` (Task 4); `vision.Model`, `vision.from_env` (Task 5).
- Produces (`captchas.core`, all re-exported by `humanbrowser.captchas`):
  - `Limits` (frozen dataclass): `solve_wait: float = 10`, `click_timeout_ms: int = 5000`, `rounds: int = 4`, `steps: int = 12`, `looks: int = 4`, `settle_ms: int = 2500`, `replace_wait_ms: int = 10_000`, `show_ms: int = 1000`, `gone_ms: int = 5000`, `max_points: int = 6`.
  - `Tools` (frozen dataclass): `models: list[Model]`, `limits: Limits = Limits()`.
  - `Result` (frozen dataclass): `kind: str`, `how: str` (`"box"` or `"puzzle"`), `models: tuple[str, ...] = ()`, and `describe() -> str`.
  - `Captcha` (Protocol): `name: str`, `pending(page: Page) -> list[Frame]`, `clear(page: Page, tools: Tools) -> Result | None`.
  - `registry() -> tuple[Captcha, ...]`, `register(kind: Captcha) -> None` (appends; a kind with a name already registered replaces it in its place). The list lives in `core._REGISTRY`, which starts as None and is filled with the three built-ins on first use.
  - `pending(page: Page) -> list[tuple[str, Frame]]` (kind name, frame).
  - `clear(page: Page, models: list[Model] | None = None, limits: Limits = Limits()) -> list[Result] | None`
- Produces (`captchas.boxes`):
  - `BoxCaptcha` (frozen dataclass): `name: str`, `box_frame: re.Pattern`, `box: str | None`, `ticked: Callable[[Frame], bool]`, `puzzle_frame: re.Pattern | None = None`, `answer: Answer | None = None`, `button: str = ""`, `order: tuple[str, ...] = ()`, `box_x: float = 28`. Methods: `boxes(page) -> list[Frame]` (shown, not ticked), `puzzle(page) -> Frame | None` (shown), `pending(page)` (boxes plus an open puzzle), `clear(page, tools)`.
  - `Answer = Callable[[Page, Frame, Ask, Limits], bool]` (False: not a puzzle this answerer knows).
  - `aria_checked(selector: str) -> Callable[[Frame], bool]`, `token_filled(field: str) -> Callable[[Frame], bool]`.
  - `recaptcha.RECAPTCHA`, `hcaptcha.HCAPTCHA`, `turnstile.TURNSTILE`: the box fields from `RB/backend/apply/captcha.py:295-305` (puzzle fields arrive in Task 7).

- [ ] **Step 1: Write the failing tests**

Move the stand-in pages to `tests/pages.py`: `RB/tests/test_apply_captcha.py:14-16` and `35-89` (`ANCHOR`, `HCAPTCHA`, `TURNSTILE`, `_box`, `TICKS`, `FRAMES`, `HOST`, `_open`; the `chromium` fixture is already in conftest). Port the tests below from `RB/tests/test_apply_captcha.py`, replacing `browser.detect_challenge` checks with `captchas.pending` and `click_boxes` with `clear`:

```python
@pytest.mark.parametrize("url, kind", [...])   # the cases of RB's test_kind_of, unchanged
def test_kind_of(url, kind):
    assert [k.name for k in captchas.registry() if k.box_frame.search(url)] == ([kind] if kind else [])

def test_a_box_is_found_clicked_and_ticked(chromium, kind):       # parametrized over the three kinds
    page = _open(chromium, HOST[kind], FRAMES)
    assert [k for k, _ in captchas.pending(page)] == [kind]
    assert [r.describe() for r in captchas.clear(page, models=[])] == ["Clicked the captcha box, and it cleared."]
    assert captchas.pending(page) == []

def test_a_box_that_does_not_tick_is_left_for_you(chromium):
    page = _open(chromium, HOST["recaptcha"], {ANCHOR: _box("").replace("{id}", "recaptcha-anchor")})
    assert captchas.clear(page, models=[], limits=Limits(solve_wait=1)) is None
    assert [k for k, _ in captchas.pending(page)] == ["recaptcha"]

# test_a_box_parked_off_the_page_is_not_shown, test_a_box_below_the_fold_is_still_shown: assertions on pending only
def test_no_box_means_nothing_to_clear(chromium):
    page = _open(chromium, '<div style="visibility:hidden">' + HOST["recaptcha"] + "</div>", FRAMES)
    assert captchas.pending(page) == [] and captchas.clear(page, models=[]) == []

# network: port test_the_real_box_is_clicked_and_answered (RB lines 142-179) onto humanbrowser.launch(tmp_path / "p",
# headed=False), asserting captchas.clear(page, models=[]) describes a box click and the ANSWER field has a value

def test_results_say_what_cleared_them():
    assert Result("x", "box").describe() == "Clicked the captcha box, and it cleared."
    assert Result("x", "puzzle", ("Nemotron",)).describe() == "Solved the picture puzzle with Nemotron."
    assert Result("x", "puzzle", ("A", "B", "C")).describe() == "Solved the picture puzzle with A, B and C."

class Banner:
    """A caller's own kind: a page whose #banner is pending until it is clicked."""
    name = "banner"
    def pending(self, page):
        return [page.main_frame] if page.locator("#banner").is_visible() else []
    def clear(self, page, tools):
        human.click(page.locator("#banner"))
        return Result(self.name, "box")

def test_a_registered_kind_is_found_and_cleared(chromium, monkeypatch):
    monkeypatch.setattr(core, "_REGISTRY", list(captchas.registry()))
    captchas.register(Banner())
    page = chromium.new_page()
    page.set_content('<button id=banner onclick="this.remove()">I am human</button>')
    assert [k for k, _ in captchas.pending(page)] == ["banner"]
    assert [r.kind for r in captchas.clear(page, models=[])] == ["banner"] and captchas.pending(page) == []

def test_a_kind_registered_under_a_taken_name_replaces_it(monkeypatch):
    monkeypatch.setattr(core, "_REGISTRY", list(captchas.registry()))
    mine = replace(recaptcha.RECAPTCHA, box_x=40)
    captchas.register(mine)
    assert [k.name for k in captchas.registry()] == ["recaptcha", "hcaptcha", "turnstile"]
    assert captchas.registry()[0] is mine

def test_a_kind_that_errors_counts_as_not_cleared(chromium, monkeypatch):   # Review Focus 2
    class Detaching(Banner):
        def clear(self, page, tools):
            raise PlaywrightError("Frame was detached")
    monkeypatch.setattr(core, "_REGISTRY", [Detaching()])
    page = chromium.new_page()
    page.set_content("<button id=banner>I am human</button>")
    assert captchas.clear(page, models=[]) is None
```

- [ ] **Step 2: Run them to see them fail**

Run: `cd LIB && .venv/bin/pytest tests/test_captchas.py -q`
Expected: FAIL (`ImportError: humanbrowser.captchas`).

- [ ] **Step 3: Implement `core.py`, `boxes.py` and the three kinds' box parts**

- `boxes.py` ports `RB/backend/apply/captcha.py`: `_shown`/`_ON_PAGE_JS`, `_solved` (now `ticked`; a frame that went away counts as ticked), `_click` (a box selector is clicked with `human.click(..., timeout=limits.click_timeout_ms)`; no selector means `human.click_at` at `box_x` from the frame's left, half-way down), and `click_boxes`'s wait (every 500 ms up to `limits.solve_wait`: no boxes left → `Result(name, "box")`; a puzzle shown → go on to it; time up → None).
- `BoxCaptcha.clear` returns None once the box stage ends with a puzzle while `answer` is None or `tools.models` is empty.
- `core.clear`: `models` None → `vision.from_env()`. For each registered kind with something pending, call `kind.clear(page, Tools(models, limits))` and collect the results. A None or a `PlaywrightError` ends with None. Afterwards, anything still pending → None, otherwise the results (`[]` when nothing was pending).
- `core.pending` treats a kind whose `pending` raises `PlaywrightError` as having nothing pending.
- `describe()` joins names as `"A"`, `"A and B"`, `"A, B and C"` (port of `puzzle._names`).
- `core.py` holds `Limits`/`Tools`/`Result`/`Captcha`. The kinds' modules import `core`, so `core` imports them only inside the function that fills `_REGISTRY` (no import cycle).
- Test modules mark their browser tests `browser`, as RB's do.

- [ ] **Step 4: Run the tests to see them pass**

Run: `cd LIB && .venv/bin/pytest tests/test_captchas.py -q`
Expected: all pass.

- [ ] **Step 5: Commit**

```bash
cd LIB && git add -A && git commit -m "Captchas: one interface, a registry, and the box kinds"
```

---

### Task 7: Picture puzzles, README and design notes

**Files:**
- Create: `LIB/humanbrowser/captchas/pictures.py`, `LIB/docs/design.md`
- Modify: `LIB/humanbrowser/captchas/boxes.py` (the puzzle round loop), `recaptcha.py`, `hcaptcha.py` (puzzle fields), `LIB/README.md`
- Test: `LIB/tests/test_pictures.py`

**Interfaces:**
- Consumes: Task 6's `BoxCaptcha`, `Answer`, `Limits`, `Result`; Task 5's `ordered`, `first_answer`, `NoAnswer`, `Ask`; Task 4's `human.click`, `human.click_at`, `human.drag`.
- Produces:
  - `pictures.Grid` (frozen dataclass): `tiles: str`, `says: str`, `selected: str = "tileselected"`, `waiting: str = "td.rc-imageselect-dynamic-selected"`.
  - `pictures.squares(page, frame, ask, limits, *, grid: Grid) -> bool`, `pictures.picture(page, frame, ask, limits, *, canvas: str = "canvas", says: str = ".prompt-text") -> bool`.
  - `pictures.SQUARES`, `POINTS`, `MOVES` (schemas), `DRAG`, `ACROSS`: copied from `RB/backend/apply/puzzle.py:40-51`.
  - `RECAPTCHA`: `puzzle_frame=re.compile(r"/recaptcha/(api2|enterprise)/bframe")`, `answer=partial(pictures.squares, grid=Grid("td.rc-imageselect-tile", ".rc-imageselect-desc-wrapper"))`, `button="#recaptcha-verify-button"`, `order=(NEMOTRON, CLAUDE, GEMINI)`.
  - `HCAPTCHA`: `puzzle_frame=re.compile(r"hcaptcha\.com/.*frame=challenge")`, `answer=hcaptcha.answer` (tiles via `Grid(".task-grid .task", ".prompt-text")`, else `pictures.picture`), `button=".button-submit"`, `order=(GEMINI, CLAUDE, NEMOTRON)`.

- [ ] **Step 1: Write the failing tests** in `tests/test_pictures.py`

Copy the page builders and constants from `RB/tests/test_apply_puzzle.py:11-109` (`BFRAME`, `CHALLENGE`, `NEW_PICTURE`, `_squares_page`, `_picture_page`, `_grid_page`, `_host`). Turn its `Model` into `Scripted`, a callable `(picture, prompt, schema) -> dict` that records prompts and pictures and raises answers that are exceptions. Port every test in that file except `test_claude_code_is_asked_when_it_is_installed` (now in Task 5) with these changes:
- `_models(monkeypatch, Nemotron=Scripted(...), ...)` becomes `models=[Model("Nemotron", Scripted(...)), ...]` in the same order.
- `puzzle.solve(page)` becomes `said(captchas.clear(page, models=models, limits=QUICK))`, where `QUICK = Limits(settle_ms=300, show_ms=100)` and `said(results)` is `" ".join(r.describe() for r in results) if results else ""`. The expected strings stay the same.
- `browser.detect_challenge(page) == "captcha"` / `== ""` becomes `captchas.pending(page) != []` / `== []`.
- `LLMRequestError(...)` becomes `VisionError(...)`, and `puzzle.ROUNDS` becomes `Limits().rounds`.

Add:

```python
def test_answers_out_of_range_are_ignored(chromium):   # Review Focus 5
    models = [Model("Nemotron", Scripted({"squares": [0, 10, -1, "2", 2, 2, 6]}))]
    page = _squares(chromium)
    assert said(captchas.clear(page, models=models, limits=QUICK)) == "Solved the picture puzzle with Nemotron."

def test_a_callers_model_is_asked_after_the_kinds_own(chromium):
    mine = Scripted({"squares": [2, 6]})
    models = [Model("Mine", mine), Model("Nemotron", Scripted(VisionError("HTTP 500")))]
    page = _squares(chromium)
    assert said(captchas.clear(page, models=models, limits=QUICK)) == "Solved the picture puzzle with Mine."
```

- [ ] **Step 2: Run them to see them fail**

Run: `cd LIB && .venv/bin/pytest tests/test_pictures.py -q`
Expected: FAIL (`ImportError: humanbrowser.captchas.pictures`).

- [ ] **Step 3: Implement `pictures.py` and the round loop**

- `pictures.py` ports `RB/backend/apply/puzzle.py:89-189`: `_text`, `_numbered`, `_squares` (now `squares`, taking its selectors from `grid`), `_new_pictures` (waiting on `grid.waiting`), `_picture` (now `picture`) and `_point`. The constants become `limits` fields.
- `hcaptcha.answer` ports `_hcaptcha` (`puzzle.py:152-154`).
- `BoxCaptcha.clear`'s puzzle stage ports `solve` (`puzzle.py:204-239`) for this kind only:
  - the model order is `vision.ordered(tools.models, self.order, shift=wrong)`, and `ask` records `first_answer`'s name;
  - `NoAnswer` ends with None;
  - a `PlaywrightError` counts as nothing pressed, and the puzzle is looked at again;
  - solved means the puzzle closed and `self.boxes(page)` is empty, returning `Result(name, "puzzle", tuple(dict.fromkeys(answered)))`.

- [ ] **Step 4: Run the whole library suite**

Run: `cd LIB && .venv/bin/pytest -q`
Expected: all pass.

- [ ] **Step 5: Write `README.md` and `docs/design.md`**

`README.md`:
- installing it: `pip install -e`, then `playwright install chrome`, plus optional `sudo apt install xvfb`;
- `launch`/`attach` and `new_page`;
- `human`;
- `captchas.clear` and `from_env`'s environment variables (`NVIDIA_API_KEY`, `GEMINI_API_KEY`, `claude` on PATH);
- adding a kind: a `BoxCaptcha`, or the `Captcha` interface, then `register`;
- platforms: Linux complete, Windows groundwork (hidden runs are headless; stopping isn't graceful), others unsupported.

`docs/design.md` carries over the bot-checks design's Context, Design and Known limits sections, with paths renamed to the library's modules and Resume Builder specifics dropped.

- [ ] **Step 6: Check the library holds no Resume Builder knowledge**

Run: `cd LIB && grep -rniE "resume|APPLY_|GEMINI_MODEL" humanbrowser/`
Expected: no output.

- [ ] **Step 7: Commit**

```bash
cd LIB && git add -A && git commit -m "Picture puzzles solved by vision models; README and design notes"
```

---

### Task 8: Switch Resume Builder over

**Files (all under `RB`):**
- Modify: `tools/requirements.txt`, `tools/llm.py` (extract `gemini_models()`), `backend/apply/browser.py`, `backend/apply/driver.py`, `backend/apply/recorder.py:23,470-485,500-522`, `backend/apply/sites/{smartrecruiters,jobvite,successfactors,lever,recipe,greenhouse,comeet,generic,workday}.py` (imports only), `tests/conftest.py`, `README.md` (where it describes the bot-check code)
- Delete: `backend/apply/{chrome,human,captcha,puzzle}.py`, `tests/test_apply_{chrome,human,captcha,puzzle}.py`
- Test: `tests/test_apply_browser.py`

**Interfaces:**
- Consumes: `humanbrowser.launch`, `Session`, `lock_profile`, `ProfileBusy`, `StartFailed`, `humanbrowser.chrome.command`/`find`, `humanbrowser.human`, `humanbrowser.captchas.pending`/`clear`, `humanbrowser.vision.from_env`.
- Produces:
  - `browser.LOCK_FILE = "resume-builder.lock"`.
  - `browser.lock_profile(folder: Path) -> Lock` (raises `BrowserBusy(BUSY)`).
  - `browser.Browser` with the same `page(*, headed)` and `close()`.
  - `driver.solve_captcha(page: Page) -> str`, used by `PlaywrightSession.solve_captcha`.
  - `tools.llm.gemini_models() -> list[str]` (the list `make_client("gemini")` builds today from `GEMINI_MODEL`/`GEMINI_MODELS`).

- [ ] **Step 1: Install the library**

Add `-e ../humanbrowser` to `tools/requirements.txt` under the `playwright` line, with a comment: "bot checks: clean Chrome, human input, captchas (sibling repo)".
Run: `cd RB && .venv/bin/pip install -e ../humanbrowser`
Expected: `Successfully installed humanbrowser-0.1.0`.

- [ ] **Step 2: Write the failing tests** in `tests/test_apply_browser.py`

```python
def test_detect_challenge_sees_an_unticked_captcha_box(page):
    anchor = "https://www.google.com/recaptcha/api2/anchor?k=test&size=normal"
    page.route("**/recaptcha/api2/anchor**", lambda r: r.fulfill(content_type="text/html", body=(
        '<span id=recaptcha-anchor role=checkbox aria-checked=false style="display:block;width:28px;height:28px">'
        "</span>")))
    page.set_content(f'<iframe src="{anchor}" style="width:304px;height:78px;border:0"></iframe>')
    page.wait_for_load_state("load")
    assert browser.detect_challenge(page) == "captcha"

def test_solve_captcha_says_what_cleared_it(monkeypatch):
    monkeypatch.setattr(driver.captchas, "clear", lambda page, models: [Result("recaptcha", "puzzle", ("Nemotron",))])
    monkeypatch.setattr(driver.vision, "from_env", lambda gemini_models: [])
    assert driver.solve_captcha(None) == "Solved the picture puzzle with Nemotron."
    monkeypatch.setattr(driver.captchas, "clear", lambda page, models: None)
    assert driver.solve_captcha(None) == ""

@pytest.mark.browser
def test_a_chrome_you_closed_is_started_again(tmp_path, monkeypatch, site):
    # port of RB/tests/test_apply_chrome.py:97-114 (and its `site` fixture), reading the Chrome process as
    # shared._session.chrome.process
```

Run: `cd RB && .venv/bin/python -m pytest tests/test_apply_browser.py -q -k "captcha or closed"`
Expected: FAIL (`driver` has no `solve_captcha` function; `Browser` has no `_session`).

- [ ] **Step 3: Rewire the code**

- `browser.py`:
  - `lock_profile` wraps `humanbrowser.lock_profile(folder, LOCK_FILE)`.
  - `Browser` keeps `_playwright` across launches and holds `_session` (from `humanbrowser.launch(profile_dir(), headed=..., lock_file=LOCK_FILE, playwright=self._playwright)`). It restarts when `headed` changes or `not self._session.alive()`, and denies downloads on `self._session.browser` as today. `ProfileBusy` becomes `BrowserBusy(BUSY)`.
  - `detect_challenge` uses `captchas.pending(page)`.
- `driver.py`: `solve_captcha(page)` returns `" ".join(r.describe() for r in results)` from `captchas.clear(page, models=vision.from_env(gemini_models=llm.gemini_models()))`, or `""` for None.
- `recorder.py`: `chrome.command(profile, headed=True, debug=False, url=url)` and `chrome.find().channel` from `humanbrowser.chrome`; `os.close(lock)` becomes `lock.release()`.
- Sites: `from humanbrowser import human`.
- `tests/conftest.py`: patch `humanbrowser.vision.CLAUDE_COMMAND`.
- `tools/llm.py`: `make_client("gemini")` uses the new `gemini_models()`.
- `README.md`: point to the library for the bot-check code.
- Delete the four modules and their four test files.

- [ ] **Step 4: Run the whole suite**

Run: `cd RB && make db && .venv/bin/python -m pytest -q`
Expected: all pass (Postgres up; browser tests run).

- [ ] **Step 5: Check nothing imports the old modules**

Run: `cd RB && grep -rnE "backend\.apply import .*\b(chrome|captcha|puzzle|human)\b|backend\.apply\.(chrome|captcha|puzzle|human)" --include=*.py .`
Expected: no output.

- [ ] **Step 6: Commit** (only these files; the feed changes stay unstaged)

```bash
cd RB && git add tools/requirements.txt tools/llm.py backend/apply README.md tests/conftest.py tests/test_apply_browser.py \
  tests/test_apply_chrome.py tests/test_apply_human.py tests/test_apply_captcha.py tests/test_apply_puzzle.py
git commit -m "Auto-apply: bot-check code now comes from the humanbrowser library"
```

---

### Task 9: Trim picture support out of `tools/llm.py`

**Files:**
- Modify: `RB/tools/llm.py` (remove `_b64` and the `images` parameters of `GeminiClient.complete_json`, `GroqClient._body`/`complete_json`, `NvidiaClient._body`, `ClaudeCodeClient.complete_json`, `_content` and `call_json`; `ClaudeCodeClient` itself stays)
- Modify: `RB/tests/test_gemini.py` (drop `test_gemini_sends_pictures_after_the_text`), `RB/tests/test_nvidia.py` (drop `test_nvidia_sends_pictures_after_the_text`; keep `test_text_only_requests_are_unchanged`), `RB/tests/test_claude_code.py` (`ask()` sends no pictures)

**Interfaces:**
- Produces: `call_json(client, *, system, user, schema, max_tokens=16000) -> tuple[dict, dict]` and `complete_json(*, system, user, schema, max_tokens)` on every client, with no `images`.

- [ ] **Step 1: Update the Claude Code test** so `ask(run)` passes no pictures and the message is text only:

```python
    assert message["message"]["content"] == [{"type": "text", "text": "Where?"}]
```

This is a removal, so there is no failing test to write first: the updated test passes before and after, and Step 2's grep is what proves the pictures are gone.

- [ ] **Step 2: Confirm nothing else sends pictures**

Run: `cd RB && grep -rnE "images=|images\b" --include=*.py backend tools tests`
Expected: matches only in `tools/llm.py` and the two picture tests to drop.

- [ ] **Step 3: Remove the picture code and the two picture tests**

- [ ] **Step 4: Run the whole suite**

Run: `cd RB && .venv/bin/python -m pytest -q`
Expected: all pass.

- [ ] **Step 5: Commit**

```bash
cd RB && git add tools/llm.py tests/test_gemini.py tests/test_nvidia.py tests/test_claude_code.py
git commit -m "LLM clients: picture support moved to humanbrowser"
```

---

### Task 10: `claude -p` replaces Bedrock in the LLM layer

**Files:**
- Modify: `RB/tools/llm.py` (constants, `LLMUnavailable` docstring, module docstring, `ClaudeCodeClient`, `make_client`, `call_json`, `PRICES`/`prices_for`, `_STOP_ERRORS`, `classify_parts`' error handling; `import anthropic` removed)
- Modify: `RB/tools/requirements.txt` (drop `anthropic[bedrock]`)
- Modify: `RB/tests/fake_llm.py`, `RB/tests/test_llm.py`, `RB/tests/test_claude_code.py`, `RB/tests/test_apply_ai.py:26`, `RB/tests/test_generate.py:74`, `RB/tests/conftest.py` (drop `AWS_BEARER_TOKEN_BEDROCK` and `AWS_REGION`; set `tools.llm.CLAUDE_COMMAND` to `"claude-is-not-called-in-tests"` beside the library's patch, so no test reaches the real `claude`)

**Interfaces:**
- Produces:
  - `MODEL = "claude-opus-5-5"`, `FALLBACK_MODEL = "claude-opus-4-8"`, `EFFORT = "medium"`, `CLAUDE_COMMAND = "claude"`.
  - `ClaudeCodeClient(command: str = CLAUDE_COMMAND, timeout: int = 600, run=subprocess.run, model: str = MODEL, effort: str = EFFORT, fallback_model: str = FALLBACK_MODEL)`, with attribute `.model`; `complete_json(*, system, user, schema, max_tokens) -> tuple[dict, dict]`, whose usage dict includes `"model": self.model`.
  - `make_client(provider: str = "claude")`: `"claude"` → `ClaudeCodeClient(shutil.which(CLAUDE_COMMAND))`, or `LLMUnavailable("Claude Code is not set up: `claude` was not found on the PATH. Install Claude Code and sign in.")`. Any other unknown provider raises `LLMUnavailable(f"Unknown AI provider: {provider}")`.
  - `call_json(client, *, system, user, schema, max_tokens=16000)` always calls `client.complete_json(...)`.
  - `prices_for(model)`: models starting with `claude-` → `PRICES["claude-subscription"]` (all zeros).
  - `tests/fake_llm.FakeClient(replies)`: `complete_json(*, system, user, schema, max_tokens)`; records each call in `.calls` as `{"system", "user", "schema", "max_tokens"}`; replies as today (dict → returned with usage `{"input_tokens": 100, "output_tokens": 50, "cache_read_input_tokens": 0, "cache_creation_input_tokens": 0}`; exception → raised; callable → called with the recorded call; `(reply, "max_tokens")` → `LLMTruncated`; `(reply, "refusal")` → `LLMRefused`; `Raw` text → `LLMMalformed` when it isn't JSON).

- [ ] **Step 1: Write the failing tests**

In `tests/test_claude_code.py`:
- drop the `"Not logged in"` case from `test_a_request_claude_cannot_answer_fails`;
- in `test_claude_gets_the_text_and_pictures_and_answers_in_the_schema` (rename it `test_claude_gets_the_text_and_answers_in_the_schema`), add:

```python
    assert cmd[cmd.index("--model") + 1] == "claude-opus-5-5" and cmd[cmd.index("--effort") + 1] == "medium"
    assert cmd[cmd.index("--fallback-model") + 1] == "claude-opus-4-8" and usage["model"] == "claude-opus-5-5"
```

and add:

```python
@pytest.mark.parametrize("says", ["Not logged in · Please run /login", "Claude AI usage limit reached|1766000000"])
def test_signed_out_or_out_of_usage_stops_the_run(says):
    with pytest.raises(LLMStop):
        ask(Run(result(is_error=True, subtype="success", result=says)))
```

In `tests/test_llm.py`:
- replace `test_make_client_without_env_raises` and `test_call_json_sends_model_effort_schema_and_cache_control` with the three tests below;
- in `test_auth_error_midrun_keeps_finished_batches`, raise `LLMStop("Not logged in")` in place of the `anthropic.AuthenticationError`, and drop the `anthropic`/`httpx2` imports;
- in `test_estimate_counts_uncached`, pass `model="gemini-3.5-flash"` for its `usd > 0` check and add `assert estimate(rows, mini_profile(), KWS, JsonlCache(tmp_path / "c.jsonl"), batch_size=2)["usd"] == 0`;
- the helpers at lines 77 and 84 and the reads at lines 179 and 240 use `call["user"]` / `client.calls[0]["user"]` in place of `["messages"][0]["content"]`.

```python
def test_make_client_without_claude_code_raises(monkeypatch):
    monkeypatch.setattr(llm.shutil, "which", lambda name: None)
    with pytest.raises(LLMUnavailable, match="claude"):
        make_client("claude")

def test_make_client_claude_runs_claude_code(monkeypatch):
    monkeypatch.setattr(llm, "CLAUDE_COMMAND", "claude")
    monkeypatch.setattr(llm.shutil, "which", lambda name: f"/usr/bin/{name}")
    c = make_client("claude")
    assert isinstance(c, ClaudeCodeClient) and c.command == "/usr/bin/claude" and c.model == "claude-opus-5-5"

def test_call_json_asks_the_clients_complete_json():
    client = FakeClient([{"ok": True}])
    data, usage = call_json(client, system="SYS", user="USR", schema={"type": "object"})
    assert data == {"ok": True} and usage["input_tokens"] == 100
    assert client.calls == [{"system": "SYS", "user": "USR", "schema": {"type": "object"}, "max_tokens": 16000}]
```

`tests/test_apply_ai.py:26` and `tests/test_generate.py:74` read `c["user"]` in place of `c["messages"]`.

Run: `cd RB && .venv/bin/python -m pytest tests/test_claude_code.py tests/test_llm.py -q`
Expected: FAIL (no `--model` flag; `make_client("claude")` falls through to Bedrock).

- [ ] **Step 2: Rewrite `tests/fake_llm.py`** to the `FakeClient` interface above (docstring: a fake client answering through `complete_json`, as every real client does).

- [ ] **Step 3: Implement the changes in `tools/llm.py`**

- `ClaudeCodeClient` adds `--model`, `--effort` and `--fallback-model` after `-p`'s existing flags.
- An error result whose text matches `re.compile(r"not logged in|/login|usage limit|limit reached", re.I)` raises `LLMStop`; anything else stays `LLMRequestError`.
- `make_client` loses the Bedrock branch, `call_json` loses its Bedrock branch, and `_STOP_ERRORS` and the `classify_parts` `except` drop the `anthropic` types.
- `PRICES` drops `"anthropic.claude-opus-5-5"` and gains `"claude-subscription"`. `prices_for` falls back to Gemini's prices for models it doesn't know.
- The module docstring names Claude Code in place of Bedrock.

- [ ] **Step 4: Remove the SDK** and check nothing imports it

Run: `cd RB && sed -i '/^anthropic\[bedrock\]$/d' tools/requirements.txt && .venv/bin/pip uninstall -y anthropic && grep -rnE "import anthropic|from anthropic" --include=*.py backend tools tests`
Expected: `Successfully uninstalled anthropic-…`, then no grep output.

- [ ] **Step 5: Run the whole suite**

Run: `cd RB && .venv/bin/python -m pytest -q`
Expected: all pass, except `tests/test_build.py::test_llm_without_credentials_exits_2`, which still asks for `"bedrock"` (fixed in Task 11).

- [ ] **Step 6: Commit**

```bash
cd RB && git add tools/llm.py tools/requirements.txt tests/fake_llm.py tests/test_llm.py tests/test_claude_code.py \
  tests/test_apply_ai.py tests/test_generate.py tests/conftest.py
git commit -m "LLM: Claude through claude -p replaces Claude on Bedrock"
```

---

### Task 11: The app around the Claude provider

**Files:**
- Modify: `RB/backend/api/settings.py:20-21,44-48` (provider list and readiness), `RB/frontend/src/lib/labels.ts:26-29`, `RB/frontend/src/pages/SettingsPage.tsx:70`, `RB/tools/build_components.py:9,42`, `RB/tests/test_build.py:112-113`, `RB/tests/test_api.py:301`, `RB/.env.example`, `RB/README.md:182,191`
- Create: `RB/backend/migrations/versions/20261217_<new id>_claude_provider.py` (revises `a7c3e1f04b25`)
- Test: `RB/tests/test_migrations.py`

**Interfaces:**
- Consumes: Task 10's `make_client("claude")`, `CLAUDE_COMMAND`.
- Produces:
  - `settings.PROVIDERS = {"gemini": ("GEMINI_API_KEY",), "groq": ("GROQ_API_KEY",), "nvidia": ("NVIDIA_API_KEY",), "claude": ()}`.
  - `settings.provider_ready(name: str) -> bool`: every key set, and for `"claude"` `shutil.which(llm.CLAUDE_COMMAND)` found.
  - `/api/meta`'s `providers` keeps the shape `{name: bool}`.

- [ ] **Step 1: Write the failing tests**

```python
# tests/test_migrations.py
def test_the_claude_migration_renames_a_saved_bedrock_choice(db):
    module = importlib.import_module("backend.migrations.versions.20261217_<new id>_claude_provider")
    for saved, after in (("bedrock", "claude"), ("gemini", "gemini")):
        store.put_doc("llm_provider", saved)
        with db.begin() as c, Operations.context(MigrationContext.configure(c)):
            module.upgrade()
        assert store.get_doc("llm_provider") == after
```

In `tests/test_build.py::test_llm_without_credentials_exits_2`, the Bedrock case becomes:

```python
    result = _build(tmp_path, root, llm=True, provider="claude", **_status_kwargs())
    assert result.exit_code == 2 and "claude" in result.report
```

In `tests/test_api.py:301`, `set(meta["providers"]) == {"gemini", "groq", "nvidia", "claude"}`, plus:

```python
def test_claude_is_ready_when_claude_code_is_installed(monkeypatch):
    monkeypatch.setattr(settings.shutil, "which", lambda name: "/usr/bin/claude")
    assert settings.provider_ready("claude")
    monkeypatch.setattr(settings.shutil, "which", lambda name: None)
    assert not settings.provider_ready("claude")
```

Run: `cd RB && .venv/bin/python -m pytest tests/test_migrations.py tests/test_build.py tests/test_api.py -q`
Expected: FAIL (no migration; `"claude"` is not a `--provider` choice; no `provider_ready`).

- [ ] **Step 2: Implement**

- **The migration's `upgrade()`:** `UPDATE documents SET value = '"claude"'::json WHERE key = 'llm_provider' AND value::text = '"bedrock"'`. The column is `JSON`, which has no `=`, hence the cast. `downgrade()` does the reverse.
- **`settings.py`:** the `PROVIDERS` map and `provider_ready` as above, with `/meta` using `provider_ready`.
- **`labels.ts`:** `PROVIDERS = ['gemini', 'groq', 'nvidia', 'claude']`, and the label `claude: 'Claude (Claude Code)'`.
- **`SettingsPage.tsx:70`:** for `claude`, show "installed" or "claude not found" in place of "key set" or "no key in .env".
- **`build_components.py`:** the `--provider` choices and the usage line name `claude`.
- **`.env.example`:** drop the two AWS lines, and add `# Claude: install Claude Code and sign in (claude on PATH); no key needed`.
- **`README.md`:** name "Claude (Claude Code, `claude -p`)" where it names Bedrock.

- [ ] **Step 3: Run everything**

Run: `cd RB && .venv/bin/alembic upgrade head && .venv/bin/python -m pytest -q && npm --prefix frontend run build && npm --prefix frontend test -- --run`
Expected: the migration applies; all Python tests pass; the frontend builds and its tests pass.

- [ ] **Step 4: Check no Bedrock is left**

Run: `cd RB && grep -rniE "bedrock|AWS_BEARER|AWS_REGION" --include=*.py --include=*.ts --include=*.tsx --include=*.txt --include=*.example --include=README.md . | grep -v node_modules | grep -v migrations/versions | grep -v tests/test_migrations.py`
Expected: no output.

- [ ] **Step 5: Commit**

```bash
cd RB && git add backend/api/settings.py backend/migrations/versions frontend/src/lib/labels.ts \
  frontend/src/pages/SettingsPage.tsx tools/build_components.py tests/test_build.py tests/test_api.py \
  tests/test_migrations.py .env.example README.md
git commit -m "Settings and tools: Claude (Claude Code) in place of Claude on Bedrock"
```

---

### Task 12: Live check

**Files:** none changed; throwaway scripts in the session's scratchpad.

- [ ] **Step 1: Run the library's network tests**

Run: `cd LIB && .venv/bin/pytest -m network -q`
Expected: the three real boxes (reCAPTCHA, hCaptcha and Turnstile test keys) are clicked and answered.

- [ ] **Step 2: Solve the demo puzzles through Resume Builder's path**

With Resume Builder's `.env` loaded (`set -a; . RB/.env; set +a`), a script on RB's venv loops 3 times per page:
- it builds `browser.Browser().page(headed=False)`;
- it opens `https://www.google.com/recaptcha/api2/demo` or `https://accounts.hcaptcha.com/demo`;
- it calls `driver.solve_captcha(page)` and records the returned text and the time.

Expected: reCAPTCHA solved in most tries and hCaptcha in some, in line with the measured results in the bot-checks design's Known limits. Every success has a non-empty description, and no unsolved try returns text.

- [ ] **Step 3: Ask Claude through the app's provider once**

Run: `cd RB && .venv/bin/python -c "from tools.llm import make_client, call_json; print(call_json(make_client('claude'), system='Answer in JSON.', user='Name one primary color.', schema={'type': 'object', 'properties': {'color': {'type': 'string'}}, 'required': ['color'], 'additionalProperties': False}))"`
Expected: a reply like `({'color': 'red'}, {..., 'model': 'claude-opus-5-5'})`.

- [ ] **Step 4: Report the numbers** to the user, beside the bot-checks design's measured ones. Nothing is committed.
