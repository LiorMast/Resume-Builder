"""job headline: the title picked for a job's resume

Revision ID: e61b0d58c9a4
Revises: 4c7d9e2a6f13
Create Date: 2026-12-27 22:30:00.000000
"""
from alembic import op
import sqlalchemy as sa

revision = 'e61b0d58c9a4'
down_revision = '4c7d9e2a6f13'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column('jobs', sa.Column('headline', sa.Text(), server_default='', nullable=False))


def downgrade() -> None:
    op.drop_column('jobs', 'headline')
