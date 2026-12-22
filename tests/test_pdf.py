"""The PDF that Chrome prints, in every theme (skipped without a built frontend or Google Chrome)."""
import io
import re
import shutil
import subprocess

import pytest
from pypdf import PdfReader

from backend import pdf, themes
from tools.generate import H_EDUCATION, H_EXPERIENCE, H_MILITARY, H_PROJECTS, H_SKILLS, H_SUMMARY

pytestmark = pytest.mark.browser


def _bullet(slot, text):
    return {"slot": slot, "source": "x", "label": "", "text": text, "status": "unreviewed", "matched": []}


def _entry(title, dates="", lines=(), bullets=()):
    return {"title": title, "dates": dates, "lines": list(lines), "bullets": list(bullets)}


RESUME = {
    "name": "Dana Example", "contact": ["dana@example.com", "Haifa"], "title": "Backend Engineer",
    "summary": {**_bullet("summary", "Automates support work."), "entity": ""},
    "sections": [
        {"heading": H_EXPERIENCE, "entries": [_entry("Developer at Acme", "2020–2022", bullets=[
            _bullet(f"a|{i}", f"Kept service number {i} running through its busiest season, with no outage.")
            for i in range(12)])]},
        {"heading": H_PROJECTS, "entries": [_entry("Orchid", "2023", ["Course project"])]},
        {"heading": H_EDUCATION, "entries": [_entry("B.Sc. in Computing", "2019–2023", ["Example College"])]},
        {"heading": H_MILITARY, "entries": [_entry("Technician", "2015–2018")]},
        {"heading": H_SKILLS, "entries": [_entry("", lines=["Cloud: AWS, Docker", "Languages: Hebrew (Native)"])]}],
    "wanted": [], "matched": [], "gaps": []}


CONTENT = {  # what each section must read as, in order
    H_SUMMARY: ["Automates support work."],
    H_EXPERIENCE: ["Developer at Acme", "Kept service number 0 running through its", "Kept service number 11 running through its"],
    H_PROJECTS: ["Orchid", "Course project"], H_EDUCATION: ["B.Sc. in Computing", "Example College"],
    H_MILITARY: ["Technician"], H_SKILLS: ["Cloud: AWS, Docker", "Languages: Hebrew (Native)"],
    themes.CONTACT: ["dana@example.com", "Haifa"]}


@pytest.fixture(scope="module", autouse=True)
def can_print():
    try:
        pdf.to_pdf(RESUME)
    except pdf.PdfUnavailable as e:
        if "could not print" in str(e):
            raise
        pytest.skip(str(e))


def _texts(data: bytes) -> list[str]:
    """The PDF's text in the order it is stored, as programs that read resumes get it: from pypdf, which trusts the
    space characters, and from pdftotext (when installed), which goes by the gaps between words."""
    texts = [" ".join(p.extract_text() for p in PdfReader(io.BytesIO(data)).pages)]
    if shutil.which("pdftotext"):
        texts.append(subprocess.run(["pdftotext", "-raw", "-", "-"], input=data, capture_output=True, check=True)
                     .stdout.decode())
    return [_plain(t) for t in texts]


def _plain(text: str) -> str:
    """One space between words, and no commas: a theme may show skills as separate tags instead."""
    return re.sub(r"[\s,]+", " ", text)


def _pages(theme: str, resume: dict) -> list:
    """The PDF's pages as small pictures."""
    Image = pytest.importorskip("PIL.Image")
    if not shutil.which("pdftoppm"):
        pytest.skip("pdftoppm is not installed")
    out = subprocess.run(["pdftoppm", "-r", "40"], input=pdf.to_pdf({**resume, "theme": theme}), capture_output=True,
                         check=True).stdout
    pages = []
    while out:
        w, h = map(int, out.split(b"\n", 2)[1].split())
        start = len(f"P6\n{w} {h}\n255\n")
        pages.append(Image.frombytes("RGB", (w, h), out[start:start + 3 * w * h]))
        out = out[start + 3 * w * h:]
    return pages


@pytest.mark.parametrize("theme", themes.all_themes(), ids=lambda t: t["id"])
def test_every_theme_prints_the_whole_resume_in_its_order(theme):
    data = pdf.to_pdf({**RESUME, "theme": theme["id"]})
    moved = [*theme["first"], *theme["side"]]
    main = [H_SUMMARY, *theme["first"], *(h for h in themes.SECTIONS if h not in moved)]
    expected = ["Dana Example", *(piece for h in [*main, *theme["side"]] for piece in (h, *CONTENT[h]))]
    for text in _texts(data):
        at = [text.find(_plain(piece)) for piece in expected]
        assert -1 not in at, f"missing or run together: {expected[at.index(-1)]!r}"
        assert at == sorted(at)  # each title before its own text, and the two columns never interleaved
        assert "Backend Engineer" in text and "2020–2022" in text
        assert "unreviewed" not in text  # status tags are for the app only
    page = PdfReader(io.BytesIO(data)).pages[0].mediabox
    assert (page.width, page.height) == (612, 792)


WHITE = (255, 255, 255)
LONG = {**RESUME, "sections": [{"heading": H_EXPERIENCE, "entries": [_entry("Developer at Acme", "2020–2022", bullets=[
    _bullet(f"a|{i}", f"Kept service number {i} running.") for i in range(70)])]}, *RESUME["sections"][1:]]}


@pytest.mark.parametrize("theme", ["banner", "forest", "coral", "midnight"])
def test_a_banner_reaches_the_corners_of_the_first_page_only(theme):
    first, second = _pages(theme, LONG)[:2]
    right = first.width - 1
    assert first.getpixel((0, 0)) == first.getpixel((right, 0)) != WHITE
    assert second.getpixel((0, 0)) == WHITE


def test_a_coloured_side_column_runs_to_the_end_of_every_page():
    for page in _pages("midnight", LONG):
        right, bottom = page.width - 1, page.height - 1
        assert page.getpixel((right, 0)) == page.getpixel((right, bottom)) == (20, 33, 61)
        assert page.getpixel((0, bottom)) == WHITE


@pytest.mark.parametrize("theme", themes.all_themes(), ids=lambda t: t["id"])
def test_text_keeps_the_margins_on_every_page(theme):
    pages = _pages(theme["id"], LONG)
    assert len(pages) > 1
    y = int(theme["margins"]["y"] * 40) - 1
    for n, page in enumerate(pages):
        half = page.width // 2  # the main column: a coloured side column may fill the other half
        bands = [(0, page.height - y, half, page.height), *([(0, 0, half, y)] if n else [])]
        assert all(page.crop(b).getcolors() == [(half * y, WHITE)] for b in bands), f"page {n + 1}"


def test_prints_from_a_thread_that_already_runs_playwright():
    """As in the apply worker, which makes the PDF while its own browser is open."""
    from concurrent.futures import ThreadPoolExecutor

    from playwright.sync_api import sync_playwright

    def worker():
        with sync_playwright():
            return pdf.to_pdf(RESUME)
    with ThreadPoolExecutor(1) as thread:
        assert thread.submit(worker).result()[:5] == b"%PDF-"


def test_says_when_chrome_is_missing(monkeypatch):
    def find():
        raise pdf.StartFailed("No browser: install Google Chrome.")
    monkeypatch.setattr(pdf.chrome, "find", find)
    with pytest.raises(pdf.PdfUnavailable, match="install Google Chrome"):
        pdf.to_pdf(RESUME)
