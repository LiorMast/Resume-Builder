"""SuccessFactors career sites (a company's own address, /job/<title>/<number>/, with the form on
career<n>.sapsf.com). Applying takes an account there. The recipe signs in before it applies: the job's "View profile"
leads to a sign-in form, for the run to sign in with the password saved in the browser, or to ask you to. (Signed out,
the job's Apply leads to making an account instead, and the app never makes one for you.) Then the job's "Apply now"
menu, its "Apply Now", opens the application.

The application holds your profile's details and the CV of your last application, which is always replaced: its pencil
opens a box to choose a file in. A page with such an address but no such menu is left to the generic recipe."""
from __future__ import annotations

import re
from pathlib import Path
from urllib.parse import urlsplit

from playwright.sync_api import Error as PlaywrightError
from playwright.sync_api import Frame, Locator, Page

from backend.apply import browser
from backend.apply.browser import FillError
from backend.apply.sites.generic import Generic, settle
from humanbrowser import human

HOST = re.compile(r"(^|\.)(sapsf\.com|successfactors\.(com|eu))$")
JOB_PATH = re.compile(r"^/job/[^/]+/\d+/?$")
PROFILE = ".profileWidget a"  # one per screen size, of which one shows
MENU = ".btn-social-apply > button.dropdown-toggle"
APPLY = ".btn-social-apply a.applyOption[data-idx='0']"  # the menu's first option; LinkedIn is the other
SUBMIT = "#fbqa_apply"            # the application's button, and the one of the form for making an account
NEW_ACCOUNT = "#fbclc_pwdConf"    # its second password box
FIELDS = "#fieldsContainer"
LIST = "[id^=picklist_]"          # a list's own id: its box's is numbered anew on every load
NO_CHOICE = "No Selection"
CV_CARD = ".attachWrapper:has(.qaResume)"
UPLOADED = ".attachSuccessIcon"   # an alert, though nothing is wrong
RESUME = {"id": "resume", "name": "resume", "label": "Resume", "kind": "file", "required": True, "options": [],
          "accept": "", "locator": "[role=dialog] input[type=file]"}  # in the box the card's pencil opens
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
        profile = page.locator(PROFILE).filter(visible=True)
        if profile.count():
            self._press(page, profile, "sign-in did not open from the job's View profile.")
        else:
            self._apply(page)
        return page.main_frame  # `questions` goes on to the application

    def _apply(self, page: Page) -> None:
        human.click(page.locator(MENU).filter(visible=True).first)
        self._press(page, page.locator(APPLY).filter(visible=True), "application did not open from the job's Apply now.")

    @staticmethod
    def _press(page: Page, button: Locator, failed: str) -> None:
        """Press what leads from the job's page to SuccessFactors, and wait to be there."""
        human.click(button.first)
        try:
            page.wait_for_url(_on_successfactors, timeout=FORM_WAIT_MS)
        except PlaywrightError:
            raise FillError(f"SuccessFactors' {failed}") from None
        settle(page)

    def questions(self, frame: Frame, url: str) -> list[dict]:
        page = frame.page
        if not frame.locator(SUBMIT).count() and (_on_successfactors(page.url) or page.locator(APPLY).count()) \
                and not _on_successfactors(url):  # just signed in: on your profile, or back on the job's page
            page.goto(url, wait_until="domcontentloaded")
            self._apply(page)
        if frame.locator(NEW_ACCOUNT).count():
            raise FillError("SuccessFactors still asks you to sign in or make an account.")
        if not frame.locator(FIELDS).count():
            return super().questions(frame, url)
        return [dict(RESUME), *(self._list(frame, q) for q in browser.read_form(frame, within=FIELDS))]

    @staticmethod
    def _list(frame: Frame, question: dict) -> dict:
        """A question picked from a list, by the list's own id and with its options, which show only once it is opened."""
        control = frame.locator(LIST).filter(has=frame.locator(question["locator"]))
        if not control.count():
            return question
        name = control.first.get_attribute("id")
        box = f'[id="{name}"] [role=combobox]'
        options = [o for o in browser.combobox_options(frame, frame.locator(box)) if o != NO_CHOICE]
        return {**question, "id": name, "locator": box, "options": options}

    def fill(self, frame: Frame, questions: list[dict], answers: list[dict], files: dict[str, Path]) -> None:
        """The CV first: SuccessFactors may fill in fields from it. The last field is left too: a list says that it is
        required until you leave it, even with its option picked."""
        cv = [a for a in answers if a["qid"] == RESUME["id"] and a.get("value")]
        if cv:
            card = frame.locator(CV_CARD)
            human.click(card.locator(".addAttachments"))
            super().fill(frame, questions, cv, files)
            name = files[cv[0]["value"]].name
            try:
                card.locator(".attachmentLabel").filter(has_text=name).first.wait_for(timeout=FORM_WAIT_MS)
            except PlaywrightError:
                raise FillError("SuccessFactors did not take the CV.") from None
            settle(frame.page)
        super().fill(frame, questions, [a for a in answers if a["qid"] != RESUME["id"]], files)
        frame.evaluate("() => document.activeElement.blur()")

    def submit_button(self, frame: Frame) -> Locator:
        return frame.locator(SUBMIT)

    def errors(self, frame: Frame) -> list[str]:
        fine = [text.strip() for text in frame.locator(UPLOADED).all_text_contents()]
        return [text for text in super().errors(frame) if text not in fine]
