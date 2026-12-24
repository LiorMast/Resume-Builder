import os
import tempfile

import pytest

# Tests list the themes while pytest is still collecting them, before any fixture runs: never yours, only the built-in.
os.environ["RESUME_THEMES_DIR"] = os.path.join(tempfile.gettempdir(), "no-own-resume-themes")


@pytest.fixture(autouse=True)
def no_real_credentials(monkeypatch):
    """Tests must never reach a real LLM: drop any credentials a .env load may have put in os.environ."""
    for name in ("GEMINI_API_KEY", "GEMINI_MODEL", "GEMINI_MODELS", "GROQ_API_KEY", "GROQ_MODELS",
                 "NVIDIA_API_KEY", "NVIDIA_MODELS", "NVIDIA_THINKING"):
        monkeypatch.delenv(name, raising=False)
    # Claude Code needs no key: it is never found on the PATH in tests (the app's provider, the puzzle models)
    monkeypatch.setattr("tools.llm.CLAUDE_COMMAND", "claude-is-not-called-in-tests")
    monkeypatch.setattr("humanbrowser.vision.CLAUDE_COMMAND", "claude-is-not-called-in-tests")


@pytest.fixture(autouse=True)
def no_apply_worker(monkeypatch):
    """Tests never start the auto-apply worker thread (it would open a real browser)."""
    monkeypatch.setenv("APPLY_WORKER", "0")


@pytest.fixture(autouse=True)
def no_real_diagnoses(monkeypatch, tmp_path_factory):
    """Reports of failed applications never land in your own folder."""
    monkeypatch.setenv("APPLY_DIAGNOSES_DIR", str(tmp_path_factory.getbasetemp() / "diagnoses"))


@pytest.fixture(autouse=True)
def no_real_apply_log(monkeypatch, tmp_path_factory):
    """The apply log of a test never lands in your own."""
    monkeypatch.setenv("APPLY_LOG_DIR", str(tmp_path_factory.getbasetemp() / "logs"))


@pytest.fixture(autouse=True)
def no_real_themes(monkeypatch, tmp_path_factory):
    """Themes a test saves never land among your own, nor in another test."""
    monkeypatch.setenv("RESUME_THEMES_DIR", str(tmp_path_factory.mktemp("themes")))


TEST_DATABASE_URL = "postgresql+psycopg://resume:resume@127.0.0.1:5433/resume_builder_test"


@pytest.fixture(scope="session")
def _test_engine():
    from sqlalchemy.exc import OperationalError

    from backend import db
    engine = db.use_database(os.environ.get("TEST_DATABASE_URL", TEST_DATABASE_URL))
    try:
        with engine.connect():
            pass
    except OperationalError:
        pytest.skip("Postgres is not running (start it with: docker compose up -d db)")
    db.metadata.create_all(engine)
    return engine


@pytest.fixture
def db(_test_engine):
    """An empty test database, emptied again afterwards."""
    from backend import store
    store.clear_all()
    yield _test_engine
    store.clear_all()
