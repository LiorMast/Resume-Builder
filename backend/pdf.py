"""The resume as a PDF: the app's own resume sheet, in the resume's theme, printed by headless Chrome.

Chrome opens the built frontend's print page (frontend/src/print.tsx), so the PDF is the sheet you see in the app. It is
a separate Chrome from the one that sends applications, with no profile, and it is never let onto the network.
"""
from __future__ import annotations

import json
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.parse import urlsplit

from playwright.sync_api import Error as PlaywrightError
from playwright.sync_api import Route, sync_playwright

from backend.themes import get_theme
from humanbrowser import chrome
from humanbrowser.errors import StartFailed

DIST = Path(__file__).resolve().parent.parent / "frontend" / "dist"
ORIGIN = "http://print.invalid"  # made up: every request is answered from DIST
TIMEOUT_MS = 30_000


class PdfUnavailable(RuntimeError):
    """The PDF can't be made: the frontend is not built, or Chrome is missing or failed."""


def _serve(route: Route) -> None:
    """Answer the page's requests with the built frontend's files, and nothing else."""
    url = urlsplit(route.request.url)
    file = (DIST / url.path.lstrip("/")).resolve()
    if f"{url.scheme}://{url.netloc}" == ORIGIN and file.is_relative_to(DIST.resolve()) and file.is_file():
        route.fulfill(path=file)
    else:
        route.abort()


def _print(resume: dict, executable: str) -> bytes:
    theme = get_theme(resume.get("theme"))
    with sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=executable, headless=True, timeout=TIMEOUT_MS)
        try:
            page = browser.new_page()
            page.set_default_timeout(TIMEOUT_MS)
            page.route("**/*", _serve)
            page.add_init_script(f"window.__PRINT__ = {json.dumps({'resume': resume, 'theme': theme})}")
            page.goto(f"{ORIGIN}/print.html")
            page.wait_for_selector(".paper")
            page.evaluate("() => document.fonts.ready.then(() => null)")
            return page.pdf(format="Letter", print_background=True)  # no margins: the sheet has its theme's
        finally:
            browser.close()


def to_pdf(resume: dict) -> bytes:
    """US Letter pages with the theme's margins (the page meter in the app measures the same)."""
    if not (DIST / "print.html").is_file():
        raise PdfUnavailable("the frontend is not built (run `npm run build` in frontend/)")
    try:
        executable = chrome.find().path  # Google Chrome, else Playwright's Chromium, as for sending applications
    except StartFailed as e:
        raise PdfUnavailable(str(e)) from None
    # A thread of its own: the apply worker's already runs Playwright, which can't be started twice in one thread.
    with ThreadPoolExecutor(max_workers=1) as thread:
        try:
            return thread.submit(_print, resume, executable).result()
        except PlaywrightError as e:
            raise PdfUnavailable(f"Chrome could not print the resume: {e.message.splitlines()[0]}") from None
