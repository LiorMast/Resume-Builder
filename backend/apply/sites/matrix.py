"""Matrix job pages (www.matrix.co.il/jobs/...): the job's "קובץ קורות חיים" button opens a quick-CV popup that asks
for an email, the CV (a drag-and-drop upload) and a LinkedIn link. The site fills in the job's number itself; the
popup's reCAPTCHA is cleared by the runner, which sees it once the popup shows."""
from __future__ import annotations

from urllib.parse import urlsplit

from playwright.sync_api import Frame, Locator, Page

from backend.apply import browser
from backend.apply.browser import FillError
from backend.apply.sites.generic import Generic

HOSTS = {"matrix.co.il", "www.matrix.co.il"}
FORM = "#quick_cv_popup form"  # a hidden copy of the popup reuses the form's id, so the popup names it
OPEN_BUTTON = ".job-buttons .quick-cv-button"
SEND = f"{FORM} input.frm_final_submit"
# the upload widget (Dropzone) takes files through its own hidden input, which it puts in the form
RESUME = {"id": "resume", "name": "resume", "label": "קורות חיים", "kind": "file", "required": True, "options": [],
          "accept": "", "locator": f"{FORM} input.dz-hidden-input"}
DIALOG_WAIT_MS = 10_000


class Matrix(Generic):
    key = "matrix"
    name = "Matrix"

    def matches(self, url: str) -> bool:
        parts = urlsplit(url)
        return (parts.hostname or "").lower() in HOSTS and parts.path.startswith("/jobs/")

    def open(self, page: Page, url: str) -> Frame:
        page.goto(url, wait_until="domcontentloaded")
        if not browser.open_with(page, page.locator(OPEN_BUTTON).filter(visible=True), f"{FORM} input[type=email]",
                                 DIALOG_WAIT_MS):
            raise FillError("The quick-CV popup did not open.")
        return page.main_frame

    def questions(self, frame: Frame, url: str) -> list[dict]:
        """The popup's own fields, but its job number (read-only, filled by the site), with the CV upload."""
        read = [q for q in browser.read_form(frame, within=FORM)
                if q["kind"] != "file" and not frame.locator(q["locator"]).first.evaluate("(e) => e.readOnly")]
        return read + [dict(RESUME)]

    def submit_button(self, frame: Frame) -> Locator:
        return frame.locator(SEND)
