"""Captcha check boxes (reCAPTCHA's "I'm not a robot", hCaptcha's, Cloudflare Turnstile's), clicked as a person
would. Each box lives in its own frame, found by the frame's address, and so does the picture puzzle a box can turn
into (puzzle.py solves those).
"""
from __future__ import annotations

import re
import time

from playwright.sync_api import Error as PlaywrightError
from playwright.sync_api import Frame, Page

from backend.apply import human

CLICKED = "Clicked the captcha box, and it cleared."
SOLVE_WAIT = 10          # seconds a clicked box may take to turn into a tick
CLICK_TIMEOUT_MS = 5000
TURNSTILE_X = 28         # Turnstile's box sits this far in from its frame's left edge, half-way down (as SeleniumBase)

# kind → (the address of the box's frame, the box inside it; None when a closed shadow root hides it)
WIDGETS = {
    "recaptcha": (re.compile(r"/recaptcha/(api2|enterprise)/anchor(?!.*[?&]size=invisible)"), "#recaptcha-anchor"),
    "hcaptcha": (re.compile(r"hcaptcha\.com/.*frame=checkbox"), "#checkbox"),
    "turnstile": (re.compile(r"^https://challenges\.cloudflare\.com/"), None),
}
# kind → the address of its picture puzzle's frame (shown only while a puzzle is open)
PUZZLES = {
    "recaptcha": re.compile(r"/recaptcha/(api2|enterprise)/bframe"),
    "hcaptcha": re.compile(r"hcaptcha\.com/.*frame=challenge"),
}
_TOKEN_JS = "() => [...document.querySelectorAll('[name=cf-turnstile-response]')].some((e) => e.value)"
# Some of the element is within the page's width and it isn't wholly above the page's top: a drawer parked past the
# page's edge can't be scrolled to (a box below the fold can)
_ON_PAGE_JS = """(e) => { const r = e.getBoundingClientRect(), d = document.documentElement;
  return r.right + scrollX > 0 && r.left + scrollX < d.scrollWidth && r.bottom + scrollY > 0; }"""


def kind_of(url: str) -> str:
    """Which captcha box a frame at this address shows, or "" (the invisible reCAPTCHA badge shows none)."""
    return next((kind for kind, (address, _) in WIDGETS.items() if address.search(url)), "")


def _shown(frame: Frame) -> bool:
    try:
        element = frame.frame_element()
    except PlaywrightError:
        return False
    try:
        box = element.bounding_box()
        return bool(box and box["width"] > 10 and box["height"] > 10 and element.is_visible()
                    and element.evaluate(_ON_PAGE_JS))
    except PlaywrightError:
        return False
    finally:
        element.dispose()


def _solved(kind: str, frame: Frame) -> bool:
    box = WIDGETS[kind][1]
    try:
        if box:
            return frame.locator(f'{box}[aria-checked="true"]').count() > 0
        return frame.parent_frame is not None and frame.parent_frame.evaluate(_TOKEN_JS)
    except PlaywrightError:  # the frame went away: nothing is left to click
        return True


def pending(page: Page) -> list[tuple[str, Frame]]:
    """The captcha boxes the page shows that aren't ticked yet."""
    found = []
    for frame in page.frames:
        kind = kind_of(frame.url)
        if kind and _shown(frame) and not _solved(kind, frame):
            found.append((kind, frame))
    return found


def puzzle(page: Page) -> tuple[str, Frame] | None:
    """The picture puzzle the page shows ("recaptcha" or "hcaptcha", and its frame), or None."""
    for frame in page.frames:
        kind = next((kind for kind, address in PUZZLES.items() if address.search(frame.url)), "")
        if kind and _shown(frame):
            return kind, frame
    return None


def _click(page: Page, kind: str, frame: Frame) -> None:
    box = WIDGETS[kind][1]
    if box:
        human.click(frame.locator(box), timeout=CLICK_TIMEOUT_MS)
        return
    element = frame.frame_element()
    try:
        where = element.bounding_box()
    finally:
        element.dispose()
    if where:
        human.click_at(page, where["x"] + TURNSTILE_X, where["y"] + where["height"] / 2)


def click_boxes(page: Page) -> bool:
    """Click each captcha box the page shows. True once every box turned into a tick; False when there was none to
    click, one became a picture puzzle, or one is still waiting after SOLVE_WAIT seconds (the click didn't count)."""
    boxes = pending(page)
    if not boxes:
        return False
    for kind, frame in boxes:
        try:
            _click(page, kind, frame)
        except PlaywrightError:
            continue  # the box went away or never became clickable: the wait below tells
    deadline = time.monotonic() + SOLVE_WAIT
    while time.monotonic() < deadline:
        page.wait_for_timeout(500)
        if not pending(page):
            return True
        if puzzle(page):
            return False
    return False
