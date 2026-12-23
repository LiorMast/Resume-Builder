"""application diagnosis: what went wrong with an application, and the fix it runs with

Revision ID: 4c7d9e2a6f13
Revises: bfc8fec124b1
Create Date: 2026-12-23 12:00:00.000000
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = '4c7d9e2a6f13'
down_revision = 'bfc8fec124b1'
branch_labels = None
depends_on = None


def upgrade() -> None:
    for name in ('diagnosis', 'fix'):
        op.add_column('applications', sa.Column(name, postgresql.JSONB(none_as_null=True, astext_type=sa.Text())))


def downgrade() -> None:
    for name in ('fix', 'diagnosis'):
        op.drop_column('applications', name)
