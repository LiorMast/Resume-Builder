"""Data migrations, run on the test database."""
import importlib

from alembic.migration import MigrationContext
from alembic.operations import Operations

from backend import store

CLAUDE_PROVIDER = "backend.migrations.versions.20261217_bfc8fec124b1_claude_provider"


def test_the_claude_migration_renames_a_saved_bedrock_choice(db):
    module = importlib.import_module(CLAUDE_PROVIDER)
    for saved, after in (("bedrock", "claude"), ("gemini", "gemini")):
        store.put_doc("llm_provider", saved)
        with db.begin() as c, Operations.context(MigrationContext.configure(c)):
            module.upgrade()
        assert store.get_doc("llm_provider") == after
