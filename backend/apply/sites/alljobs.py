"""AllJobs' job pages (www.alljobs.co.il/Search/UploadSingle.aspx?JobID=<id>). Applying takes an account there; signed
out, the run asks you to sign in.

The card's own "הגשת מועמדות" must never be pressed: it sends the CV kept on AllJobs, with no form in between. The pencil
beside it opens a form to edit before sending: this job's own CV goes in there, and the employer's questions are
answered. Its boxes that offer your details to other employers or an upgraded CV are left alone. Pressed, its own "הגש
מועמדות" counts down for 8 seconds, and only then sends the CV and the answers together.

A job kept for VIP members, or taken only on the employer's site or by phone, says so instead."""
from __future__ import annotations

import re
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from playwright.sync_api import Error as PlaywrightError
from playwright.sync_api import Frame, Locator, Page

from backend.apply import browser
from backend.apply.answers import match_option
from backend.apply.browser import AlreadySent, DeadEnd, FillError
from backend.apply.sites.generic import Generic
from humanbrowser import human

HOSTS = {"alljobs.co.il", "www.alljobs.co.il"}
PATH = "/search/uploadsingle.aspx"
VIP_PATH = "/user/register/creditcard.aspx"  # where it leads you when only VIP members may apply
STATUS = "#hdnUserStatus"                    # "-1_…" while you are signed out
VIP_CARD = ".job-button-send-vip"
EDIT = ".job-setting[ng-click^='ShowSendCVWithEdit(']"  # the pencil, once it opens the form (signed out it doesn't)
DIALOG = "#job-sendcv-contetnt"              # (sic)
FORM = f"{DIALOG} #JobWithMailCtrl"
EXTERNAL = f"{DIALOG} #JobWithExternalLinkCtrl"
CONTACTS = f"{DIALOG} #JobWithContactsCtrl"
ERROR = f"{DIALOG} #ErrorPageCtrl"
SENT = f"{DIALOG} #JobSendCvSuccess"
KEPT_CVS = f"{FORM} #job-user-cv-ddl"        # the CVs kept on AllJobs, with a link to a file box in their place
NEW_CV = ".job-user-cv-link [ng-click^='DisplayCVArea(']"
QUESTION = f"{FORM} [id^=jobq_title_]"
SAID = f"{FORM} :is(#job-sendcv-errorsrv, [class^=job-sendcv-errormsg])"
RESUME = {"id": "resume", "name": "resume", "label": "קורות חיים", "kind": "file", "required": True, "options": [],
          "accept": ".pdf,.doc,.docx", "locator": f"{FORM} #txtFileNew"}
VIP_ONLY = "AllJobs takes applications to this job only from its VIP members."
FORM_WAIT_MS = 20_000
STATUS_WAIT_MS = 2_000


def job_id(url: str) -> str:
    parts = urlsplit(url)
    if (parts.hostname or "").lower() not in HOSTS or parts.path.lower() != PATH:
        return ""
    query = {name.lower(): values[0] for name, values in parse_qs(parts.query).items()}
    return query.get("jobid", "") if query.get("jobid", "").isdigit() else ""


class AllJobs(Generic):
    key = "alljobs"
    name = "AllJobs"

    def matches(self, url: str) -> bool:
        return bool(job_id(url))

    def open(self, page: Page, url: str) -> Frame:
        page.goto(url, wait_until="domcontentloaded")
        if self._card(page, url).locator(VIP_CARD).count():  # signed in or not
            raise DeadEnd(VIP_ONLY)
        return page.main_frame  # `questions` opens the form, once you are signed in

    @staticmethod
    def _card(page: Page, url: str) -> Locator:
        """The job's own card: the page shows similar jobs' too."""
        return page.locator(f"#job-content-bottom{job_id(url)}")

    @staticmethod
    def _signed_in(page: Page) -> bool:
        try:
            return not page.locator(STATUS).get_attribute("value", timeout=STATUS_WAIT_MS).startswith("-1")
        except PlaywrightError:  # still loading
            return False

    def challenge(self, page: Page) -> str:
        if job_id(page.url) and not self._signed_in(page):
            return "login"  # its sign-in asks for your email first: no password box shows yet
        return super().challenge(page)

    def questions(self, frame: Frame, url: str) -> list[dict]:
        if not frame.locator(FORM).count():
            self._open_form(frame.page, url)
        own = [q for q in browser.read_form(frame, within=FORM) if q["kind"] != "file"]  # details AllJobs doesn't have
        return [dict(RESUME), *own, *map(self._question, frame.locator(QUESTION).all())]

    def _open_form(self, page: Page, url: str) -> None:
        if not job_id(page.url):  # signing in led elsewhere
            page.goto(url, wait_until="domcontentloaded")
        if not self._signed_in(page):
            raise FillError("AllJobs still asks you to sign in.")
        if page.locator(f"#job-content-top-scvs{job_id(url)}").filter(has_text="הגשת מועמדות").count():
            raise AlreadySent("AllJobs says you already applied to this job.")
        edit = self._card(page, url).locator(EDIT)
        if not edit.count():
            raise FillError("AllJobs did not offer its form to edit before sending.")
        shows = f"{FORM}, {EXTERNAL}, {CONTACTS}, {ERROR}"
        if not browser.open_with(page, edit, shows, FORM_WAIT_MS):
            raise FillError("AllJobs' form did not open.")
        if page.locator(EXTERNAL).count():
            link = page.locator(f"{EXTERNAL} a[target=_blank]")
            there = f" ({link.first.get_attribute('href')})" if link.count() else ""
            raise DeadEnd(f"This job is applied to on the employer's own site{there}: set that as its Application form link.")
        if page.locator(CONTACTS).count():
            raise DeadEnd("The employer takes applications to this job only through the contact details on its page.")
        if page.locator(ERROR).count():
            if "אקטואלית" in page.locator(ERROR).inner_text():
                raise DeadEnd("This job is no longer posted.")
            raise FillError("AllJobs showed an error instead of its form.")

    @staticmethod
    def _question(title: Locator) -> dict:
        """One of the employer's questions: its title, and after it a block with a row for each answer."""
        name = title.get_attribute("id")
        rows = f"{FORM} #{name} + div > div"
        return {"id": name.replace("_title", ""), "name": name, "label": re.sub(r"^\d+\.\s*", "", title.inner_text().strip()),
                "kind": "choice", "required": True, "accept": "", "locator": rows,
                "options": [t.strip() for t in title.page.locator(rows).all_inner_texts()]}

    def fill(self, frame: Frame, questions: list[dict], answers: list[dict], files: dict[str, Path]) -> None:
        if frame.locator(KEPT_CVS).is_visible():
            human.click(frame.locator(KEPT_CVS).locator(NEW_CV))
        asked = {q["id"]: q for q in questions if q["id"].startswith("jobq_")}
        super().fill(frame, questions, [a for a in answers if a["qid"] not in asked], files)
        for answer in answers:
            if answer["qid"] in asked and answer["value"]:
                q = asked[answer["qid"]]
                choice = match_option(str(answer["value"]), q["options"])
                if choice is None:
                    raise FillError(f"No option “{answer['value']}” for “{q['label']}”")
                human.click(frame.locator(q["locator"]).nth(q["options"].index(choice)))

    def submit_button(self, frame: Frame) -> Locator:
        return frame.locator(f"{FORM} .job-button-send a")

    def errors(self, frame: Frame) -> list[str]:
        if urlsplit(frame.url).path.lower() == VIP_PATH:
            return [VIP_ONLY]
        said = [text.strip() for text in frame.locator(SAID).filter(visible=True).all_inner_texts()]
        return super().errors(frame) + [text for text in said if text]

    def outcome(self, page: Page, before: str = "") -> str:
        return "confirmed" if page.locator(SENT).count() else super().outcome(page, before)
