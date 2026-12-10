"""Greenhouse job boards (job-boards.greenhouse.io): the form is on the job page. Its questions are read from the
page and completed from Greenhouse's public API (the labels of file fields, required flags, dropdown options)."""
from __future__ import annotations

import re
from urllib.parse import urlsplit

from playwright.sync_api import Error as PlaywrightError
from playwright.sync_api import Frame, Page

from backend.apply import browser
from backend.apply.sites.generic import Generic
from backend.feed.boards import http_get

HOSTS = {"job-boards.greenhouse.io", "job-boards.eu.greenhouse.io", "boards.greenhouse.io"}
API = "https://boards-api.greenhouse.io/v1/boards/{board}/jobs/{job_id}?questions=true"
KINDS = {"input_text": "text", "textarea": "long_text", "input_file": "file",
         "multi_value_single_select": "choice", "multi_value_multi_select": "multi_choice"}
PAGE_NAMES = {"candidate-location": "location"}  # page controls whose API field has another name
# asked on the page but not always listed by the API: the phone's country, and the US self-identification questions
PAGE_ONLY = {"country", "gender", "race", "hispanic_ethnicity", "veteran_status", "disability_status"}
FORM_WAIT_MS = 20_000


def parse(url: str) -> tuple[str, str] | None:
    """(board, job id) of a Greenhouse job page."""
    parts = urlsplit(url)
    m = re.fullmatch(r"/([\w-]+)/jobs/(\d+)/?", parts.path)
    return (m[1], m[2]) if m and (parts.hostname or "").lower() in HOSTS else None


def api_fields(data: dict) -> dict[str, dict]:
    """{field name: {label, kind, required, options}} of the questions Greenhouse lists for the job: each question's
    first field (a required cover letter is asked as text), hidden fields left out."""
    questions = list(data.get("questions") or []) + list(data.get("location_questions") or [])
    for block in data.get("compliance") or []:
        questions += block.get("questions") or []
    out = {}
    for q in questions:
        fields = q.get("fields") or []
        if not fields:
            continue
        field = fields[0]
        if field["name"] == "cover_letter" and q.get("required"):
            field = next((f for f in fields if f["name"] == "cover_letter_text"), field)
        kind = KINDS.get(field.get("type"))
        if kind is None:
            continue
        options = [v["label"] for v in field.get("values") or []]
        if kind == "choice" and options == ["Yes", "No"]:
            kind = "yes_no"
        out[field["name"]] = {"label": q.get("label", ""), "kind": kind, "required": bool(q.get("required")),
                              "options": options}
    return out


def _form_frame(page: Page) -> Frame | None:
    """The frame showing Greenhouse's form: the job page itself, or the board's iframe on a company's careers page."""
    for _ in range(FORM_WAIT_MS // 500):
        for frame in page.frames:
            try:
                if frame.locator("#first_name").count():
                    return frame
            except PlaywrightError:  # a frame that went away while loading
                continue
        page.wait_for_timeout(500)
    return None


class Greenhouse(Generic):
    key = "greenhouse"
    name = "Greenhouse"

    def matches(self, url: str) -> bool:
        return (urlsplit(url).hostname or "").lower() in HOSTS

    def open(self, page: Page, url: str) -> Frame:
        page.goto(url, wait_until="domcontentloaded")
        frame = _form_frame(page)
        if frame is None:  # no form where expected (a closed job, a new layout): look for it like any page
            return super().open(page, url)
        return frame

    def _api(self, url: str) -> dict[str, dict]:
        where = parse(url)
        if where is None:
            return {}
        try:
            return api_fields(http_get(API.format(board=where[0], job_id=where[1])))
        except Exception:  # the API is a help, not a need: without it the page alone is read
            return {}

    def questions(self, frame: Frame, url: str) -> list[dict]:
        found = browser.read_form(frame)
        api = self._api(url)
        if not api:
            return found
        if "cover_letter_text" in api and not any(q["id"] == "cover_letter_text" for q in found):
            typed_letter = frame.locator("[data-testid=cover_letter-text]")
            if typed_letter.count():
                typed_letter.first.click()  # "Enter manually" shows the cover letter's text box
                found = browser.read_form(frame)
        out = []
        for q in found:
            name = PAGE_NAMES.get(q["id"], q["id"])
            info = api.get(name)
            if info is None and name not in PAGE_ONLY:
                continue  # page parts that aren't questions (the phone's country search, hidden helpers)
            if info:
                q = {**q, "label": info["label"] if q["kind"] == "file" else q["label"],
                     "kind": q["kind"] if info["kind"] == "text" else info["kind"],
                     "required": info["required"], "options": info["options"] or q["options"]}
            out.append({**q, "name": name})
        return out

    def outcome(self, page: Page, before: str = "") -> str:
        if any("/confirmation" in frame.url for frame in page.frames):  # the job page, or the board's iframe
            return "confirmed"
        return super().outcome(page, before)

    def enter_code(self, page: Page, code: str) -> None:
        """Greenhouse asks for an emailed security code with one box per character, then Submit again."""
        boxes = page.locator("input[maxlength='1']").filter(visible=True)
        if 1 < len(code) <= boxes.count():
            for i, char in enumerate(code):
                boxes.nth(i).fill(char)
            self.submit(page.main_frame)
        else:
            super().enter_code(page, code)
