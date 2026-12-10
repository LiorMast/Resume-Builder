"""applications: auto-apply runs, their events, and the job's application form link

Revision ID: a7c3e1f04b25
Revises: 8d1f4a6b2e90
Create Date: 2026-12-10 11:00:00.000000
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = 'a7c3e1f04b25'
down_revision = '8d1f4a6b2e90'
branch_labels = None
depends_on = None

ACTIVE = ('queued', 'preparing', 'review', 'approved', 'submitting', 'needs_you')


def upgrade() -> None:
    op.add_column('jobs', sa.Column('apply_url', sa.Text(), server_default='', nullable=False))
    op.create_table(
        'applications',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('job_id', sa.Integer(), sa.ForeignKey('jobs.id', ondelete='CASCADE'), nullable=False),
        sa.Column('version_id', sa.Integer(), sa.ForeignKey('resume_versions.id', ondelete='SET NULL')),
        sa.Column('status', sa.Text(), server_default='queued', nullable=False),
        sa.Column('mode', sa.Text(), server_default='auto', nullable=False),
        *(sa.Column(c, sa.Text(), server_default='', nullable=False)
          for c in ('recipe', 'apply_url', 'needs', 'waiting_for', 'error')),
        *(sa.Column(c, sa.Boolean(), server_default=sa.text('false'), nullable=False) for c in ('dry_run', 'attended')),
        *(sa.Column(c, postgresql.JSONB(astext_type=sa.Text()), server_default=sa.text("'[]'::jsonb"), nullable=False)
          for c in ('questions', 'answers')),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column('submitted_at', sa.DateTime(timezone=True)),
        sa.Column('heartbeat_at', sa.DateTime(timezone=True)))
    op.create_index('ix_applications_job_id', 'applications', ['job_id'])
    op.create_index('ix_applications_one_active', 'applications', ['job_id'], unique=True,
                    postgresql_where=sa.text("status IN ('" + "', '".join(ACTIVE) + "')"))
    op.create_table(
        'application_events',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('application_id', sa.Integer(), sa.ForeignKey('applications.id', ondelete='CASCADE'),
                  nullable=False),
        sa.Column('at', sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column('kind', sa.Text(), server_default='', nullable=False),
        sa.Column('message', sa.Text(), server_default='', nullable=False),
        sa.Column('shot', sa.LargeBinary()))
    op.create_index('ix_application_events_application_id', 'application_events', ['application_id'])


def downgrade() -> None:
    op.drop_table('application_events')
    op.drop_table('applications')
    op.drop_column('jobs', 'apply_url')
