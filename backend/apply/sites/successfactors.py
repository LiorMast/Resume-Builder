"""SuccessFactors career sites (a company's own address, /job/<title>/<number>/, with the form on
career<n>.sapsf.com): the job's "Apply now" menu, then its "Apply Now", opens SuccessFactors' application. Not signed
in, it asks you to make an account or sign in; the app never makes one for you, so the run asks you to sign in (Sign in
to a site keeps you signed in after).

Signed in, the application is read as a form; it is still to be taught (it needs a signed-in look first). A page with
such an address but no such menu is left to the generic recipe."""
from __future__ import annotations

import re
from urllib.parse import urlsplit

from playwright.sync_api import Error as PlaywrightError
from playwright.sync_api import Frame, Page

from backend.apply import browser
from backend.apply.browser import FillError
from backend.apply.sites.generic import Generic, settle
from humanbrowser import human

HOST = re.compile(r"(^|\.)(sapsf\.com|successfactors\.(com|eu))$")
JOB_PATH = re.compile(r"^/job/[^/]+/\d+/?$")
MENU = ".btn-social-apply > button.dropdown-toggle"
APPLY = ".btn-social-apply a.applyOption[data-idx='0']"  # the menu's first option; LinkedIn is the other
FORM_WAIT_MS = 30_000


def _on_successfactors(url: str) -> bool:
    return bool(HOST.search((urlsplit(url).hostname or "").lower()))


class SuccessFactors(Generic):
    key = "successfactors"
    name = "SuccessFactors"

    def matches(self, url: str) -> bool:
        return _on_successfactors(url) or bool(JOB_PATH.match(urlsplit(url).path))

    def open(self, page: Page, url: str) -> Frame:
        if _on_successfactors(url):
            return super().open(page, url)
        page.goto(url, wait_until="domcontentloaded")
        if not page.locator(APPLY).count():  # not a SuccessFactors career site after all
            return super().open(page, url)
        human.click(page.locator(MENU).filter(visible=True).first)
        human.click(page.locator(APPLY).filter(visible=True).first)
        try:
            page.wait_for_url(_on_successfactors, timeout=FORM_WAIT_MS)
        except PlaywrightError:
            raise FillError("SuccessFactors' application did not open from the job's Apply now.") from None
        settle(page)
        return browser.best_frame(page)
