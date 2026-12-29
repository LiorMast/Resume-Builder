"""Workday (<company>.wd<n>.myworkdayjobs.com/<site>/job/...): applying takes an account on the company's Workday. The
recipe signs in before it applies, from the header of the job's own page: with Google when the site offers it (the app's
browser keeps your Google sign-in), otherwise by email, going to that sign-in form for the run to sign in with the
password saved in the browser, or to ask you to. Then it goes to the job's "Apply Manually". (There, some companies ask
you to make an account first, with password boxes of its own beside the header's sign-in.) A site with no Sign In in its
header is signed in to on the application's own first step, the same way.

The application is a few steps (My Information, My Experience, Application Questions, Voluntary Disclosures), each
gone through with "Save and Continue", then Review, whose same footer button is Submit. Workday saves each step as a
draft on your account; nothing is applied for before Submit.

Every field is a block (data-automation-id="formField-<name>") holding one label, a * when required, and one widget:
a text box, radio buttons, check boxes, a list button (it opens a list of options), a "prompt" (a search box that
picks from a tree of options, its picks shown as pills), a date in month/day/year parts, or the CV upload. A field
that already holds a value (your Workday profile, or an earlier run's draft) is not asked for as required."""
from __future__ import annotations

import random
import re
from pathlib import Path
from urllib.parse import urlsplit

from playwright.sync_api import Error as PlaywrightError
from playwright.sync_api import Frame, Locator, Page

from backend.apply import browser
from backend.apply.answers import match_option, national_number
from backend.apply.browser import DeadEnd, FillError
from backend.apply.model import normalize
from backend.apply.sites.generic import Generic, confirmed, settle
from humanbrowser import human

HOST = re.compile(r"(^|\.)myworkday(jobs|site)\.com$")
FLOW = "[data-automation-id=applyFlowPage]"
FIELD = "[data-automation-id^=formField-]"
FORM = f"{FLOW}:not(:has(input[type=password])) {FIELD}"  # the application's fields, never its sign-in step's
APPLY_PATH = re.compile(r"/apply(/.*)?$")
POSTING = "[data-automation-id=jobPostingPage]"
GONE = "[data-automation-id=errorContainer], [data-automation-id=invalid-content]"  # on the job's page, on its form's
GONE_TEXT = re.compile("doesn.t exist", re.I)
HEADER_SIGN_IN = "[data-automation-id=utilityButtonSignIn]"
HEADER_ACCOUNT = "[data-automation-id=utilityButtonAccountTasksMenu]"  # in its place once you are signed in
SIGN_IN_WITH_GOOGLE = "[data-automation-id=GoogleSignInButton]"
SIGN_IN_WITH_EMAIL = "[data-automation-id=SignInWithEmailButton]"
SIGN_IN_LINK = "[data-automation-id=signInLink]"  # on the form for making an account, which may show first
SIGN_IN = f"{SIGN_IN_WITH_GOOGLE}, {SIGN_IN_WITH_EMAIL}, input[type=password]"
STEP = "[data-automation-id=progressBarActiveStep]"
FOOTER_NEXT = "[data-automation-id=pageFooterNextButton]"
ERRORS = "[data-automation-id=errorHeading], [data-automation-id=errorMessage]"
# a list button's open list (its picked value shows as a pill list of the same role, which has an automation id)
LIST_OPTIONS = "ul[role=listbox]:not([data-automation-id]) [role=option]"
PROMPT_OPTIONS = "[data-automation-id=activeListContainer] [role=option]"
PILL = "[data-automation-id=selectedItem]"
SUBMIT = re.compile(r"^\s*submit\s*$", re.I)
FLOW_WAIT_MS = 20_000
SIGN_IN_WAIT_MS = 10_000
STEP_WAIT_MS = 15_000
OPTIONS_WAIT_MS = 3_000
SEARCH_WAIT_MS = 1_500
UPLOAD_WAIT_MS = 20_000

# One entry per field block: what its widget is and what it already holds. Labels are a field's <label>, or its
# fieldset's legend; a generic one ("Please Select One") gives way to its section's heading.
READ_JS = "(sel) => {" + browser._JS_HELPERS + r"""
const out = [];
for (const block of document.querySelectorAll(sel.field)) {
  if (!block.checkVisibility()) continue;
  const id = block.getAttribute("data-fkit-id") || block.getAttribute("data-automation-id");
  const title = block.querySelector("legend") || block.querySelector("label");
  let label = textOf(title).replace(/\s*\*\s*$/, "");
  if (/^(please )?select( one)?$/i.test(label)) {
    let section = block.parentElement;
    while (section && !section.querySelector("h4")) section = section.parentElement;
    label = section ? textOf(section.querySelector("h4")) : label;
  }
  const required = !!(title && title.querySelector("abbr"));
  const name = block.getAttribute("data-automation-id").slice("formField-".length)
    || (block.getAttribute("data-fkit-id") || "").split("--").pop();
  const boxes = [...block.querySelectorAll("input[type=checkbox]")];
  const radios = [...block.querySelectorAll("input[type=radio]")];
  const text = block.querySelector("textarea, input[type=text]:not([data-uxi-widget-type]), input:not([type])");
  let widget, kind, options = [], filled = false;
  if (block.querySelector("input[type=file]")) {
    widget = kind = "file"; filled = !!block.querySelector("[data-automation-id=file-upload-successful]");
  } else if (block.querySelector("button[aria-haspopup=listbox]")) {
    const b = block.querySelector("button[aria-haspopup=listbox]");
    widget = "list"; kind = "choice"; filled = !/^select one$/i.test(clean(b.innerText));
  } else if (block.querySelector("input[data-uxi-widget-type=selectinput]")) {
    widget = "prompt"; kind = "text"; filled = !!block.querySelector(sel.pill);
  } else if (block.querySelector("[data-automation-id=dateInputWrapper]")) {
    widget = "date"; kind = "date";
    filled = [...block.querySelectorAll("input")].some((i) => /\d/.test(i.value));
  } else if (radios.length) {
    widget = "radio"; kind = "choice"; options = radios.map((r) => labelOf(r) || r.value);
    filled = radios.some((r) => r.checked);
  } else if (boxes.length > 1) {
    widget = "checks"; kind = "multi_choice"; options = boxes.map(labelOf);
    filled = boxes.some((c) => c.checked);
  } else if (boxes.length) {
    widget = "check"; kind = "checkbox"; label = label || labelOf(boxes[0]); filled = boxes[0].checked;
  } else if (text) {
    widget = "text"; kind = text.tagName === "TEXTAREA" ? "long_text" : "text"; filled = !!text.value.trim();
  } else continue;
  out.push({id, name, label, required: required && !filled, kind, widget, options});
}
return out;
}"""


def _texts(locator: Locator) -> list[str]:
    return [t.strip() for t in locator.all_inner_texts()]


def _loose(value: str, options: list[str]) -> str | None:
    """The option for a value as answers match it, else one starting with or holding it (LinkedIn → Linkedin Jobs)."""
    found = match_option(value, options) or browser.starting_with(value, options)
    if found is None:
        typed = normalize(value)
        found = next((o for o in options if typed and typed in normalize(o)), None)
    return found


def _wait_options(frame: Frame, selector: str) -> Locator:
    options = frame.locator(selector).filter(visible=True)
    try:
        options.first.wait_for(state="visible", timeout=OPTIONS_WAIT_MS)
    except PlaywrightError:
        pass
    return options


def _date_parts(value: str) -> dict[str, str]:
    """{"Month", "Day", "Year"} of a date written YYYY-MM-DD, DD/MM/YYYY, MM/YYYY or YYYY (Israeli order)."""
    if m := re.fullmatch(r"(\d{4})-(\d{1,2})(?:-(\d{1,2}))?", value):
        year, month, day = m.groups()
    elif m := re.fullmatch(r"(?:(\d{1,2})[/.])?(\d{1,2})[/.](\d{4})", value):
        day, month, year = m.groups()
    elif m := re.fullmatch(r"\d{4}", value):
        year, month, day = m.group(), None, None
    else:
        raise FillError(f"“{value}” is not a date")
    return {k: v.zfill(2) if k != "Year" else v for k, v in (("Month", month), ("Day", day), ("Year", year)) if v}


class Workday(Generic):
    key = "workday"
    name = "Workday"

    def matches(self, url: str) -> bool:
        parts = urlsplit(url)
        return bool(HOST.search((parts.hostname or "").lower())) and "/job/" in parts.path

    @staticmethod
    def _job_url(url: str) -> str:
        parts = urlsplit(url)
        return parts._replace(path=APPLY_PATH.sub("", parts.path.rstrip("/")), query="", fragment="").geturl()

    def form_url(self, url: str) -> str:
        return self._job_url(url) + "/apply/applyManually"

    def open(self, page: Page, url: str) -> Frame:
        page.goto(self._job_url(url), wait_until="domcontentloaded")
        self._wait(page, POSTING)
        header = page.locator(HEADER_SIGN_IN).filter(visible=True)
        if (header.count() and browser.open_with(page, header, SIGN_IN, SIGN_IN_WAIT_MS)
                and not self._sign_in(page, HEADER_ACCOUNT)):
            return page.main_frame  # `questions` goes on to the application
        self._apply(page, url)
        return page.main_frame

    def _apply(self, page: Page, url: str) -> None:
        """Go to the application: to its first step when you are signed in, else to its sign-in step's email form."""
        page.goto(self.form_url(url), wait_until="domcontentloaded")
        if not self._wait(page, f"{SIGN_IN}, {FORM}"):
            raise FillError("Workday's application did not open: the job may have closed.")
        if page.locator(FORM).filter(visible=True).count() or self._sign_in(page, FORM):
            self._loaded(page)

    @staticmethod
    def _wait(page: Page, shows: str) -> bool:
        """Whether an element matching `shows` came up; a page saying that the job is gone ends the run."""
        try:
            page.locator(f"{shows}, {GONE}").filter(visible=True).first.wait_for(state="attached", timeout=FLOW_WAIT_MS)
        except PlaywrightError:
            return False
        if page.locator(GONE).filter(has_text=GONE_TEXT).count():
            raise DeadEnd("This job is no longer posted.")
        return True

    @staticmethod
    def _sign_in(page: Page, done: str) -> bool:
        """Sign in with Google, when offered: whether that led to an element matching `done`. Otherwise go to the email
        sign-in form, which is left for the run."""
        google = page.locator(SIGN_IN_WITH_GOOGLE).filter(visible=True)
        if google.count() and browser.open_with(page, google, done, FLOW_WAIT_MS):
            return True
        email = page.locator(SIGN_IN_WITH_EMAIL).filter(visible=True)
        if email.count():
            browser.open_with(page, email, "input[type=password]", SIGN_IN_WAIT_MS)
        link = page.locator(SIGN_IN_LINK).filter(visible=True)
        if link.count():
            human.click(link.first)
        return False

    @staticmethod
    def _loaded(page: Page) -> None:
        """Wait for a step to be drawn whole: Workday draws its fields a block at a time after the step's name shows,
        so it is done once their number holds for a second (Review has none: its footer says Submit)."""
        settle(page)
        fields, footer = page.locator(FORM).filter(visible=True), page.locator(FOOTER_NEXT)
        last, steady = -1, 0
        for _ in range(FLOW_WAIT_MS // 250):
            if footer.count() and SUBMIT.match(footer.first.inner_text()) and footer.first.is_enabled():
                return  # Review: its Submit is greyed out until the summary is drawn
            count = fields.count()
            steady = steady + 1 if count == last and count else 0
            if steady >= 4:
                return
            last = count
            page.wait_for_timeout(250)

    def questions(self, frame: Frame, url: str) -> list[dict]:
        """The step's fields (none on Review), each located by its block. Just after you signed in, the page is still
        the job's own, or blank while Workday loads the application: it is gone to, and waited for."""
        if not APPLY_PATH.search(urlsplit(frame.page.url).path) and not frame.locator(FLOW).count():
            self._apply(frame.page, url)
        shown = frame.locator(f"{FORM}, {FOOTER_NEXT}")
        if not shown.count():
            try:
                shown.first.wait_for(state="attached", timeout=FLOW_WAIT_MS)
            except PlaywrightError:
                return []
            self._loaded(frame.page)
        if not frame.locator(FLOW).count():
            return []
        found = frame.evaluate(READ_JS, {"field": FORM, "pill": PILL})
        out = []
        for q in found:
            block = f'[data-fkit-id="{q["id"]}"]' if not q["id"].startswith("formField-") else \
                f'[data-automation-id="{q["id"]}"]'
            if q["widget"] == "list":
                q["options"] = self._list_options(frame, frame.locator(block).locator("button").first)
            out.append({**q, "accept": "", "locator": block})
        return out

    def _list_options(self, frame: Frame, button: Locator) -> list[str]:
        human.click(button)
        options = [o for o in _texts(_wait_options(frame, LIST_OPTIONS)) if not re.fullmatch(r"select one", o, re.I)]
        button.press("Escape")
        return options

    def fill(self, frame: Frame, questions: list[dict], answers: list[dict], files: dict[str, Path]) -> None:
        by_id = {q["id"]: q for q in questions}
        for answer in answers:
            q = by_id.get(answer["qid"])
            value = answer.get("value")
            if q is None or value in ("", None, []):
                continue
            block = frame.locator(q["locator"]).first
            values = value if isinstance(value, list) else [str(value)]
            widget = q.get("widget", "text")
            if widget == "list":
                self._pick_list(frame, block, values[0], q["label"])
            elif widget == "prompt":
                picked = [self._pick_prompt(frame, block, v, q["label"]) for v in values]
                if not all(_loose(v, [p]) for v, p in zip(values, picked)):  # a near match: you see it before it is sent
                    answer.update(value=picked if isinstance(value, list) else picked[0], source="guessed", known=False)
            elif widget == "date":
                self._type_date(block, values[0])
            elif widget == "text":
                box = block.locator("textarea, input").first
                if q["name"] == "phoneNumber":
                    code = frame.locator("[data-automation-id=formField-countryPhoneCode]").locator(PILL)
                    values = [national_number(values[0], " ".join(_texts(code)))]
                browser.type_text(box, values[0])
                box.blur()
            else:  # radio buttons, check boxes and the CV: the generic fillers, on the block's own controls
                inner = {"radio": "input[type=radio]", "check": "input[type=checkbox]", "file": "input[type=file]"}
                where = f'{q["locator"]} {inner[widget]}' if widget in inner else q["locator"]
                if widget == "file":
                    self._clear_uploads(block)
                browser.fill_answer(frame, {**q, "locator": where}, answer, files)
                if widget == "file":
                    self._wait_upload(block)
            frame.page.wait_for_timeout(random.uniform(150, 400))

    def _pick_list(self, frame: Frame, block: Locator, value: str, label: str) -> None:
        button = block.locator("button[aria-haspopup=listbox]").first
        if normalize(button.inner_text()) == normalize(value):
            return
        human.click(button)
        options = _wait_options(frame, LIST_OPTIONS)
        texts = _texts(options)
        choice = _loose(value, texts)
        if choice is None:
            button.press("Escape")
            raise FillError(f"No option “{value}” for “{label}”")
        human.click(options.nth(texts.index(choice)))

    def _pick_prompt(self, frame: Frame, block: Locator, value: str, label: str) -> str:
        """Search for the value (Enter) and take what it found: Workday picks a single match by itself. When it finds
        nothing, search for its last word (Company website → Motorola Careers Website). Another pick already there (an
        earlier draft's) is cleared first. Returns what was picked."""
        pills = block.locator(PILL)
        if held := _loose(value, _texts(pills)):
            return held
        while pills.count():
            human.click(pills.first.locator("[data-automation-id=DELETE_charm]"))
            frame.page.wait_for_timeout(300)
        keyboard = frame.page.keyboard
        for search in dict.fromkeys([value, *value.split()[-1:]]):
            human.click(block.locator("[data-automation-id=multiselectInputContainer]").first)
            keyboard.press("ControlOrMeta+a")  # over the search before it
            keyboard.type(search, delay=random.uniform(60, 140))
            keyboard.press("Enter")
            frame.page.wait_for_timeout(SEARCH_WAIT_MS)
            if not _loose(search, _texts(pills)):
                options = _wait_options(frame, PROMPT_OPTIONS)
                texts = _texts(options)
                choice = _loose(search, texts)
                if choice is not None:
                    human.click(options.nth(texts.index(choice)))
                    frame.page.wait_for_timeout(500)
            keyboard.press("Escape")  # its list may stay open over the next field
            if picked := _loose(search, _texts(pills)):
                return picked
        raise FillError(f"No option “{value}” for “{label}”")

    @staticmethod
    def _type_date(block: Locator, value: str) -> None:
        """Type each part the date asks for (month, day, year: in the order shown) from its first one; Workday moves
        on to the next part by itself. The parts' boxes sit under their display (MM, YYYY), so the date is clicked."""
        parts = _date_parts(value.strip())
        shown = [re.sub(r"^dateSection|-input$", "", a or "") for a in
                 block.locator("input[data-automation-id^=dateSection]").evaluate_all(
                     "(els) => els.map((e) => e.dataset.automationId)")]
        missing = [p for p in shown if p not in parts]
        if missing:
            raise FillError(f"“{value}” has no {missing[0].lower()}")
        human.click(block.locator("[data-automation-id=dateInputWrapper]").first)
        block.page.keyboard.type("".join(parts[p] for p in shown), delay=random.uniform(60, 140))
        block.locator("input").last.blur()

    @staticmethod
    def _clear_uploads(block: Locator) -> None:
        """Delete the files an earlier run (or you) uploaded here, so this run's CV replaces them, not joins them."""
        delete = block.locator("[data-automation-id=delete-file]")
        for _ in range(delete.count()):
            human.click(delete.first)
            block.page.wait_for_timeout(500)

    @staticmethod
    def _wait_upload(block: Locator) -> None:
        try:
            block.get_by_text(re.compile("successfully uploaded", re.I)).first.wait_for(timeout=UPLOAD_WAIT_MS)
        except PlaywrightError:
            raise FillError("Workday did not take the CV.") from None

    def next_page(self, frame: Frame) -> bool:
        """Save and Continue, until the step whose footer button is Submit (Review)."""
        button = frame.locator(FOOTER_NEXT).filter(visible=True)
        if not button.count() or SUBMIT.match(button.first.inner_text()):
            return False
        step = frame.locator(STEP).inner_text() if frame.locator(STEP).count() else ""
        human.click(button.first)
        for _ in range(STEP_WAIT_MS // 500):
            frame.page.wait_for_timeout(500)
            if frame.locator(STEP).count() and frame.locator(STEP).inner_text() != step:
                self._loaded(frame.page)
                return True
        said = self.errors(frame)
        raise FillError("Workday did not go on to its next step" + (f": {'; '.join(said)}" if said else "."))

    @staticmethod
    def errors(frame: Frame) -> list[str]:
        return [t for t in _texts(frame.locator(ERRORS).filter(visible=True)) if t]

    def submit_button(self, frame: Frame) -> Locator:
        return frame.locator(FOOTER_NEXT).filter(visible=True).filter(has_text=SUBMIT)

    def outcome(self, page: Page, before: str = "") -> str:
        """Workday's own errors, not its alerts (it announces a finished upload as one)."""
        if confirmed(browser.page_text(page), before):
            return "confirmed"
        return "error" if self.errors(page.main_frame) else ""
