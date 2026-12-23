"""Signing in with the password Chrome has saved for a site.

Chrome fills in the sign-in form by itself, and only on the site the password was saved for. All the app does is press
the form's Sign in button: it never reads, types or keeps the password.
"""
from __future__ import annotations

from playwright.sync_api import Error as PlaywrightError
from playwright.sync_api import Locator, Page

from backend.apply import browser
from humanbrowser import human

FILL_WAIT_MS = 4000      # Chrome fills a form about a second after it shows
RESULT_WAIT_MS = 15_000  # how long a site may take to let you in
POLL_MS = 250
STEADY = 6               # looks in a row without a password box: a page that is only reloading has none for a moment

# Tags the Sign in button of a form Chrome filled in. One password box only (two make an account), and the button nearest
# to it that says "sign in" and nothing else, never one that may send an application. A button hidden from screen readers
# is covered by the one that takes the click (Workday).
_BUTTON_JS = "() => {" + browser._JS_HELPERS + r"""
const SIGN_IN = /^(sign ?-?in|log ?-?in|התחבר(ות)?|כניסה|היכנס(ו)?)( now| to .*| לחשבון| למערכת)?$/i;
document.querySelectorAll("[data-rb-signin]").forEach((el) => el.removeAttribute("data-rb-signin"));
const boxes = [...document.querySelectorAll("input[type=password]")].filter(visible);
if (boxes.length !== 1 || !boxes[0].matches(":autofill")) return false;
const says = (b) => clean(b.innerText || b.value || b.getAttribute("aria-label"));
for (let node = boxes[0].parentElement; node; node = node.parentElement) {
  const button = [...node.querySelectorAll("button, [role=button], input[type=submit], input[type=button]")]
    .find((b) => visible(b) && b.getAttribute("aria-hidden") !== "true" && SIGN_IN.test(says(b)));
  if (button) { button.setAttribute("data-rb-signin", "1"); return true; }
  if (node.tagName === "FORM") break;
}
return false;
}"""


def _button(page: Page) -> Locator | None:
    for frame in page.frames:
        try:
            if frame.evaluate(_BUTTON_JS):
                return frame.locator("[data-rb-signin]")
        except PlaywrightError:  # a frame that is loading or gone
            continue
    return None


def _signed_in(page: Page) -> bool:
    """Whether the site stops asking for a password, and keeps to it."""
    steady = 0
    for _ in range(RESULT_WAIT_MS // POLL_MS):
        page.wait_for_timeout(POLL_MS)
        steady = 0 if browser.detect_challenge(page) == "login" else steady + 1
        if steady == STEADY:
            return True
    return False


def sign_in(page: Page) -> str:
    """Press Sign in once, if Chrome filled the form in: "signed in", "refused" (the site still asks for a password), or
    "" when there was nothing to press (no password saved for this site, or not a sign-in form)."""
    for _ in range(FILL_WAIT_MS // POLL_MS):
        if button := _button(page):
            break
        page.wait_for_timeout(POLL_MS)
    else:
        return ""
    human.click(button)
    return "signed in" if _signed_in(page) else "refused"
