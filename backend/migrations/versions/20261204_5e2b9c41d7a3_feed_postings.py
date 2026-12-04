"""feed_postings: the job feed's pool

Revision ID: 5e2b9c41d7a3
Revises: c3fe0a8ab2c7
Create Date: 2026-12-04 10:00:00.000000
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = '5e2b9c41d7a3'
down_revision = 'c3fe0a8ab2c7'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table('feed_postings',
    sa.Column('id', sa.Text(), nullable=False),
    sa.Column('data', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
    sa.Column('tags', postgresql.ARRAY(sa.Text()), server_default='{}', nullable=False),
    sa.Column('tag_key', sa.Text(), server_default='', nullable=False),
    sa.Column('status', sa.Text(), server_default='', nullable=False),
    sa.Column('status_at', sa.DateTime(timezone=True), nullable=True),
    sa.PrimaryKeyConstraint('id')
    )


def downgrade() -> None:
    op.drop_table('feed_postings')
