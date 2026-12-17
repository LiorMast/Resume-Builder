"""claude provider: a saved choice of Claude on Bedrock becomes Claude through Claude Code

Revision ID: bfc8fec124b1
Revises: a7c3e1f04b25
Create Date: 2026-12-17 12:00:00.000000
"""
from alembic import op

revision = 'bfc8fec124b1'
down_revision = 'a7c3e1f04b25'
branch_labels = None
depends_on = None


def _rename(old: str, new: str) -> None:
    # the value column is JSON, which has no "=": it is compared as text
    op.execute(f"""UPDATE documents SET value = '"{new}"'::json """
               f"""WHERE key = 'llm_provider' AND value::text = '"{old}"'""")


def upgrade() -> None:
    _rename('bedrock', 'claude')


def downgrade() -> None:
    _rename('claude', 'bedrock')
