"""The recipe for any page no other recipe knows: find the form (clicking Apply if needed), fill it, find Submit."""
from __future__ import annotations

import re

from playwright.sync_api import Error as PlaywrightError
from playwright.sync_api import Frame, Locator, Page

from backend.apply import browser
from backend.apply.sites.recipe import Recipe
from humanbrowser import human

# a button's name: its words, with spaces and icon-font glyphs (CSS adds them: IBI's arrow is U+E907) around them
EDGE = r"[\s\ue000-\uf8ff]*"
APPLY_TEXTS = (rf"^{EDGE}(apply( now| for this (job|position|role))?|הגש(ת)? מועמדות|הגישו מועמדות"
               rf"|שלח(ו)? (קורות חיים|קו\"ח)|להגשת מועמדות){EDGE}$")
SUBMIT_TEXTS = (rf"^{EDGE}(submit( application| your application)?|send( application)?"
                rf"|apply( for this (job|position|role))?|שלח|שליחה|הגש( מועמדות)?|(ל)?הגשת מועמדות){EDGE}$")
CONFIRM_TEXTS = (r"thank(s| you) for (applying|your application|your interest)|application (was )?(successfully )?(submitted|received)"
                 r"|we('ve| have) received your application|your application has been (submitted|received|sent)"
                 r"|תודה על (הגשת )?(ה)?מועמדות|מועמדותך התקבלה|קורות החיים נשלחו|נשלח בהצלחה|קיבלנו את (פנייתך|מועמדותך)")
SETTLE_MS = 10_000
# what form plugins show once they sent the form: Contact Form 7, Elementor, Formidable
PLUGIN_SENT = ".wpcf7-form.sent, .elementor-message-success, .frm_message"


def settle(page: Page) -> None:
    """Wait until the page stops loading (at most 10 s; busy pages just go on)."""
    try:
        page.wait_for_load_state("networkidle", timeout=SETTLE_MS)
    except PlaywrightError:
        pass


def confirmed(text: str, before: str = "") -> bool:
    """Whether `text` thanks you for applying in words that weren't already on the page before Submit."""
    seen = {m.group(0).casefold() for m in re.finditer(CONFIRM_TEXTS, before, re.I)}
    return any(m.group(0).casefold() not in seen for m in re.finditer(CONFIRM_TEXTS, text, re.I))


def plugin_sent(page: Page) -> bool:
    """Whether a form plugin shows that it sent the form, in any frame."""
    for frame in page.frames:
        try:
            if frame.locator(PLUGIN_SENT).filter(visible=True).count():
                return True
        except PlaywrightError:
            continue
    return False


class Generic(Recipe):
    key = "generic"
    name = "Any other page"

    def matches(self, url: str) -> bool:
        return True

    def open(self, page: Page, url: str) -> Frame:
        page.goto(url, wait_until="domcontentloaded")
        settle(page)
        if len(browser.read_form(browser.best_frame(page))) < 2:
            label = re.compile(APPLY_TEXTS, re.I)
            apply = page.get_by_role("button", name=label).or_(page.get_by_role("link", name=label)).filter(visible=True)
            if apply.count():
                apply.first.evaluate("(e) => e.removeAttribute('target')")  # stay in this tab
                human.click(apply.first)
                settle(page)
        return browser.best_frame(page)

    def submit_button(self, frame: Frame) -> Locator:
        buttons = frame.get_by_role("button", name=re.compile(SUBMIT_TEXTS, re.I)).filter(visible=True)
        preferred = buttons.and_(frame.locator("[type=submit], form button:not([type])"))
        return preferred.first if preferred.count() else buttons.first

    def outcome(self, page: Page, before: str = "") -> str:
        if confirmed(browser.page_text(page), before) or plugin_sent(page):
            return "confirmed"
        return "error" if self._shows_errors(page) else ""

    def _shows_errors(self, page: Page) -> bool:
        for frame in page.frames:
            try:
                if self.errors(frame):
                    return True
            except PlaywrightError:
                continue
        return False
