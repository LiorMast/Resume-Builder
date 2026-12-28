"""application batches: which were sent together, and when the queue takes each

Revision ID: 9b3d5f7a1c24
Revises: e61b0d58c9a4
Create Date: 2026-12-28 12:00:00.000000
"""
from alembic import op
import sqlalchemy as sa

revision = '9b3d5f7a1c24'
down_revision = 'e61b0d58c9a4'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column('applications', sa.Column('batch', sa.Integer(), nullable=True))
    op.add_column('applications', sa.Column('turn', sa.SmallInteger(), server_default=sa.text('0'), nullable=False))


def downgrade() -> None:
    op.drop_column('applications', 'turn')
    op.drop_column('applications', 'batch')
