"""Greenhouse job boards (job-boards.greenhouse.io): the form is on the job page. Its questions are read from the
page and completed from Greenhouse's public API (the labels of file fields, required flags, dropdown options)."""
from __future__ import annotations

import re
from urllib.parse import parse_qs, urlsplit

from playwright.sync_api import Frame, Page

from backend.apply import browser
from backend.apply.sites.generic import Generic
from backend.feed.boards import http_get
from humanbrowser import human

HOSTS = {"job-boards.greenhouse.io", "job-boards.eu.greenhouse.io", "boards.greenhouse.io",
         "boards.eu.greenhouse.io"}
API = "https://boards-api.greenhouse.io/v1/boards/{board}/jobs/{job_id}?questions=true"
EDUCATION_API = "https://boards-api.greenhouse.io/v1/boards/{board}/education/{kind}"
# the job's "education" flag when its form asks for education: whether that is required ("education_hidden": not asked)
ASKS_EDUCATION = {"education_required": True, "education_optional": False}
KINDS = {"input_text": "text", "textarea": "long_text", "input_file": "file",
         "multi_value_single_select": "choice", "multi_value_multi_select": "multi_choice"}
PAGE_NAMES = {"candidate-location": "location"}  # page controls whose API field has another name
# the US self-identification questions: often not listed by the API, and on the page their options show once opened
SELF_ID = {"gender", "race", "hispanic_ethnicity", "veteran_status", "disability_status"}
# asked on the page but not always listed by the API: the phone's country, the self-identification questions, and the
# education block's school and years
PAGE_ONLY = {"country", "school", "start-year", "end-year", *SELF_ID}
ROW = re.compile(r"--\d+$")  # the education block numbers its controls by row: degree--0, degree--1 after "Add another"
FORM_WAIT_MS = 20_000


def parse(url: str) -> tuple[str, str] | None:
    """(board, job id) of a Greenhouse job page, or of its form alone (/embed/job_app?for=<board>&token=<id>)."""
    parts = urlsplit(url)
    if (parts.hostname or "").lower() not in HOSTS:
        return None
    if parts.path.rstrip("/") == "/embed/job_app":
        query = parse_qs(parts.query)
        board, job_id = query.get("for", [""])[0], query.get("token", [""])[0]
        return (board, job_id) if board and job_id.isdigit() else None
    m = re.fullmatch(r"/([\w-]+)/jobs/(\d+)/?", parts.path)
    return (m[1], m[2]) if m else None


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


def education_fields(data: dict, board: str) -> dict[str, dict]:
    """Degree and discipline with Greenhouse's options, when the job asks for education. The API lists the education
    block only as a flag; its school is a search over thousands of schools, read from the page like its years."""
    if data.get("education") not in ASKS_EDUCATION:
        return {}
    required = ASKS_EDUCATION[data["education"]]
    return {name: {"label": name.title(), "kind": "choice", "required": required,
                   "options": [item["text"] for item in
                               http_get(EDUCATION_API.format(board=board, kind=name + "s")).get("items") or []]}
            for name in ("degree", "discipline")}


class Greenhouse(Generic):
    key = "greenhouse"
    name = "Greenhouse"

    def matches(self, url: str) -> bool:
        return (urlsplit(url).hostname or "").lower() in HOSTS

    def open(self, page: Page, url: str) -> Frame:
        page.goto(url, wait_until="domcontentloaded")
        for _ in range(FORM_WAIT_MS // 500):  # the job page itself, or the board's iframe on a company's careers page
            if frame := browser.frame_with(page, "#first_name"):
                return frame
            page.wait_for_timeout(500)
        return super().open(page, url)  # no form where expected (a closed job, a new layout): look like any page

    def _api(self, url: str) -> dict[str, dict]:
        where = parse(url)
        if where is None:
            return {}
        try:
            data = http_get(API.format(board=where[0], job_id=where[1]))
            return {**api_fields(data), **education_fields(data, where[0])}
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
                human.click(typed_letter.first)  # "Enter manually" shows the cover letter's text box
                found = browser.read_form(frame)
        out = []
        for q in found:
            name = PAGE_NAMES.get(q["id"], ROW.sub("", q["id"]))
            info = api.get(name)
            if info is None and name not in PAGE_ONLY:
                continue  # page parts that aren't questions (the phone's country search, hidden helpers)
            if info:
                q = {**q, "label": info["label"] if q["kind"] == "file" else q["label"],
                     "kind": q["kind"] if info["kind"] == "text" else info["kind"],
                     "required": info["required"], "options": info["options"] or q["options"]}
            elif name in SELF_ID and not q["options"]:
                q = {**q, "options": browser.combobox_options(frame, frame.locator(q["locator"]).first)}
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
