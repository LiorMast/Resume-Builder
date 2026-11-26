"""Smoke test: the GUI's default page renders without an exception, before and after a posting is pasted.

AppTest can only switch to file-based pages, so the other pages (functions registered with st.navigation) are
checked in a browser instead. Skipped when the personal data the GUI reads is absent (it is not in the repo).
"""
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
if not (ROOT / "profile" / "lior_masturov_profile.json").exists() or \
        not (ROOT / "components" / "resume_parts.csv").exists():
    pytest.skip("needs the profile and the parts table", allow_module_level=True)

from streamlit.testing.v1 import AppTest  # noqa: E402

from tools.generate import H_SUMMARY  # noqa: E402

POSTING = "Backend engineer with Python, SQL, Docker and AWS experience. CI/CD and automated tests a plus."


def test_generate_page_renders():
    at = AppTest.from_file(str(ROOT / "tools" / "gui.py"), default_timeout=60).run()
    assert not at.exception
    at.text_area(key="posting").input(POSTING).run()
    assert not at.exception
    assert any(H_SUMMARY in m.value for m in at.markdown)  # the resume preview rendered


def test_edit_parts_preview_and_dialog_render():
    at = AppTest.from_file(str(ROOT / "tools" / "gui.py"), default_timeout=60).run()
    at.text_area(key="posting").input(POSTING).run()
    edit_buttons = [b for b in at.button if str(b.key).endswith("_open")]
    assert len(edit_buttons) > 1  # the summary and the bullets
    edit_buttons[1].click().run()  # the first bullet
    assert not at.exception
    assert any(t.label == "Text" for t in at.text_area)  # the edit dialog opened


def test_save_then_suggest_and_load(tmp_path, monkeypatch):
    monkeypatch.setenv("RESUME_REPO_DIR", str(tmp_path))
    at = AppTest.from_file(str(ROOT / "tools" / "gui.py"), default_timeout=60).run()
    at.text_area(key="posting").input(POSTING).run()
    at.button(key="repo_save").click().run()
    assert not at.exception
    assert len(list(tmp_path.glob("*.json"))) == 1
    assert at.button(key="repo_save").disabled  # this resume is already saved

    at.text_area(key="posting").input("Python developer: SQL, Docker and Linux.").run()
    assert not at.exception
    assert any("Saved resumes for similar postings (1)" in m.value for m in at.markdown)
    [load] = [b for b in at.button if str(b.key).startswith("sug_load_")]
    load.click().run()
    assert not at.exception
    assert any(b.key == "gen_unload" for b in at.button)  # the saved resume is in the editor
    at.button(key="gen_unload").click().run()
    assert not at.exception and not any(b.key == "gen_unload" for b in at.button)
