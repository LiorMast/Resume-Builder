"""Pointer and keys at a person's pace. Bot checks (reCAPTCHA's score among them) watch how a page is used: a click
that arrives from nowhere, or keys at a perfectly even rhythm, read as a script. Here the mouse travels a gentle curve
to a spot inside what it clicks (or carries a piece it drags), and keys come at an uneven rhythm.
"""
from __future__ import annotations

import math
import random
import weakref

from playwright.sync_api import Error as PlaywrightError
from playwright.sync_api import Locator, Page

CLICK_TIMEOUT_MS = 30_000
REDRAWN_TRIES = 3

_pointer: weakref.WeakKeyDictionary = weakref.WeakKeyDictionary()  # page → where its mouse was left

# Whether a person clicking at this spot (fractions of the element's box) would hit the element: nothing covers it,
# and it is inside its frame's window.
_HITS_JS = """(e, [fx, fy]) => {
  const r = e.getBoundingClientRect();
  const hit = document.elementFromPoint(r.left + fx * r.width, r.top + fy * r.height);
  return !!hit && (e === hit || e.contains(hit) || [...(e.labels || [])].some((l) => l.contains(hit)));
}"""


# The button (by its text, else its label) that closes the cookie notice covering this spot of the element, or null.
# The notice is the fixed layer over the page at that spot, and it must speak of cookies: nothing else is closed.
_COOKIE_NOTICE_JS = r"""(e, [fx, fy]) => {
  const r = e.getBoundingClientRect();
  const CLOSE = /^(accept( all)?( cookies)?|i agree|agree|ok|okay|got it|close|x|×|✕|סגירה|סגור|אישור|אני מסכים|הבנתי)$/i;
  const spot = document.elementFromPoint(r.left + fx * r.width, r.top + fy * r.height);
  for (let node = spot; node && node !== document.body; node = node.parentElement) {
    if (!["fixed", "sticky"].includes(getComputedStyle(node).position)) continue;
    if (!/cookie|עוגי/i.test(node.innerText || "")) return null;
    return [...node.querySelectorAll("button, a, [role=button]")].find((b) => b.getBoundingClientRect().width > 0
      && CLOSE.test((b.innerText || "").trim() || b.getAttribute("aria-label") || "")) || null;
  }
  return null;
}"""


def _start(page: Page) -> tuple[float, float]:
    width, height = page.evaluate("() => [innerWidth, innerHeight]")
    return random.uniform(0, width), random.uniform(0, height)


def move(page: Page, x: float, y: float) -> None:
    """Move the mouse to (x, y) along a curve that bends to one side, slow at the start and the end."""
    x0, y0 = _pointer.get(page) or _start(page)
    distance = math.hypot(x - x0, y - y0)
    steps = max(8, min(40, int(distance / 25)))
    bend = random.uniform(-0.3, 0.3) * distance
    mx, my = (x0 + x) / 2, (y0 + y) / 2
    cx, cy = (mx - (y - y0) / distance * bend, my + (x - x0) / distance * bend) if distance else (mx, my)
    for i in range(1, steps + 1):
        t = i / steps
        t = t * t * (3 - 2 * t)
        page.mouse.move((1 - t) ** 2 * x0 + 2 * (1 - t) * t * cx + t * t * x,
                        (1 - t) ** 2 * y0 + 2 * (1 - t) * t * cy + t * t * y)
        page.wait_for_timeout(random.uniform(5, 20))
    _pointer[page] = (x, y)


def click_at(page: Page, x: float, y: float) -> None:
    """Travel to (x, y) on the page, pause, and press and release the button."""
    move(page, x, y)
    page.wait_for_timeout(random.uniform(60, 180))
    page.mouse.down()
    page.wait_for_timeout(random.uniform(40, 110))
    page.mouse.up()


def drag(page: Page, x0: float, y0: float, x: float, y: float) -> None:
    """Pick up what is at (x0, y0) and carry it to (x, y): travel there, press, carry it with the button held, pause,
    and let go."""
    move(page, x0, y0)
    page.wait_for_timeout(random.uniform(80, 200))
    page.mouse.down()
    page.wait_for_timeout(random.uniform(100, 250))
    move(page, x, y)
    page.wait_for_timeout(random.uniform(100, 250))
    page.mouse.up()


def _close_cookie_notice(target: Locator, fx: float, fy: float) -> None:
    """Close the cookie notice covering this spot of the element, as a person would, if that is what covers it."""
    button = target.evaluate_handle(_COOKIE_NOTICE_JS, [fx, fy]).as_element()
    box = button.bounding_box() if button else None
    if box:
        click_at(target.page, box["x"] + box["width"] / 2, box["y"] + box["height"] / 2)
        target.page.wait_for_timeout(random.uniform(400, 700))


def click(target: Locator, timeout: float = CLICK_TIMEOUT_MS) -> None:
    """Click like a person: scroll the element into view, travel to a spot inside it and click there; a cookie notice
    in the way is closed first. When a person couldn't hit it (it is covered, or has no size), Playwright's own click
    waits for it and clicks it instead. An element the page redraws while it is being reached is reached again."""
    for attempt in range(REDRAWN_TRIES):
        try:
            return _click(target, timeout)
        except PlaywrightError as e:  # raised before the button goes down: nothing was clicked yet
            if "not attached" not in str(e) or attempt == REDRAWN_TRIES - 1:
                raise


def _click(target: Locator, timeout: float) -> None:
    target.wait_for(state="visible", timeout=timeout)
    target.scroll_into_view_if_needed(timeout=timeout)
    fx, fy = random.uniform(0.25, 0.75), random.uniform(0.25, 0.75)
    if not target.evaluate(_HITS_JS, [fx, fy]):
        _close_cookie_notice(target, fx, fy)
    box = target.bounding_box()  # in the page's coordinates, also for an element inside an iframe
    if not box or box["width"] < 1 or box["height"] < 1 or not target.evaluate(_HITS_JS, [fx, fy]):
        target.click(timeout=timeout)
        return
    click_at(target.page, box["x"] + fx * box["width"], box["y"] + fy * box["height"])


def type_keys(target: Locator, text: str) -> None:
    """Type into the element a key at a time, with uneven gaps and a longer one after a word."""
    for char in text:
        target.press_sequentially(char)
        target.page.wait_for_timeout(random.uniform(35, 140) + (random.uniform(80, 250) if char == " " else 0))
