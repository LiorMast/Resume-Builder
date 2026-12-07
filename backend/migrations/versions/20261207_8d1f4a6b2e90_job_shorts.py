"""job_shorts: short versions linked to a job's sentences

Revision ID: 8d1f4a6b2e90
Revises: 5e2b9c41d7a3
Create Date: 2026-12-07 10:00:00.000000
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = '8d1f4a6b2e90'
down_revision = '5e2b9c41d7a3'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column('jobs', sa.Column('shorts', postgresql.JSONB(astext_type=sa.Text()),
                                    server_default=sa.text("'{}'::jsonb"), nullable=False))


def downgrade() -> None:
    op.drop_column('jobs', 'shorts')
