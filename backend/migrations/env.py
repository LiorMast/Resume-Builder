"""Alembic environment: the schema is backend.db.metadata, the database is DATABASE_URL (or .env)."""
import sys
from pathlib import Path

from alembic import context

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from backend.db import engine, metadata  # noqa: E402
from tools.llm import load_env_file  # noqa: E402

load_env_file(ROOT / ".env")

with engine().connect() as connection:
    context.configure(connection=connection, target_metadata=metadata, compare_type=True)
    with context.begin_transaction():
        context.run_migrations()
