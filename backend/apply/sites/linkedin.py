"""LinkedIn Easy Apply (www.linkedin.com/jobs/view/<id>): the posting's button opens a dialog of a few steps (contact
details, resume, the company's questions), gone through with Next, then Review and Submit application. LinkedIn makes
up the fields' ids anew each time, so a question is known by its words, and a button by what it says. It keeps you
signed in in the app's browser.

LinkedIn's terms forbid automation and it can restrict an account it suspects, so the recipe is `careful`: see
runner.py for how rarely it runs and what is left to you. Here, everything is done with the mouse, the wheel and the
keys, at the pace of someone in no hurry: nothing is set, clicked or scrolled by script, no mark is left on the page,
and what covers a button stops the run. LinkedIn fills in what it knows about you; what it got right is left alone. It
also picks a resume you sent before: the CV made for this job is always uploaded in its place."""
from __future__ import annotations

import json
import random
import re
from pathlib import Path
from urllib.parse import urlsplit

from playwright.sync_api import Error as PlaywrightError
from playwright.sync_api import Frame, Locator, Page

from backend.apply import browser
from backend.apply.answers import YES, match_option, national_number
from backend.apply.browser import AlreadySent, DeadEnd, FillError, NotSent
from backend.apply.model import normalize
from backend.apply.sites.generic import settle
from backend.apply.sites.recipe import Recipe
from backend.postings import normalize_url
from humanbrowser import human

HOST = re.compile(r"(^|\.)linkedin\.com$")
JOB = "linkedin.com/jobs/view/"                          # how normalize_url writes a job's link
CHECK = re.compile(r"^/(checkpoint|authwall|login|uas)\b")  # pages between you and the job
SIGN_IN = "[data-tracking-control-name=public_jobs_nav-header-signin]"  # on a posting when you are signed out
EASY_APPLY = "[aria-label^='Easy Apply to']"
ELSEWHERE = "[aria-label*='on company website']"
APPLIED = re.compile(r"^\s*application submitted\s*$", re.I)
CLOSED = re.compile(r"^\s*no longer accepting applications\s*$", re.I)
DIALOG = "dialog[open]"
NEXT = re.compile(r"^(next|review)$", re.I)
SUBMIT = re.compile(r"^submit application$", re.I)
STEP = re.compile(r"\b(\d+)/\d+ pages\b")              # how the dialog counts its steps
SENT = re.compile(r"^\s*(application (sent|submitted)|your application was sent\b.*)\s*$", re.I)
UPLOAD = re.compile(r"^upload resume$", re.I)
RESUMES = DIALOG + " input[type=radio]:is([aria-label$='.pdf' i], [aria-label$='.doc' i], [aria-label$='.docx' i])"
RESUME = {"id": "resume", "name": "resume", "label": "Resume", "kind": "file", "required": True, "options": [],
          "accept": "", "locator": RESUMES}               # the resumes you sent before, one of them picked
COUNTRY_CODE = re.compile(r"country code", re.I)
FOLLOW = re.compile(r"^follow\b", re.I)                  # ticked by LinkedIn: following is not applying

NOT_TAKEN = "LinkedIn did not take the CV."

PACE = human.SLOW
READ_MS = (20_000, 45_000)   # reading the posting before Easy Apply
LOOK_MS = (2_500, 12_000)    # reading a step: longer for one with more to read
FIELD_MS = (900, 3_500)      # before each field
DONE_MS = (3_000, 8_000)     # reading that it was sent
WORD_MS = 200
OPEN_WAIT_MS = 20_000
STEP_WAIT_MS = 15_000
PICKER_WAIT_MS = 15_000      # for the file picker to open
UPLOAD_WAIT_MS = 20_000
TABS = 60                    # at most, to reach a field with the keyboard
FEW = 8                      # options further away than this are typed towards


def _pause(page: Page, span: tuple[float, float]) -> None:
    page.wait_for_timeout(random.uniform(*span))


def _key(page: Page, name: str) -> None:
    page.keyboard.press(name, delay=random.uniform(*PACE.key_hold_ms))
    _pause(page, PACE.key_ms)


def _says(held: str, value: str) -> bool:
    """Whether a field already says the answer: the same words, or the same phone number however it is written."""
    numbers = sorted((re.sub(r"\D", "", s).lstrip("0") for s in (held, value)), key=len)
    return normalize(held) == normalize(value) or len(numbers[0]) >= 7 and numbers[1].endswith(numbers[0])


def _picked(select: Locator) -> str:
    """The words of a dropdown's picked option (its value is a code)."""
    return select.evaluate("(s) => (s.selectedOptions[0]?.label || '').trim()")


class LinkedIn(Recipe):
    key = "linkedin"
    name = "LinkedIn Easy Apply"
    careful = True

    def matches(self, url: str) -> bool:
        host = (urlsplit(url).hostname or "").lower()
        return bool(HOST.search(host)) and normalize_url(url)[0].startswith(JOB)

    def form_url(self, url: str) -> str:
        path = "/" + normalize_url(url)[0].partition("/")[2] + "/"
        return urlsplit(url)._replace(scheme="https", netloc="www.linkedin.com", path=path, query="",
                                      fragment="").geturl()

    def open(self, page: Page, url: str) -> Frame:
        """Only the posting: Easy Apply is pressed once nothing stands between you and it (challenge)."""
        page.goto(url, wait_until="domcontentloaded")
        settle(page)
        return page.main_frame

    def challenge(self, page: Page) -> str:
        try:
            if CHECK.match(urlsplit(page.url).path) or page.locator(SIGN_IN).filter(visible=True).count():
                return "login"
        except PlaywrightError:  # it is going to another page, as you sign in
            return "login"
        return super().challenge(page)

    # ---- the posting
    def _easy_apply(self, frame: Frame, url: str) -> None:
        """Read the posting and open its Easy Apply dialog."""
        page = frame.page
        if normalize_url(url)[0] not in page.url:  # you signed in, and LinkedIn took you somewhere else
            page.goto(self.form_url(url), wait_until="domcontentloaded")
            settle(page)
        button = page.locator(EASY_APPLY).filter(visible=True).first
        for _ in range(OPEN_WAIT_MS // 500):
            if button.count():
                break
            self._stop_if_it_cannot_work(page)
            page.wait_for_timeout(500)
        else:
            raise FillError("The posting shows no Easy Apply button.")
        human.read(page.locator("main").first, random.uniform(*READ_MS), PACE)
        self.press(button)
        try:
            self._button(frame, NEXT).or_(self._button(frame, SUBMIT)).first.wait_for(timeout=OPEN_WAIT_MS)
        except PlaywrightError:
            raise FillError("LinkedIn's Easy Apply dialog did not open.") from None

    @staticmethod
    def _stop_if_it_cannot_work(page: Page) -> None:
        posting = page.locator("main")
        if posting.get_by_text(APPLIED).filter(visible=True).count():
            raise AlreadySent("LinkedIn says you already applied to this job.")
        if posting.get_by_text(CLOSED).filter(visible=True).count():
            raise DeadEnd("LinkedIn no longer accepts applications for this job.")
        if page.locator(ELSEWHERE).filter(visible=True).count():
            raise DeadEnd("This job is applied for on the company's own site: open it from LinkedIn, and set that page "
                          "as the job's Application form link.")

    # ---- the dialog
    @staticmethod
    def _button(frame: Frame, says: re.Pattern) -> Locator:
        return frame.locator(DIALOG).get_by_role("button", name=says).filter(visible=True)

    def questions(self, frame: Frame, url: str) -> list[dict]:
        """The step's fields. One LinkedIn filled in is no longer required: without an answer of yours, it stays."""
        if not frame.locator(DIALOG).count():
            self._easy_apply(frame, url)
        words = len(frame.locator(DIALOG).first.inner_text().split())
        frame.page.wait_for_timeout(min(max(words * WORD_MS, LOOK_MS[0]), LOOK_MS[1]) * random.uniform(0.8, 1.2))
        resumes = frame.locator(RESUMES)
        out = [dict(RESUME)] if resumes.count() or self._button(frame, UPLOAD).count() else []
        group = resumes.first.get_attribute("name") if resumes.count() else ""
        for q in browser.read_form(frame, within=DIALOG, mark=False):
            if FOLLOW.match(q["label"]) or group and q["name"] == group:
                continue
            q["id"] = q["name"] = normalize(q["label"]).replace(" ", "_") or "field"
            if same := sum(o["name"] == q["name"] for o in out):
                q["id"] += f"#{same + 1}"
            q["required"] = q["required"] and not self._held(frame.locator(q["locator"]), q["kind"])
            out.append(q)
        return out

    @staticmethod
    def _held(control: Locator, kind: str) -> str:
        """What a field holds already ("" while nothing is picked)."""
        if not control.count() or kind == "checkbox":
            return ""
        if control.first.get_attribute("type") == "radio":
            picked = [r for r in control.all() if r.is_checked()]
            return picked[0].input_value() if picked else ""
        select = browser.element(control.first)["tag"] == "select"
        return _picked(control.first) if select else control.first.input_value()

    def fill(self, frame: Frame, questions: list[dict], answers: list[dict], files: dict[str, Path]) -> None:
        by_id = {q["id"]: q for q in questions}
        for answer in answers:
            q, value = by_id.get(answer["qid"]), answer.get("value")
            if q is None or value in ("", None, []):
                continue
            _pause(frame.page, FIELD_MS)
            self._answer(frame, q, ", ".join(value) if isinstance(value, list) else str(value), files)
        follow = frame.locator(DIALOG).get_by_role("checkbox", name=FOLLOW)
        if follow.count() and follow.is_checked():
            self.press(self._label(frame, follow))

    def _answer(self, frame: Frame, q: dict, value: str, files: dict[str, Path]) -> None:
        if q["id"] == RESUME["id"]:
            if value not in files:
                raise FillError(f"No file for “{q['label']}”")
            return self._upload(frame, files[value])
        control = frame.locator(q["locator"])
        if not control.count():
            raise FillError(f"The field “{q['label']}” could not be found again.")
        what = browser.element(control.first)
        if what["type"] == "checkbox":
            if control.first.is_checked() != (normalize(value) in YES):
                self.press(self._label(frame, control.first))
        elif what["type"] == "radio":
            option = control.nth(self._index(value, q["options"], q["label"]))
            if not option.is_checked():
                self.press(self._label(frame, option))
        elif _says(self._held(control, q["kind"]), value):
            return
        elif what["tag"] == "select":
            self._choose(control.first, value, q["label"])
        elif what["role"] == "combobox" or control.first.get_attribute("aria-autocomplete") == "list":
            self._search(frame, control.first, value, q["label"])
        else:
            if what["type"] == "tel":
                code = frame.locator(DIALOG).get_by_role("combobox", name=COUNTRY_CODE)
                value = national_number(value, _picked(code.first) if code.count() else "")
            self._type(control.first, value if what["tag"] == "textarea" else " ".join(value.split()))
            _key(frame.page, "Tab")

    @staticmethod
    def _index(value: str, options: list[str], label: str) -> int:
        choice = match_option(value, options)
        if choice is None:
            raise FillError(f"No option “{value}” for “{label}”")
        return options.index(choice)

    @staticmethod
    def _label(frame: Frame, control: Locator) -> Locator:
        """What a person clicks for a control: its label (LinkedIn hides its boxes and buttons), else the control."""
        label = frame.locator(f"label[for={json.dumps(control.get_attribute('id') or '')}]").filter(visible=True)
        return label.first if label.count() else control

    def press(self, target: Locator) -> None:
        """Bring it into view with the wheel, travel there and click; never through something that covers it."""
        human.scroll_to(target, PACE)
        try:
            human.click(target, pace=PACE, fallback=False)
        except human.Unreachable:
            raise NotSent("A button or field could not be reached: something covers it.") from None

    def _type(self, box: Locator, value: str) -> None:
        self.press(box)
        if box.input_value():
            _key(box.page, "ControlOrMeta+a")
            _key(box.page, "Backspace")
        human.type_keys(box, value, PACE)

    def _choose(self, select: Locator, value: str, label: str) -> None:
        """Pick a dropdown's option with the keyboard: a mouse would open a list outside the page."""
        page, options = select.page, select.evaluate("(s) => [...s.options].map((o) => (o.label || o.text).trim())")
        to = self._index(value, options, label)
        for _ in range(TABS):
            if select.evaluate("(s) => s.getRootNode().activeElement === s"):
                break
            _key(page, "Tab")
        else:
            raise FillError(f"The keyboard does not reach “{label}”.")
        at = lambda: select.evaluate("(s) => s.selectedIndex")  # noqa: E731
        if abs(to - at()) > FEW:
            for char in options[to][:4]:
                page.keyboard.type(char, delay=random.uniform(*PACE.key_hold_ms))
                _pause(page, PACE.key_ms)
        away = to - at()
        for _ in range(abs(away)):
            _key(page, "ArrowDown" if away > 0 else "ArrowUp")
        if at() != to:
            raise FillError(f"“{value}” could not be picked for “{label}”.")

    def _search(self, frame: Frame, box: Locator, value: str, label: str) -> None:
        """Type into a search box and click the suggestion for the answer."""
        self._type(box, value)
        options = frame.locator("[role=option]").filter(visible=True)
        try:
            options.first.wait_for(state="visible", timeout=OPEN_WAIT_MS)
        except PlaywrightError:
            raise FillError(f"No option “{value}” for “{label}”") from None
        _pause(frame.page, FIELD_MS)
        texts = [t.strip() for t in options.all_inner_texts()]
        choice = match_option(value, texts) or browser.starting_with(value, texts)
        if choice is None:
            raise FillError(f"No option “{value}” for “{label}”")
        self.press(options.nth(texts.index(choice)))

    @staticmethod
    def _resumes(frame: Frame) -> list[tuple]:
        """The resumes LinkedIn has of yours: (its id on the page, its file's name, whether it is picked)."""
        cards = frame.locator(RESUMES).all()
        return [(r.get_attribute("id"), r.get_attribute("aria-label"), r.is_checked()) for r in cards]

    def _upload(self, frame: Frame, file: Path) -> None:
        """Upload the CV, and see that it is the one picked: not one you sent before, even of the same name."""
        page, button = frame.page, self._button(frame, UPLOAD)
        old = [id for id, name, _ in self._resumes(frame) if name == file.name]
        human.scroll_to(button, PACE)
        try:
            with page.expect_file_chooser(timeout=PICKER_WAIT_MS) as chooser:
                self.press(button)
            _pause(page, FIELD_MS)  # finding the file
            chooser.value.set_files(str(file))
        except PlaywrightError:
            raise FillError(NOT_TAKEN) from None
        for _ in range(UPLOAD_WAIT_MS // 500):
            page.wait_for_timeout(500)
            now = [(id, picked) for id, name, picked in self._resumes(frame) if name == file.name]
            if len(now) > len(old) and any(picked and id not in old for id, picked in now):
                return
        raise FillError(NOT_TAKEN)

    # ---- its steps
    @staticmethod
    def _step(frame: Frame) -> str:
        """The step showing: its number, else all it says."""
        said = " ".join(frame.locator(DIALOG).all_inner_texts())
        number = STEP.search(said)
        return number.group(1) if number else said

    def next_page(self, frame: Frame) -> bool:
        button, before = self._button(frame, NEXT), self._step(frame)
        if not button.count():
            return False
        self.press(button.first)
        for _ in range(STEP_WAIT_MS // 500):
            frame.page.wait_for_timeout(500)
            if refused := browser.form_errors(frame):
                raise FillError(f"LinkedIn did not go on to the next step: {'; '.join(refused)}")
            if self._step(frame) not in ("", before):
                return True
        raise FillError("LinkedIn did not go on to the next step.")

    def submit_button(self, frame: Frame) -> Locator:
        return self._button(frame, SUBMIT)

    def outcome(self, page: Page, before: str = "") -> str:
        if page.get_by_text(SENT).filter(visible=True).count():
            _pause(page, DONE_MS)
            return "confirmed"
        return "error" if browser.form_errors(page.main_frame) else ""
