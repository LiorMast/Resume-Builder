"""Data migrations, run on the test database."""
import importlib

from alembic.migration import MigrationContext
from alembic.operations import Operations
from sqlalchemy import inspect

from backend import store

CLAUDE_PROVIDER = "backend.migrations.versions.20261217_bfc8fec124b1_claude_provider"
DIAGNOSIS = "backend.migrations.versions.20261223_4c7d9e2a6f13_application_diagnosis"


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
