"""Test utility: a scripted browser for the runner (no Playwright)."""
from __future__ import annotations

import copy

from backend.apply.browser import NotSent
from backend.apply.evidence import Evidence


class FakeSession:
    def __init__(self, questions, submit_result="confirmed", challenges=(), outcome="confirmed", fail_on="",
                 errors=(), on_questions=None, solves="", pages=(), not_sent="", values=(), sent_early=False, signs_in=""):
        """challenges: what each challenge() call returns, in order ("" once the list runs out); on_questions runs
        when the form is read (to change the world mid-run, as a click in the app would); solves: what clears a
        captcha ("" when nothing does); pages: the questions of the form's later pages, which Next goes to;
        not_sent: why Submit couldn't be clicked (raised as NotSent); values: what each values() call says the form
        holds, in order (nothing once the list runs out); sent_early: the page already thanks you before Submit;
        signs_in: what signing in with the saved password comes to (signin.sign_in)."""
        self.signs_in = signs_in
        self.sign_ins = 0
        self.held = list(values)
        self.sent_early = sent_early
        self.not_sent = not_sent
        self.on_questions = on_questions
        self._pages = [questions, *pages]
        self.page = 0           # the page showing, counted from 0
        self.fills = []         # the answers filled in, page by page
        self.submit_result = submit_result
        self.challenges = list(challenges)
        self.outcome_result = outcome
        self.fail_on = fail_on
        self.recipe_key = ""
        self.filled_with = None
        self.files = None
        self.submitted = False
        self.closed = False
        self.codes = []
        self.errors = list(errors)
        self.solves = solves
        self.captcha_tries = 0

    def _maybe_fail(self, step):
        if self.fail_on == step:
            raise RuntimeError(f"the page broke during {step}")

    def questions(self):
        self._maybe_fail("questions")
        if self.on_questions:
            self.on_questions()
        return copy.deepcopy(self._pages[self.page])

    def fill(self, questions, answers, files):
        self._maybe_fail("fill")
        self.filled_with, self.files = copy.deepcopy(answers), dict(files)
        self.fills.append(self.filled_with)

    def next_page(self):
        if self.page + 1 == len(self._pages):
            return False
        self.page += 1
        return True

    def screenshot(self):
        return b"\x89PNG fake"

    def submit(self):
        if self.not_sent:
            raise NotSent(self.not_sent)
        self.submitted = True
        self._maybe_fail("submit")  # a crash after the click
        return self.submit_result

    def outcome(self):
        return self.outcome_result

    def challenge(self):
        return self.challenges.pop(0) if self.challenges else ""

    def solve_captcha(self):
        self.captcha_tries += 1
        return self.solves

    def sign_in(self):
        self.sign_ins += 1
        return self.signs_in

    def enter_code(self, code):
        self.codes.append(code)

    def evidence(self):
        return Evidence(url="https://example.com/apply", title="Apply", form_shot=self.screenshot(),
                        html={"form": "<form></form>"}, errors=list(self.errors))

    def values(self):
        return self.held.pop(0) if self.held else []

    def already_sent(self):
        return self.sent_early

    def close(self):
        self.closed = True


class FakeDriver:
    def __init__(self, sessions):
        self.sessions = list(sessions)
        self.opened = []
        self.fixes = []         # the fix each run was opened with
        self.no_window = False  # the desktop is known to show no window

    def open(self, recipe_key, url, *, headed, fix=None):
        self.opened.append((recipe_key, url, headed))
        self.fixes.append(copy.deepcopy(fix))
        session = self.sessions.pop(0)
        if isinstance(session, Exception):  # the browser would not start
            raise session
        session.recipe_key = recipe_key
        return session
