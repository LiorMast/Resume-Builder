"""Data migrations, run on the test database."""
import importlib

from alembic.migration import MigrationContext
from alembic.operations import Operations
from sqlalchemy import inspect, text

from backend import store

CLAUDE_PROVIDER = "backend.migrations.versions.20261217_bfc8fec124b1_claude_provider"
DIAGNOSIS = "backend.migrations.versions.20261223_4c7d9e2a6f13_application_diagnosis"
HEADLINE = "backend.migrations.versions.20261227_e61b0d58c9a4_job_headline"
BATCHES = "backend.migrations.versions.20261228_9b3d5f7a1c24_application_batches"


def test_the_claude_migration_renames_a_saved_bedrock_choice(db):
    module = importlib.import_module(CLAUDE_PROVIDER)
    for saved, after in (("bedrock", "claude"), ("gemini", "gemini")):
        store.put_doc("llm_provider", saved)
        with db.begin() as c, Operations.context(MigrationContext.configure(c)):
            module.upgrade()
        assert store.get_doc("llm_provider") == after


def test_the_diagnosis_migration_adds_its_columns_and_takes_them_away(db):
    module = importlib.import_module(DIAGNOSIS)
    with db.begin() as c, Operations.context(MigrationContext.configure(c)):
        def added():
            return {"diagnosis", "fix"} & {col["name"] for col in inspect(c).get_columns("applications")}
        module.downgrade()
        assert not added()
        module.upgrade()
        assert added() == {"diagnosis", "fix"}


def test_the_headline_migration_adds_an_empty_title_to_the_jobs_there_are(db):
    module = importlib.import_module(HEADLINE)
    with db.begin() as c, Operations.context(MigrationContext.configure(c)):
        module.downgrade()
        assert "headline" not in {col["name"] for col in inspect(c).get_columns("jobs")}
        c.execute(text("INSERT INTO jobs (title) VALUES ('Backend Engineer')"))
        module.upgrade()
    [job] = store.list_jobs()
    assert store.get_job(job["id"])["headline"] == ""


def test_the_batch_migration_adds_its_columns_and_takes_them_away(db):
    module = importlib.import_module(BATCHES)
    with db.begin() as c, Operations.context(MigrationContext.configure(c)):
        def added():
            return {"batch", "turn"} & {col["name"] for col in inspect(c).get_columns("applications")}
        module.downgrade()
        assert not added()
        c.execute(text("INSERT INTO jobs (title) VALUES ('Backend Engineer')"))
        c.execute(text("INSERT INTO applications (job_id) SELECT id FROM jobs"))
        module.upgrade()
        assert added() == {"batch", "turn"}
    [app] = store.list_applications()
    assert (app["turn"], app["batch"]) == (0, None)
