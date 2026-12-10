"""Ashby job boards (jobs.ashbyhq.com): the form is the posting's Application tab. Each question sits in an element
carrying its field name (data-field-path) and a title; Yes/No questions are two buttons there, not form controls."""
from __future__ import annotations

from urllib.parse import urlsplit, urlunsplit

from playwright.sync_api import Frame, Page

from backend.apply import browser
from backend.apply.model import normalize
from backend.apply.sites.generic import Generic

HOSTS = {"jobs.ashbyhq.com"}
ENTRY = "[data-field-path]"
FORM_WAIT_MS = 20_000
FIRST_NAME_LABELS = {"first name", "שם פרטי"}  # some boards ask the full-name field for the first name only
ENTRIES_JS = """() => [...document.querySelectorAll('[data-field-path]')].filter(e => e.checkVisibility()).map(e => {
  const title = e.querySelector('.ashby-application-form-question-title');
  return {path: e.dataset.fieldPath, label: title ? title.innerText.trim() : '',
          required: !!title && /_required_/.test(title.className),
          yesno: !!e.querySelector('.ashby-application-form-input-yesno'),
          ids: [...new Set([...e.querySelectorAll('[data-rb-q]')].map(c => c.getAttribute('data-rb-q')))]};
})"""


class Ashby(Generic):
    key = "ashby"
    name = "Ashby"

    def matches(self, url: str) -> bool:
        return (urlsplit(url).hostname or "").lower() in HOSTS

    def form_url(self, url: str) -> str:
        """A posting's address with its Application tab: /<board>/<id> → /<board>/<id>/application."""
        parts = urlsplit(url)
        path = parts.path.rstrip("/")
        if len(path.strip("/").split("/")) == 2:
            path += "/application"
        return urlunsplit(parts._replace(path=path))

    def open(self, page: Page, url: str) -> Frame:
        page.goto(url, wait_until="domcontentloaded")
        for _ in range(FORM_WAIT_MS // 500):
            if frame := browser.frame_with(page, ENTRY):
                return frame
            page.wait_for_timeout(500)
        return super().open(page, url)  # no form where expected (a closed job, a new layout): look like any page

    def questions(self, frame: Frame, url: str) -> list[dict]:
        found = {q["id"]: q for q in browser.read_form(frame)}  # tags each control with data-rb-q
        out = []
        for entry in frame.evaluate(ENTRIES_JS):
            path, label = entry["path"], entry["label"]
            locator = f'[data-field-path="{path}"]'
            if entry["yesno"]:
                out.append({"id": path, "label": label, "kind": "yes_no", "required": entry["required"],
                            "options": ["Yes", "No"], "name": path, "accept": "",
                            "locator": f"{locator} .ashby-application-form-input-yesno"})
                continue
            inside = [found[i] for i in entry["ids"] if i in found]
            if len(inside) > 1 and all(q["kind"] == "checkbox" for q in inside):  # tick the ones that apply
                out.append({"id": path, "label": label, "kind": "multi_choice", "required": entry["required"],
                            "options": [q["label"] for q in inside], "name": path, "accept": "", "locator": locator})
                continue
            if len(inside) == 1:  # the usual case: the entry's title names its one control; its path is a stable id
                name = "first_name" if path == "_systemfield_name" and normalize(label) in FIRST_NAME_LABELS else path
                inside = [{**inside[0], "id": path, "label": label or inside[0]["label"], "name": name,
                           "required": entry["required"] or inside[0]["required"]}]
            out += inside
        return out
