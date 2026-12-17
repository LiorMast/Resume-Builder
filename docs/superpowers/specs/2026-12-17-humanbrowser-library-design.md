# humanbrowser: the bot-check code as a library — design

Drafted 2026-12-17. Moves the code described in `2026-12-16-bot-checks-design.md` out of Resume Builder into a library
of its own. That document stays the record of why each trick is there and what was measured; this one says how the code
is cut apart and what the library offers.

## Intent

Resume Builder gets its browser past bot checks with about 630 lines in `backend/apply/`: a clean Chrome launch with a
hidden screen (`chrome.py`), Playwright attached over DevTools (`browser.Browser`), human-paced input (`human.py`),
captcha boxes (`captcha.py`) and picture puzzles solved by vision models (`puzzle.py`). Other projects should be able to
import this. The library is to be as modular and general as it can be **without losing any of its effectiveness**: the
command lines, timings, model orders and retry rules that were measured to work stay the defaults.

Asked for besides the move:

- **Attach to a browser the library didn't start.**
- **Groundwork for Windows**, so it can be made to work there later without reshaping the library.
- **Room for more captcha methods** in the future.

## Goals, non-goals, anti-goals

- **Goals:**
  - A library, `humanbrowser`, in its own repository, that Resume Builder imports in place of its own copies.
  - Each part usable alone: the Chrome launcher needs no Playwright; human input, captchas and puzzles need only a
    Playwright `Page`, wherever it came from.
  - `launch()` starts the stealthy Chrome and attaches; `attach()` connects to a Chrome someone else started.
  - Everything that differs by operating system sits behind one platform interface, with Linux complete and a Windows
    implementation of what can be done without a Windows machine.
  - A captcha kind is one module implementing one interface. A new kind, or a new way of clearing one, doesn't touch
    the others.
  - Built-in vision clients (Gemini, NVIDIA Nemotron, Claude Code) so puzzles work with nothing but keys, plus any
    caller-supplied model.
- **Non-goals:**
  - An async API. Everything stays on Playwright's sync API, as today.
  - Drivers other than Playwright (Selenium, raw DevTools), and browsers other than Chrome/Chromium.
  - Working hidden runs on Windows, and macOS support of any kind.
  - New captcha kinds or solving methods: this makes room for them, it doesn't add any.
  - Publishing to PyPI.
  - Moving the Chrome-fingerprinted HTTP fetch in `backend/feed/boards.py` (four lines around `curl_cffi`): it stays.
- **Anti-goals (failure even if it technically works):**
  - Any change to what Resume Builder's browser does: the same command lines, the same clicks, the same model order,
    the same limits. Its tests pass, and its captcha behaviour is the measured one.
  - Losing the sign-ins saved in Resume Builder's browser profile.
  - A captcha that didn't clear reported as cleared.
  - Anything but the puzzle's picture and its instruction going to a model.
  - Resume Builder knowledge in the library: its profile folder, its environment variable names, its log wording.

## Approaches considered

1. **Separate layers, with a captcha plug-in interface (chosen).** Platform → launcher → session → human input →
   captchas → vision models, each depending only on the ones before it. Captcha kinds implement one small interface
   and sit in a registry. The three requirements become seams rather than special cases.
2. **The same, but driver-agnostic** (an adapter layer so Selenium or raw DevTools could drive it). Rejected: far more
   code for drivers nobody uses yet, and the input and frame logic relies on Playwright's frame elements and
   page-wide coordinates.
3. **Move the files nearly as they are**, adding `attach()` and Windows paths. Rejected: captcha kinds stay spread over
   three tables in two files (`WIDGETS`, `PUZZLES`, `SHAPES`), and other projects would change timeouts or models by
   patching module globals.

## Decided

- Approach 1.
- **Attach** to a browser the library didn't start; **Windows groundwork**; **room for future captcha methods**.

Calls made in writing this up (not discussed): the library's name and location; sync only; "captcha methods" read as
both new captcha kinds and new ways of clearing them; Windows stopping Chrome ungracefully for now; the lock file
keeping its old name in Resume Builder; picture support leaving `tools/llm.py`.

Added 2026-12-17, after the plan: `ClaudeCodeClient` stays in Resume Builder, and `claude -p` replaces Claude on
Bedrock as the app's Claude provider (see the last section).

## The library

**Where:** its own git repository at `~/Documents/Code_Projects/humanbrowser`, package `humanbrowser`, built with a
`pyproject.toml` (Python ≥ 3.10). Dependencies: `playwright` and `pillow`. The vision clients use the standard library
only.

```
humanbrowser/
  __init__.py          launch, attach, Session, ProfileBusy, StartFailed (the common entry points)
  platforms/
    __init__.py        Platform interface, current()
    linux.py
    windows.py
  chrome.py            finding Chrome, its command line, starting and stopping it (no Playwright)
  session.py           Session: launch() and attach()
  human.py             pointer and keys at a person's pace
  captchas/
    __init__.py        Captcha interface, Tools, Result, the registry, pending(), clear()
    boxes.py           BoxCaptcha: the shared "click the box, solve the puzzle it turns into" kind
    pictures.py        the puzzle answerers: numbered squares, a picture to click, a piece to drag
    recaptcha.py
    hcaptcha.py
    turnstile.py
  vision/
    __init__.py        Model, the fallback chain, from_env()
    gemini.py
    openai.py          OpenAI-style endpoints; nemotron() is NVIDIA's preset
    claude_code.py
tests/
docs/design.md         why each trick is there and what was measured (from the bot-checks design)
```

### Platforms

`platforms.current()` returns the platform for `sys.platform`: `Linux` for `linux`, `Windows` for `win32`, else it
raises `StartFailed("… isn't supported yet")`. A platform answers everything that differs by operating system:

| | Linux (complete, as today) | Windows (groundwork, untested) |
|---|---|---|
| `chrome_paths()` | `/opt/google/chrome/chrome` | `%ProgramFiles%`, `%ProgramFiles(x86)%` and `%LocalAppData%` `\Google\Chrome\Application\chrome.exe` |
| `chrome_version(path)` | `chrome --version` | the version-named folder beside `chrome.exe` (`--version` prints nothing there) |
| `ua_platform` | `X11; Linux x86_64` | `Windows NT 10.0; Win64; x64` |
| `sandbox_args(google_chrome)` | `--no-sandbox` for Playwright's Chromium only (AppArmor) | none |
| `hidden_screen(width, height)` | an Xvfb screen, as today, or None | None: hidden runs are headless |
| `headless_args()` | `--use-angle=gl-egl` | `--use-angle=d3d11` |
| `stop(proc, wait)` | SIGTERM, then kill after `wait` | terminate (not graceful: Chrome may not save cookies; a known gap) |
| `lock(path)` | `fcntl.flock` | `msvcrt.locking` |

A hidden screen is a small object: `env` (the variables Chrome runs with, `DISPLAY=:N`), `args`
(`--ozone-platform=x11`, `--window-position=0,0`, `--use-angle=vulkan`) and `close()`, which stops it and waits for it.
A future Windows hidden screen (a desktop of its own, say) fills in the same three. The Xvfb details stay exactly as in
the bot-checks design (`-displayfd`, reading to the newline, `-terminate`, stopping a screen whose Chrome never reached
it).

Finding Chrome falls back to Playwright's Chromium, asked in a child process, on every platform.

### Chrome

`chrome.py` holds what `backend/apply/chrome.py` does today, with the operating-system parts taken from the platform
and the module globals turned into an `Options` dataclass:

- `Options`: `executable` (None = find it), `width`/`height` (1366×768), `extra_args`, `start_wait` (15 s),
  `stop_wait` (10 s).
- `find() -> Found(path, channel)`: cached; `channel` is `"chrome"` for Google Chrome, else `""`.
- `command(profile, *, headed, debug, url="about:blank", screen=None, options=Options()) -> list[str]`: the same
  command lines as today, byte for byte on Linux.
- `start(profile, *, headed, options=Options()) -> Chrome`: starts it with its DevTools port open. `Chrome` holds the
  process, its hidden screen and its DevTools address, and has `stop()`. This replaces the module-wide
  `_screens` dictionary: a Chrome owns its screen, so several can run at once.
- `StartFailed` as today; a profile another Chrome has open raises `ProfileBusy` (a `StartFailed`), so callers no
  longer match on `IN_USE` text.

### Session: launching and attaching

```python
s = humanbrowser.launch(profile, headed=False)      # starts Chrome (on a hidden screen when it can), attaches
s = humanbrowser.attach("http://127.0.0.1:9222")    # a Chrome someone else started with a DevTools port
page = s.new_page()
s.browser, s.context                                  # Playwright's own objects, for anything else
s.close()
```

- Both take an optional `playwright` (a started sync Playwright) so a caller who keeps one across sessions, as Resume
  Builder does, can pass it; otherwise the session starts and stops its own.
- Both use the browser's own first context: no viewport emulation, no new context.
- `launch(profile, *, headed, options=Options(), lock_file="humanbrowser.lock", playwright=None)` holds the profile
  lock (`humanbrowser.lock_profile(folder, lock_file)`, usable alone, as the recorder needs) and `close()` lets go of
  Chrome, stops it and releases the lock. A lock another process holds raises `ProfileBusy`, as a profile another
  Chrome has open does: one exception for "someone else has this profile".
- `attach()` owns nothing: `close()` only disconnects. The library can't change how that browser was started, so if it
  carries automation switches, sites will see them; this is said in its docstring.
- Not in the session: denying downloads, the profile's location. Those are the caller's choices (Resume Builder keeps
  doing both).
- Everything below the session takes a Playwright `Page`, so a page from any Playwright browser works with human
  input, captchas and puzzles.

### Human input

`human.py` as today: `move`, `click`, `click_at`, `drag`, `type_keys`, with the same curves, pauses and the fallback to
Playwright's click when a person couldn't hit the element. Two changes:

- The pauses and limits become a `Pace` dataclass (defaults = today's numbers) that each function takes as an optional
  `pace=`.
- The cookie-notice closer keeps its behaviour; its "close" words (English and Hebrew today) become a public
  `CLOSE_WORDS` pattern a caller may replace.

### Captchas

The interface every kind implements:

```python
class Captcha(Protocol):
    name: str
    def pending(self, page: Page) -> list[Frame]: ...         # what of it the page shows that isn't cleared
    def clear(self, page: Page, tools: Tools) -> Result | None: ...  # try to clear it; None when it couldn't
```

- `Tools` is what a kind may use to clear itself: today `models` (the vision models) and `limits`. A new way of
  clearing captchas (audio transcription, a solving service) arrives as a new field here and is used only by the kinds
  that want it.
- `Result(kind, how, models)`: `how` is `"box"` or `"puzzle"` today; `models` names the models that answered.
  `describe()` gives an English sentence; Resume Builder words its own log line from it.
- The registry is an ordered list, built-ins first. `captchas.register(kind)` adds one from outside the library.
- `captchas.pending(page)` is every registered kind's pending frames. `captchas.clear(page, models=None,
  limits=Limits())` clears each kind with something pending and returns the results, or None when anything is still
  pending afterwards. `models=None` means `vision.from_env()`.
- **Adding a kind** is a module under `captchas/` (or the caller's own code) and one line in the registry. A kind that
  is "a box that may become a picture puzzle" is a `BoxCaptcha`; anything else (a slider, press-and-hold, a text
  picture) implements the interface itself, using `human` and `vision`.

`BoxCaptcha` is a dataclass carrying what today sits in `WIDGETS`, `PUZZLES` and `SHAPES`:

- the box's frame address (regex) and the box (a selector, or a click offset for boxes in closed shadow roots);
- how a box counts as ticked (`aria-checked=true`, or Turnstile's response token);
- its puzzle's frame address, the puzzle answerer, the button, and the model order.

Its `clear()` is today's `click_boxes` then `puzzle.solve`, per kind: click the box, wait up to `Limits.solve_wait`
(10 s) for the tick or a puzzle; then the round loop exactly as today (a wrong round lets the next model lead, Next and
Skip don't count, `rounds` 4, `steps` 12, `looks` 4, an answer that changes under it is looked at again, solved means
the puzzle closed and the box ticked). The three built-ins are three `BoxCaptcha` instances: reCAPTCHA (squares;
Nemotron, Claude, Gemini), hCaptcha (tiles, else a picture to click or a piece to drag; Gemini, Claude, Nemotron),
Turnstile (box only, at 28 px from the frame's left).

`pictures.py` holds the answerers shared by kinds: `squares(…)` (numbered screenshot, "none left" re-looks),
`picture(…)` (click points or drag moves in thousandths), with the selectors as arguments, as `_squares` already
takes them.

### Vision models

- `Model(name, ask)`, where `ask(picture: bytes, prompt: str, schema: dict) -> dict` and failure is any
  `VisionError`, `ValueError` or `OSError`. Any callable of that shape is a model, so a caller can plug in their own.
- Built-in clients, moved from `tools/llm.py` with only what puzzles use:
  - `gemini.Gemini(key, models=FREE_MODELS, timeout=30)`: no retries; a busy model (HTTP 503), one out of quota
    (daily 429, 404) or one with no reply passes at once to the next model on the key.
  - `openai.OpenAICompatible(url, key, model, …)` and `openai.nemotron(key)`: Nemotron Omni with reasoning off,
    NVIDIA's sampling, the schema in the system prompt, `<think>` blocks and code fences stripped.
  - `claude_code.ClaudeCode(command="claude", timeout=30)`: `claude -p` with no tools, MCP servers, settings, commands
    or saved session, the picture in a streamed JSON message.
- `vision.from_env(gemini_models=None)`: the models set up here, by name: `Nemotron` with `NVIDIA_API_KEY`, `Claude`
  with `claude` on the PATH, `Gemini` with `GEMINI_API_KEY`. New clients each call, so a model passed over is tried
  again at the next puzzle (as today).
- A kind's model order names models; models it doesn't name go after the ones it does, in the order given.

## Resume Builder after the move

- `requirements.txt` gains `-e ../humanbrowser`.
- Deleted: `backend/apply/chrome.py`, `human.py`, `captcha.py`, `puzzle.py`, and the tests that move with them.
- `browser.Browser` keeps its interface and becomes a thin wrapper over `humanbrowser.launch` (keeping one Playwright
  across launches, denying downloads, mapping `ProfileBusy` to its `BrowserBusy`). `profile_dir()` and `has_display()`
  stay.
- `lock_profile` comes from the library. **The lock file keeps its name, `resume-builder.lock`** (the app passes
  `lock_file=`), so a running old copy and a new one still exclude each other.
- Fillers, recipes and the recorder import `human` from `humanbrowser`.
- `detect_challenge` uses `humanbrowser.captchas.pending(page)`.
- `PlaywrightSession.solve_captcha` calls `captchas.clear` with `vision.from_env(...)`, passing the Gemini model list
  the app already reads from `GEMINI_MODEL`/`GEMINI_MODELS`, and turns the results into today's log lines ("Clicked
  the captcha box, and it cleared." / "Solved the picture puzzle with Nemotron.").
- The recorder builds the sign-in window with `humanbrowser.chrome.command(...)` and the codegen channel with
  `chrome.find().channel`.
- `tools/llm.py` loses the `images=` parameter: only `puzzle.py` sent pictures. Its picture tests move to the library.
  `ClaudeCodeClient` stays: it becomes the app's Claude provider (next section).
- `tests/conftest.py` points its "never call Claude in tests" patch at the library.

## Testing

- **The library** takes the existing tests with it, rewritten against the new API: `test_chrome.py`
  (`test_apply_chrome.py`), `test_human.py`, `test_captchas.py` (the stand-in widgets at the real addresses, the
  network-marked real widgets), `test_pictures.py` (`test_apply_puzzle.py`), and copies of the picture parts of
  `test_gemini.py`, `test_nvidia.py`, `test_claude_code.py` (Resume Builder keeps `test_claude_code.py` for its own
  client). Same `browser` and `network` markers.
- **New:**
  - `attach()` to a Chrome started outside the library (by `chrome.start`, with its DevTools address) gives working
    pages, and `close()` leaves that Chrome running.
  - Two hidden Chromes at once each get their own screen, and each screen ends with its own Chrome.
  - The Windows platform, run on Linux with its paths and environment faked: the Chrome paths it looks in, the version
    read from the folder name, its user agent, no `--no-sandbox`, and a hidden run that is headless with
    `--use-angle=d3d11`.
  - A caller-registered kind is found by `pending()` and cleared by `clear()`.
  - A caller-supplied model is asked, and a kind's order puts unnamed models last.
- **Resume Builder:** its whole suite passes. The Linux command lines are asserted unchanged against today's (the
  existing assertions, kept).
- **By hand, once:** a hidden run against the reCAPTCHA and hCaptcha demo pages through Resume Builder, to see the
  behaviour is the measured one.

## Left to the builder

- The order of the work, and whether Resume Builder switches over in one commit or module by module.
- The library's README, and how much of the bot-checks design moves into its `docs/design.md`.
- Internal names and helper functions not named above.
- Its git history starts fresh; its first commit names the Resume Builder commit it came from.

## Resume Builder's Claude provider: `claude -p` replaces Bedrock

Added and approved 2026-12-17. Separate from the library, on the same branch, after the library's tasks (both touch
`tools/llm.py`).

- **The provider is named `"claude"`** in place of `"bedrock"`: the settings API's provider list, the Settings page and
  the AI provider pickers ("Claude (Claude Code)"), and `build_components --provider`. It counts as set up when
  `claude` is on the PATH, not when AWS variables are set; the Settings page says "installed" or "claude not found"
  for it, where the others say whether their key is set. A migration rewrites a saved `"bedrock"` choice to
  `"claude"`.
- **Bedrock's settings carry over as flags:** `ClaudeCodeClient` runs `claude -p` with `--model claude-opus-5-5`,
  `--effort medium` and `--fallback-model claude-opus-4-8`, besides the flags it has today (no tools, MCP servers,
  settings files, commands or saved session). Its `.model` is `claude-opus-5-5`, so cached verdicts stay keyed by
  model. `max_tokens` has no `claude -p` flag and is not sent.
- **The `anthropic` SDK goes:** `anthropic[bedrock]` in the requirements, `call_json`'s Bedrock branch (every client
  now answers through `complete_json`), `AnthropicBedrockMantle` and its refusal-fallback middleware, the SDK's error
  types in the classification loop, and the AWS variables in settings, tests and `.env.example`.
- **Errors:** "not logged in" and "usage limit reached" replies stop the run (`LLMStop`), as an expired key does
  today; any other failure fails only that request (`LLMRequestError`).
- **Cost shows as $0:** `claude -p` runs on the Claude subscription, so its models are priced like the Groq and NVIDIA
  free tiers.
- **Tests:** the fake Bedrock client (`tests/fake_llm.py`) becomes a fake `complete_json` client with the same scripted
  replies (a reply with stop reason `max_tokens` or `refusal` raises `LLMTruncated` or `LLMRefused`, as `call_json`
  did). It records each call as `system`, `user`, `schema` and `max_tokens`, and the few helpers that read the
  recorded calls read `user` instead of Bedrock's `messages`. Bedrock-only tests become tests of the `claude -p`
  command line.
- **Not shared with the library:** Resume Builder's text client and the library's picture client both run
  `claude -p` (about 30 similar lines). The library can't depend on Resume Builder, and a resume tool's text client
  shouldn't depend on a browser library.
