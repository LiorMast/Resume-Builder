"""SmartRecruiters (jobs.smartrecruiters.com/<company>/<job>): the job page's "I'm interested" leads to its one-click
form, built of web components (the form reader reads through their shadow roots). Page 1 asks for your details and
the CV; a job with screening questions or consents goes on to page 2 with Next, and Submit is on the last page.

The CV goes up to SmartRecruiters as soon as it is chosen, as on the site itself; nothing is applied for before
Submit."""
from __future__ import annotations

from urllib.parse import urljoin, urlsplit

from playwright.sync_api import Error as PlaywrightError
from playwright.sync_api import Frame, Locator, Page

from backend.apply import browser
from backend.apply.browser import FillError
from backend.apply.sites.generic import Generic
from humanbrowser import human

HOST = "jobs.smartrecruiters.com"
FORM_PATH = "/oneclick-ui/"
APPLY = "#st-apply"        # "I'm interested" on the job page; a disabled button saying why when the job is closed
FOOTER = "[data-test=footer] oc-button"
NEXT = "oc-button[data-test=footer-next] button"
SUBMIT = "oc-button[data-test=footer-submit] button"
# the CV box; the other file box ("autocomplete your application") would rewrite what was filled in from the CV
RESUME = {"id": "resume", "name": "resume", "label": "Resume", "kind": "file", "required": True, "options": [],
          "accept": "", "locator": "spl-dropzone[data-test=resume-upload] input[type=file]"}
# the phone's country code (the choice inside the phone field): SmartRecruiters sets it from where you are
COUNTRY_CODE_JS = """(e) => {
  const select = e.getRootNode().host;
  return select?.localName === "spl-select" && select.getRootNode().host?.localName === "spl-phone-field";
}"""
FORM_WAIT_MS = 20_000
PAGE_WAIT_MS = 10_000


class SmartRecruiters(Generic):
    key = "smartrecruiters"
    name = "SmartRecruiters"

    def matches(self, url: str) -> bool:
        parts = urlsplit(url)
        return (parts.hostname or "").lower() == HOST and (
            parts.path.startswith(FORM_PATH) or len(parts.path.strip("/").split("/")) == 2)

    def open(self, page: Page, url: str) -> Frame:
        page.goto(url, wait_until="domcontentloaded")
        if not urlsplit(url).path.startswith(FORM_PATH):
            apply = page.locator(APPLY)
            try:
                apply.wait_for(state="attached", timeout=FORM_WAIT_MS)
            except PlaywrightError:
                raise FillError("The job page has no I'm interested button.") from None
            href = apply.get_attribute("href")
            if not href:
                raise FillError(f"The job page says: {apply.inner_text().strip()}")
            page.goto(urljoin(url, href), wait_until="domcontentloaded")
        try:
            page.locator(FOOTER).first.wait_for(state="attached", timeout=FORM_WAIT_MS)
        except PlaywrightError:
            raise FillError("SmartRecruiters' application form did not load.") from None
        return page.main_frame

    def questions(self, frame: Frame, url: str) -> list[dict]:
        """The page's fields, named by their controls' ids (they have no names), with the CV box on the first page."""
        read = [dict(q, name=q["name"] or q["id"]) for q in browser.read_form(frame) if q["kind"] != "file"
                and not frame.locator(q["locator"]).first.evaluate(COUNTRY_CODE_JS)]
        return read + ([dict(RESUME)] if frame.locator(RESUME["locator"]).count() else [])

    def next_page(self, frame: Frame) -> bool:
        button = frame.locator(NEXT).filter(visible=True)
        if not button.count():
            return False
        human.click(button.first)
        try:  # the page's Next goes away with it; it stays when the page has something to fix
            button.first.wait_for(state="hidden", timeout=PAGE_WAIT_MS)
        except PlaywrightError:
            said = browser.form_errors(frame)
            raise FillError("The form did not go on to its next page" + (f": {'; '.join(said)}" if said else "."))
        return True

    def submit_button(self, frame: Frame) -> Locator:
        return frame.locator(SUBMIT).filter(visible=True)
