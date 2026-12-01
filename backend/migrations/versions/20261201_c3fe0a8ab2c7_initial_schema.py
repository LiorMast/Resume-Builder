"""initial schema

Revision ID: c3fe0a8ab2c7
Revises: 
Create Date: 2026-12-01 19:35:54.800734
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = 'c3fe0a8ab2c7'
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table('documents',
    sa.Column('key', sa.Text(), nullable=False),
    sa.Column('value', postgresql.JSON(astext_type=sa.Text()), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.PrimaryKeyConstraint('key')
    )
    op.create_table('jobs',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('title', sa.Text(), server_default='', nullable=False),
    sa.Column('company', sa.Text(), server_default='', nullable=False),
    sa.Column('location', sa.Text(), server_default='', nullable=False),
    sa.Column('posting', sa.Text(), server_default='', nullable=False),
    sa.Column('notes', sa.Text(), server_default='', nullable=False),
    sa.Column('contacts', postgresql.JSONB(astext_type=sa.Text()), server_default=sa.text("'[]'::jsonb"), nullable=False),
    sa.Column('options', postgresql.JSONB(astext_type=sa.Text()), nullable=True),
    sa.Column('edits', postgresql.JSONB(astext_type=sa.Text()), server_default=sa.text("'{}'::jsonb"), nullable=False),
    sa.Column('added', postgresql.JSONB(astext_type=sa.Text()), server_default=sa.text("'[]'::jsonb"), nullable=False),
    sa.Column('removed', postgresql.JSONB(astext_type=sa.Text()), server_default=sa.text("'[]'::jsonb"), nullable=False),
    sa.Column('base_version_id', sa.Integer(), nullable=True),
    sa.Column('sent_version_id', sa.Integer(), nullable=True),
    sa.Column('sent_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('coverage', postgresql.JSONB(astext_type=sa.Text()), nullable=True),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_table('keyword_index',
    sa.Column('keyword', sa.Text(), nullable=False),
    sa.Column('position', sa.Integer(), nullable=False),
    sa.Column('category', sa.Text(), server_default='', nullable=False),
    sa.Column('aliases', sa.Text(), server_default='', nullable=False),
    sa.Column('profile_tier', sa.Text(), server_default='', nullable=False),
    sa.Column('sections', sa.Text(), server_default='', nullable=False),
    sa.Column('verified_part_ids', sa.Text(), server_default='', nullable=False),
    sa.Column('n_parts', sa.Integer(), server_default='0', nullable=False),
    sa.Column('n_verified', sa.Integer(), server_default='0', nullable=False),
    sa.Column('n_resumes', sa.Integer(), server_default='0', nullable=False),
    sa.PrimaryKeyConstraint('keyword')
    )
    op.create_table('llm_cache',
    sa.Column('key', sa.Text(), nullable=False),
    sa.Column('value', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
    sa.PrimaryKeyConstraint('key')
    )
    op.create_table('parts',
    sa.Column('part_id', sa.Text(), nullable=False),
    sa.Column('position', sa.Integer(), nullable=False),
    sa.Column('section', sa.Text(), server_default='', nullable=False),
    sa.Column('entity', sa.Text(), server_default='', nullable=False),
    sa.Column('group_heading', sa.Text(), server_default='', nullable=False),
    sa.Column('label', sa.Text(), server_default='', nullable=False),
    sa.Column('text', sa.Text(), server_default='', nullable=False),
    sa.Column('lang', sa.Text(), server_default='', nullable=False),
    sa.Column('status', sa.Text(), server_default='', nullable=False),
    sa.Column('status_note', sa.Text(), server_default='', nullable=False),
    sa.Column('claim_group', sa.Text(), server_default='', nullable=False),
    sa.Column('first_seen', sa.Text(), server_default='', nullable=False),
    sa.Column('last_seen', sa.Text(), server_default='', nullable=False),
    sa.Column('uses', sa.Integer(), server_default='0', nullable=False),
    sa.Column('keywords', postgresql.ARRAY(sa.Text()), server_default='{}', nullable=False),
    sa.Column('profile_facts', postgresql.ARRAY(sa.Text()), server_default='{}', nullable=False),
    sa.Column('tracks', postgresql.ARRAY(sa.Text()), server_default='{}', nullable=False),
    sa.Column('sources', postgresql.ARRAY(sa.Text()), server_default='{}', nullable=False),
    sa.PrimaryKeyConstraint('part_id')
    )
    op.create_table('profile_versions',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('data', postgresql.JSON(astext_type=sa.Text()), nullable=False),
    sa.Column('saved_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_table('job_links',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('job_id', sa.Integer(), nullable=False),
    sa.Column('url', sa.Text(), nullable=False),
    sa.Column('normalized_url', sa.Text(), nullable=False),
    sa.Column('host', sa.Text(), server_default='', nullable=False),
    sa.Column('added_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.ForeignKeyConstraint(['job_id'], ['jobs.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('normalized_url')
    )
    op.create_index(op.f('ix_job_links_job_id'), 'job_links', ['job_id'], unique=False)
    op.create_table('resume_versions',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('job_id', sa.Integer(), nullable=False),
    sa.Column('content_id', sa.Text(), nullable=False),
    sa.Column('title', sa.Text(), server_default='', nullable=False),
    sa.Column('posting', sa.Text(), server_default='', nullable=False),
    sa.Column('posting_keywords', postgresql.ARRAY(sa.Text()), server_default='{}', nullable=False),
    sa.Column('resume', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
    sa.Column('saved_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.ForeignKeyConstraint(['job_id'], ['jobs.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('job_id', 'content_id')
    )
    op.create_index(op.f('ix_resume_versions_job_id'), 'resume_versions', ['job_id'], unique=False)
    # jobs and resume_versions point at each other: these keys can only be added once both tables exist
    op.create_foreign_key('jobs_base_version_id_fkey', 'jobs', 'resume_versions', ['base_version_id'], ['id'],
                          ondelete='SET NULL')
    op.create_foreign_key('jobs_sent_version_id_fkey', 'jobs', 'resume_versions', ['sent_version_id'], ['id'],
                          ondelete='SET NULL')


def downgrade() -> None:
    op.drop_constraint('jobs_base_version_id_fkey', 'jobs', type_='foreignkey')
    op.drop_constraint('jobs_sent_version_id_fkey', 'jobs', type_='foreignkey')
    op.drop_index(op.f('ix_resume_versions_job_id'), table_name='resume_versions')
    op.drop_table('resume_versions')
    op.drop_index(op.f('ix_job_links_job_id'), table_name='job_links')
    op.drop_table('job_links')
    op.drop_table('profile_versions')
    op.drop_table('parts')
    op.drop_table('llm_cache')
    op.drop_table('keyword_index')
    op.drop_table('jobs')
    op.drop_table('documents')
