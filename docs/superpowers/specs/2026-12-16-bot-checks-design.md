# Auto-apply: passing bot checks — design

Approved 2026-12-16; picture puzzles added the same day. Extends `2026-12-10-auto-apply-design.md`. References: SeleniumBase (its stealthy Playwright
mode and captcha clicking) and CloakBrowser (kept as the fallback).

## Context

Applications were being turned away by bot checks. Comeet application #29 failed at Submit with "session verification
failed due to a human check error". Comeet pages load an invisible reCAPTCHA that scores the browser. Nothing shows on
screen, so the "a person solves it" flow could not help.

The app's browser said plainly that it was automated:
- `launch_persistent_context` ran Playwright's Chromium with `--enable-automation`, so `navigator.webdriver` was true.
- It set an emulated 1280×720 viewport.
- Hidden runs called themselves "HeadlessChrome".
- Clicks jumped to their target with no mouse movement, and keys came at a perfectly even rhythm.
- The Sign in to a site window carried the same switches, so Google refused sign-in there, and a signed-in Google
  profile is one of reCAPTCHA's strongest trust signals.

## Decided with you

- **Scope:** pass invisible checks, click captcha check boxes (reCAPTCHA v2, hCaptcha, Cloudflare Turnstile), and solve
  the picture puzzles a box can turn into with a vision model. Puzzles it can't solve go to you. This replaces the
  auto-apply anti-goal "Captchas are solved or bot checks are dodged by trickery".
- **Approach:** SeleniumBase's recipe for Playwright, built into the app. Chrome is started as an ordinary program and
  Playwright attaches over the DevTools port. No new dependency.
- **Puzzle solver:** NVIDIA's Nemotron Omni (`nvidia/nemotron-3-nano-omni-30b-a3b-reasoning`, on the NVIDIA key the
  app already has), then Claude through Claude Code (`claude -p`), then Gemini vision. On hCaptcha, Gemini goes
  first and Claude second: on real puzzles both clicked within a few pixels of the spot, where Nemotron was 30–60 px
  off.
- **Drag puzzles** ("Please drag the robot to the moon") are solved too: the model gives where to pick the piece up and
  where to drop it.

## Goals, non-goals, anti-goals

- **Goals:**
  - The browser shows no automation switches, `navigator.webdriver` is false, and it identifies itself as Chrome (shown
    or hidden).
  - Clicks and typing are human-paced.
  - Google sign-in works in the Sign in to a site window.
  - Captcha check boxes are clicked automatically.
  - Picture puzzles (reCAPTCHA's squares; hCaptcha's tiles, click-the-picture and drag-the-piece) are solved with a
    vision model.
- **Non-goals:**
  - Audio puzzles.
  - Faking another machine's fingerprint (canvas, WebGL, fonts): the real machine's are genuine.
  - Hiding the DevTools connection from the strictest checkers (Cloudflare or DataDome bot management). That is
    CloakBrowser's territory.
- **Anti-goals:**
  - Losing the sign-ins saved in the app's browser profile.
  - A captcha that doesn't clear being reported as cleared.
  - Anything but the puzzle's picture and its instruction going to a model.

## Approaches considered

1. **A clean Chrome started by the app, with Playwright attached (chosen).** Everything stays ours and open, and the
   form reader, recipes and macros are untouched. Its weakness: a very strict checker can still notice Playwright's
   DevTools session.
2. **CloakBrowser.** A patched, closed-source Chromium (about 200 MB, downloaded), with a Playwright-compatible
   `launch_persistent_context(..., humanize=True)`. It hides the DevTools session and fingerprint surfaces, and claims a
   reCAPTCHA v3 score of 0.9. Against it: a license key on every launch (email signup), a possible license check per
   launch, a Windows disguise on Linux, and it doesn't click captchas. It is the next step if scores stay low: it
   replaces `chrome.launch`.
3. **SeleniumBase as a library** (`sb_cdp` launches, Playwright attaches, `solve_captcha`). Rejected:
   - It brings in Selenium and PyAutoGUI.
   - Its GUI clicks don't work on Wayland.
   - Two automation libraries would share one browser.
   - Its captcha clicks use fixed offsets and don't check that they worked.
4. **invisible-playwright** (github.com/oss-invisible/playwright, looked at on 2026-12-16). A Firefox patched at the
   C++ level, driven by a Playwright fork, Python only. Everything it reports about itself (screen, WebGL, client
   hints, fonts) is declared together so it agrees, and it runs a real window on a hidden display rather than
   headless. Not adopted:
   - Firefox only, with no DevTools attach. The Chrome profile (its sign-ins, Google's included), the recorder and the
     Sign in to a site window would all have to move to another engine.
   - Its license is PolyForm Noncommercial, with a separate permission for commercial use.
   - Each launch sends an anonymous request to the project's usage counter, and its launcher refuses the settings that
     would turn that off.
   - A 250 MB engine download from a one-maintainer beta project.

   **Borrowed:** its rule that what the browser says about itself must agree, and its hidden display. A hidden Chrome
   now runs as when shown, on an invisible screen of its own (Xvfb), so it has nothing headless to give away (see
   Hidden runs below).

For picture puzzles:

1. **A vision model reads the puzzle (chosen).** Nemotron Omni and Gemini, both on keys the app already has, at no
   cost, and Claude through your Claude Code sign-in. They succeed only part of the time, and failures go to you.
2. **reCAPTCHA's audio puzzle, transcribed by Groq's Whisper.** Rejected: Google often refuses audio to automated
   browsers, and hCaptcha has no audio puzzle.
3. **A paid solving service** (CapSolver, 2Captcha). Rejected: it costs money, needs an account, sends the job page's
   address to a third party, and putting its answer token into each site's form is fragile.

## Design

- **`backend/apply/chrome.py`, one launcher:**
  - **Which browser:** Google Chrome at `/opt/google/chrome/chrome` (`playwright install chrome`), else Playwright's
    Chromium.
  - **The command line:**
    - `--user-data-dir`, `--no-first-run`, `--no-default-browser-check`.
    - `--password-store=basic`, which is how Playwright opened the profile, so saved sign-ins stay readable.
    - `--disable-blink-features=AutomationControlled`.
    - `--no-sandbox` only for Playwright's Chromium: Ubuntu's AppArmor lets only Google Chrome create its sandbox.
  - **The worker's Chrome** adds `--remote-debugging-port=0`. Its port is read from `DevToolsActivePort` in the profile.
  - **Hidden runs** go on an invisible screen of their own when Xvfb is installed (`sudo apt install xvfb`):
    - **The screen:** `Xvfb -displayfd <pipe> -screen 0 1366x768x24 -nolisten tcp -terminate`. `-displayfd` makes
      Xvfb pick a free display and write its number to a pipe, then a newline. The pipe is read up to that newline:
      closing it before the newline (a separate write) is fatal to Xvfb. `-terminate` ends Xvfb by itself once
      Chrome, its only client, lets go of it. Stopping Chrome also waits for its Xvfb to end, so a display number is
      free before the next one takes it.
    - **Chrome on it** runs as when shown (no `--headless`, `--user-agent` or `--screen-info`), with
      `DISPLAY=:N`, `--ozone-platform=x11`, a 1366×768 window at 0,0, and `--use-angle=vulkan`: Chrome leaves WebGL
      off on Xvfb, and Vulkan draws it on the real graphics card.
    - **Why:** a hidden Chrome is then the same browser as a shown one: its user agent, client hints (the full version
      list included), screen and window are real, and none of headless Chrome's own code paths run.
    - **Failure:** when Xvfb won't start or doesn't give a display, that run is headless (below). When Chrome fails
      to start, its Xvfb is stopped too.
  - **Without Xvfb, hidden runs are headless** (`--headless=new`), with three fixes for what headless gives away:
    - A `--user-agent` built from Chrome's own version minus "Headless" (SeleniumBase's fix).
    - A 1366×768 window on a screen of the same size (`--screen-info`). Headless Chrome's own screen is 800×600,
      smaller than its window.
    - WebGL drawn on the graphics card (`--use-angle=gl-egl`), as a shown Chrome does. Headless Chrome has none. The
      software renderer (SwiftShader) was not used: its name is a known headless sign.
  - **Chrome's output** goes to `chrome.log` in the profile: a pipe nobody reads would stall it.
  - **A Chrome that stops while starting** raises `StartFailed`. If it found the profile open in another Chrome, that
    becomes `BrowserBusy`.
  - **Quitting** sends SIGTERM, so Chrome saves its cookies, then kills it after 10 s.
- **`Browser`:**
  - Attaches with `connect_over_cdp` and uses Chrome's own context. There is no viewport emulation.
  - Downloads are denied through `Browser.setDownloadBehavior`.
  - Chrome's first tab stays open, so closing an application's tab never quits Chrome.
  - `close()` lets go of Chrome, then stops it.
- **`backend/apply/human.py`:**
  - `click` scrolls the element into view and moves along a curve that bends to one side, slow at the start and the
    end, to a random spot in the middle half of the element. It then presses and releases with short pauses.
  - When a person couldn't hit the element (covered, no size; checked with `elementFromPoint` in its frame),
    Playwright's own click is used.
  - `click_at` does the same at fixed page coordinates.
  - `drag` travels to the piece, presses, carries it along the same kind of curve with the button held, pauses and
    lets go.
  - `type_keys` types one key at a time with uneven gaps.
  - They replace element clicks and `press_sequentially` in the fillers, the recipes' Apply and Submit clicks, and
    recorded click steps.
- **`backend/apply/captcha.py`:**
  - Boxes are found by their frame's address, which also works inside closed shadow roots:
    - reCAPTCHA's `anchor` frame, except the invisible badge (`size=invisible`); box `#recaptcha-anchor`.
    - hCaptcha's `frame=checkbox`; box `#checkbox`.
    - Anything from `challenges.cloudflare.com` is Turnstile. Its box is clicked at 28 px from the frame's left,
      half-way down.
  - A box counts as solved when it is `aria-checked=true`, or for Turnstile when the page's `cf-turnstile-response`
    has a value.
  - `click_boxes` clicks each box, then waits up to 10 s for all of them to tick.
- **`backend/apply/puzzle.py`, the solver:**
  - **Finding the puzzle:** `captcha.puzzle(page)` finds it by its frame: reCAPTCHA's `bframe`, hCaptcha's
    `frame=challenge`, while shown. A clicked box stops waiting as soon as a puzzle opens.
  - **Squares** (reCAPTCHA's `td.rc-imageselect-tile`): a screenshot of the puzzle with each square's number drawn in its
    top-left corner, and the instruction (`.rc-imageselect-desc-wrapper`), go to the model, which names the squares
    to click. For "click verify once there are none left" puzzles, the clicked squares get new pictures, so the model
    looks again (up to 4 times) until it names none. With 16 squares (one picture cut into squares), the prompt asks
    for every square showing any part of the object. Before each new look it waits for the new pictures: a square
    waiting for one is marked `rc-imageselect-dynamic-selected` (about 4–5 s). Then `#recaptcha-verify-button` is
    pressed.
  - **hCaptcha** shows one of three kinds, all with the instruction in `.prompt-text`, then `.button-submit` is
    pressed:
    - **Tiles** (`.task-grid .task`, nine of them, with an example picture above): answered as squares, numbered on a
      screenshot of the whole puzzle, example included.
    - **A picture to click** (a canvas): the screenshot of the picture and the instruction go to the model, which gives
      the points to click as thousandths of the picture.
    - **A piece to drag** (the instruction says drag, slide or move; the piece is drawn on the same canvas): the model
      gives each move as where to pick the piece up and where its middle should end up, in thousandths, and `drag`
      carries it.
  - **Models:** squares ask Nemotron Omni (reasoning off, since it answered the same and 2–3 times faster), then
    Claude, then Gemini; hCaptcha asks Gemini, then Claude, then Nemotron. The next one answers when one errors,
    refuses, replies without JSON or takes over 30 s. After a round that was answered wrong, the next model leads.
    Each model is asked only when it is set up: an API key for Nemotron and Gemini, `claude` on the PATH for Claude.
    Gemini doesn't retry: a busy model (HTTP 503), one out of quota, or one with no reply in 30 s passes at once to
    the next Gemini model on the key. The clients are made for each puzzle, so a model passed over is tried again at
    the next puzzle.
  - **Claude** runs as `claude -p` with the puzzle as a picture in a streamed JSON message and the answer's schema
    (`--json-schema`). It gets no tools, MCP servers, settings files (so no hooks), commands or saved session, and it
    uses your Claude Code sign-in (`--bare` is not used: it would need an API key).
  - **Rounds:** a press of Next or Skip moves to the next page and doesn't count as wrong. After 4 wrong rounds (or 12
    presses in all) the puzzle is left for you. Solved means the puzzle has closed and no box is left unticked.
  - **A puzzle that changes under the solver** (it closed itself once answered, or a square or the button went away)
    is looked at again rather than given up on: closed with the box ticked is solved, still open is a wrong round.
    Squares, the picture and the button get 5 s to show.
  - **What is sent:** the puzzle's picture and its instruction, nothing else.
- **`tools/llm.py`:**
  - `call_json(..., images=...)` sends PNG pictures after the text: `inline_data` parts for Gemini, `image_url` data
    URLs for the OpenAI-style clients (Groq, NVIDIA), image blocks for Claude Code. Text-only requests are unchanged.
  - `ClaudeCodeClient` runs `claude -p` as described above.
  - A Gemini model that keeps timing out now passes to the next model, as a busy one already did. On the last model
    only the request fails, as before. This applies to every use of the Gemini client.
  - `gemini-2.5-flash` (retired: HTTP 404) is replaced in the free model list by `gemini-3.5-flash-lite`, which
    Google's 404 message names. No cached verdict came from the retired model.
- **Challenge detection:**
  - Unticked boxes count as a captcha, and so do open picture puzzles.
  - A `.cf-turnstile` widget counts only while it has no answer token, so a solved one no longer does.
- **Runner:** at a captcha, `session.solve_captcha()` runs first: the box is clicked, and if a puzzle opens, it is
  solved. If the challenge is gone afterwards, the run goes on and logs what cleared it ("Clicked the captcha box, and it
  cleared." or "Solved the picture puzzle with Nemotron."). Otherwise the existing flow takes over: Needs you when
  unattended, a 10-minute wait for you when attended.
- **Windows:** Sign in to a site opens the clean Chrome on the profile with no DevTools port. The recorder stays
  Playwright's codegen, on the same browser (`--channel chrome`), so the profile never moves between versions.

## Known limits

- **Hidden runs:** on Xvfb, bot.sannysoft.com finds nothing (13 problems with the old launch) and nothing headless is
  left. Headless (without Xvfb), the client hints' full version list (`getHighEntropyValues`) is empty, a side effect
  of `--user-agent`; without it the user agent says HeadlessChrome, which is worse.
- **The invisible screen** accepts any local program as a client (no X authorization cookie), as the user's own
  display does to their own programs. On a shared machine another user could look at it.
- **Clicks over DevTools:** a box that doesn't tick goes to you. An earlier note here, from SeleniumBase, said these
  mouse events have no real screen offset. Measured on Chrome 159 (2026-12-16), that isn't so:
  - A click's `screenX - clientX` and `screenY - clientY` match the viewport's place on the screen: (0, 87) on Xvfb,
    where 87 px is Chrome's toolbar, and (10, 97) headless, its window being at (10, 10).
  - Movement per event, pointer type, size, pressure and `isTrusted` match what the X server's own pointer (XTEST)
    produces on the same screen, and the page has focus either way.
  - So real X input on the Xvfb screen was tried and not adopted: nothing a page can see would change. The real
    Turnstile widget passed with DevTools clicks (`pytest -m network`).
- **The DevTools connection** can be detected by the strictest checkers. See CloakBrowser above.
- **Puzzle answers:**
  - Models get puzzles right only part of the time, and reCAPTCHA serves harder puzzles to browsers it already
    distrusts.
  - A reCAPTCHA puzzle expires after about two minutes. Gemini's default model (`gemini-3.5-flash`) was overloaded
    when tried: HTTP 503, or 40–150 s per answer. The next models on the key answered in 2.5–5 s. Nemotron answered
    in about 2 s.
  - Nemotron names squares well but places points 30–60 px off, so hCaptcha depends on Gemini and Claude, which place
    them within a few pixels (Gemini Flash-Lite included). Claude answered in 3–15 s.
  - Gemini's free tier allows 20 requests a day per model (seven models on the list). A puzzle takes 1–6 requests.
    When all are used up, Nemotron answers alone.
- **Tried live** (hidden clean Chrome, the reCAPTCHA and hCaptcha demo pages, 2026-12-16):
  - reCAPTCHA: 5 of 6 solved, in 20–175 s.
  - hCaptcha: 2 of 11 solved. 4 of the 11 were drag puzzles, left for you by design. In most of the rest Gemini
    couldn't answer (overloaded, then out of the day's quota), and Nemotron's points missed. Not yet measured with
    Gemini answering throughout.
  - Claude answering alone: reCAPTCHA 2 of 2 solved (in about 2 minutes each). hCaptcha 0 of 2: both ended on drag
    puzzles, one after three pages Claude answered.
  - With drag and tile puzzles handled (Claude and Nemotron; Gemini was out of the day's quota): hCaptcha 7 of 15
    while the fixes went in, and 3 of 3 with the final code (23–103 s). In 2 of the failures the box had ticked: the
    puzzle closed itself mid-answer, which the solver now counts as solved.
  - With the hidden-run fixes (screen, WebGL): reCAPTCHA 2 of 2 in 10 and 19 s, one round each. Earlier runs took
    20–175 s; too few tries to credit the fixes.
  - Hidden on Xvfb: reCAPTCHA 2 of 2, one ticking at once with no puzzle (a first for a hidden run). hCaptcha 4 of 6
    (21–58 s). One of the misses was a crash when the picture went away while it was measured, now looked at again.

## Testing

- `test_apply_chrome.py`:
  - The command lines: shown, hidden on an invisible screen, and headless.
  - On a real Chrome: `navigator.webdriver` is false, there is no "Headless" in the user agent, `window.chrome` is
    present, the window fits on the screen, and Chrome stops on close.
  - With Xvfb installed: a hidden Chrome runs on its own screen, with a full client-hints version list, and its Xvfb
    ends with it.
- `test_apply_human.py`: the mouse travels, the click lands inside the element, out-of-view elements are scrolled to,
  typing gives the exact text, and a drag presses at the start, carries with the button held and lets go at the end.
- `test_apply_captcha.py`:
  - **Offline:** address matching, plus stand-in widgets served at the real addresses (Turnstile's in a closed shadow
    root). Each is found, clicked and ticked, and a box that doesn't tick is left for you.
  - **With `-m network`:** the real widgets with their test keys, clicked and answered.
- `test_apply_puzzle.py`: stand-in puzzles served at the real puzzles' addresses, answered by scripted models:
  - Squares are numbered, sent, clicked and verified.
  - After a wrong round the next model leads, and a failing model is passed over.
  - Claude answers after Nemotron and before Gemini, and is asked when `claude` is installed.
  - A "none left" puzzle is looked at again.
  - After 4 wrong rounds the puzzle is left for you.
  - Points go to Gemini first, then Claude, before Nemotron.
  - hCaptcha's tiles are numbered and clicked, and a piece is dragged from where the model says to where it says.
  - A puzzle that closes itself once answered counts as solved, and a picture that goes away while it is measured
    is looked at again.
- Client tests (`test_gemini.py`, `test_nvidia.py`, `test_claude_code.py`): pictures are sent after the text.
  `claude -p` is run with no tools, settings or saved session, and its errors, failed starts and timeouts fail the
  request. A Gemini model that keeps
  timing out hands over to the next, and on the last model only that request fails.
- Runner tests: a captcha the app clears lets the run go on and is logged, and one it can't clear still goes to Needs
  you.
