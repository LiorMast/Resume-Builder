"""Test utility: a scripted browser for the runner (no Playwright)."""
from __future__ import annotations

import copy


class FakeSession:
    def __init__(self, questions, submit_result="confirmed", challenges=(), outcome="confirmed", fail_on="",
                 errors=(), on_questions=None, solves=""):
        """challenges: what each challenge() call returns, in order ("" once the list runs out); on_questions runs
        when the form is read (to change the world mid-run, as a click in the app would); solves: what clears a
        captcha ("" when nothing does)."""
        self.on_questions = on_questions
        self._questions = questions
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
        return copy.deepcopy(self._questions)

    def fill(self, questions, answers, files):
        self._maybe_fail("fill")
        self.filled_with, self.files = copy.deepcopy(answers), dict(files)

    def screenshot(self):
        return b"\x89PNG fake"

    def submit(self):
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

    def enter_code(self, code):
        self.codes.append(code)

    def close(self):
        self.closed = True


class FakeDriver:
    def __init__(self, sessions):
        self.sessions = list(sessions)
        self.opened = []

    def open(self, recipe_key, url, *, headed):
        self.opened.append((recipe_key, url, headed))
        session = self.sessions.pop(0)
        session.recipe_key = recipe_key
        return session
