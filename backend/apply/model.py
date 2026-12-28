"""Names shared by the auto-apply modules: application statuses, question kinds, where an answer came from.

A question (as read from a form): {id, label, kind, required, options, name, accept, locator}.
An answer: {qid, value, field, source, known, save}. A field-bank field: {key, label, aliases, kind, value, source,
sensitive, confirmed, questions}. See docs/superpowers/specs/2026-12-10-auto-apply-design.md.
"""
from __future__ import annotations

import re
import unicodedata

STATUSES = ("queued", "preparing", "review", "approved", "submitting", "submitted", "unsure", "needs_you",
            "filled", "failed", "cancelled")
ACTIVE = ("queued", "preparing", "review", "approved", "submitting", "needs_you")  # at most one per job
SENT = ("submitted", "unsure")                                                       # blocks a real (not dry) send
KINDS = ("text", "long_text", "number", "date", "choice", "multi_choice", "yes_no", "checkbox", "file")
PROVENANCE = ("bank", "profile", "file", "guessed", "ai_mapped", "ai_option", "ai_drafted", "missing", "blank")
WAITING = ("", "code", "captcha", "login")
MODES = ("auto", "review")
# an application's turn in the queue, the lowest first: asked for by hand, one of a batch, a batch's LinkedIn
# postings, a second try
BY_HAND, IN_BATCH, LAST, AGAIN = 0, 1, 2, 3

# fix_tries: how often a failed application is tried again with a fix (0: it is only diagnosed); code_tries: how many of
# those, the last ones, run the recipe rewritten rather than with steps added
DEFAULT_SETTINGS = {"mode": "auto", "show_browser": True, "fix_tries": 3, "code_tries": 1}
MAX_FIX_TRIES = 10


def settings() -> dict:
    """The apply settings: the saved document over the defaults."""
    from backend import store
    saved = store.get_doc("apply_settings") or {}
    return {**DEFAULT_SETTINGS, **{k: v for k, v in saved.items() if k in DEFAULT_SETTINGS}}


def slug(text: str) -> str:
    """Lowercase letters (any script) and digits joined by '_': a field key from a label."""
    return "_".join(re.findall(r"[^\W_]+", (text or "").casefold()))


_HINTS = re.compile(r"\((?:required|optional|אופציונלי|חובה)\)")


def normalize(text: str) -> str:
    """A form label or option made comparable: lowercase, no "(required)"/"(optional)" hints or marks (Hebrew points),
    every run of punctuation or spaces as one space. "* דוא״ל" and 'דוא"ל' both become "דוא ל"."""
    t = _HINTS.sub(" ", (text or "").casefold())
    t = "".join(ch for ch in t if unicodedata.category(ch) != "Mn")
    return " ".join(re.findall(r"[^\W_]+", t))
