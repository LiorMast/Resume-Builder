"""Database connection and schema (Postgres: JSONB and text[] columns).

DATABASE_URL picks the database; it defaults to the docker-compose service.
"""
from __future__ import annotations

import os

from sqlalchemy import (Boolean, Column, DateTime, ForeignKey, Index, Integer, LargeBinary, MetaData, SmallInteger,
                        Table, Text, UniqueConstraint, create_engine, func, text)
from sqlalchemy.dialects.postgresql import ARRAY, JSON, JSONB
from sqlalchemy.engine import Engine

from backend.apply.model import ACTIVE

DEFAULT_URL = "postgresql+psycopg://resume:resume@127.0.0.1:5433/resume_builder"

metadata = MetaData()


def _list() -> Column:
    return ARRAY(Text)


def _now(name: str) -> Column:
    return Column(name, DateTime(timezone=True), nullable=False, server_default=func.now())


# Every saved profile; the newest row is the current profile. JSON (not JSONB) keeps the key order as written.
profile_versions = Table(
    "profile_versions", metadata,
    Column("id", Integer, primary_key=True),
    Column("data", JSON, nullable=False),
    _now("saved_at"))

# The resume-parts table (written by the build, patched by library edits). `position` keeps the build's order.
parts = Table(
    "parts", metadata,
    Column("part_id", Text, primary_key=True),
    Column("position", Integer, nullable=False),
    *(Column(c, Text, nullable=False, server_default="") for c in (
        "section", "entity", "group_heading", "label", "text", "lang", "status", "status_note", "claim_group",
        "first_seen", "last_seen")),
    Column("uses", Integer, nullable=False, server_default="0"),
    *(Column(c, _list(), nullable=False, server_default="{}") for c in ("keywords", "profile_facts", "tracks",
                                                                         "sources")))

# The keyword index (written by the build), in the keyword_index.csv format.
keyword_index = Table(
    "keyword_index", metadata,
    Column("keyword", Text, primary_key=True),
    Column("position", Integer, nullable=False),
    *(Column(c, Text, nullable=False, server_default="") for c in (
        "category", "aliases", "profile_tier", "sections", "verified_part_ids")),
    *(Column(c, Integer, nullable=False, server_default="0") for c in ("n_parts", "n_verified", "n_resumes")))

# JSON documents by key: keywords, titles, custom_parts, status_overrides, generate_defaults, llm_provider, revision,
# built_at.
# JSON (not JSONB) keeps the key order as written.
documents = Table(
    "documents", metadata,
    Column("key", Text, primary_key=True),
    Column("value", JSON, nullable=False),
    _now("updated_at"))

llm_cache = Table(
    "llm_cache", metadata,
    Column("key", Text, primary_key=True),
    Column("value", JSONB, nullable=False))

jobs = Table(
    "jobs", metadata,
    Column("id", Integer, primary_key=True),
    *(Column(c, Text, nullable=False, server_default="") for c in (
        "title", "company", "location", "posting", "notes")),
    Column("apply_url", Text, nullable=False, server_default=""),  # the application form's address, '' when unknown
    Column("headline", Text, nullable=False, server_default=""),  # the resume's title when picked, '' to work it out
    Column("contacts", JSONB, nullable=False, server_default=text("'[]'::jsonb")),
    Column("options", JSONB),  # null: use the saved defaults
    Column("edits", JSONB, nullable=False, server_default=text("'{}'::jsonb")),
    Column("added", JSONB, nullable=False, server_default=text("'[]'::jsonb")),
    Column("removed", JSONB, nullable=False, server_default=text("'[]'::jsonb")),
    # Short versions linked to their sentence: {slot: {before, text}}, used when the resume runs too long.
    Column("shorts", JSONB, nullable=False, server_default=text("'{}'::jsonb")),
    Column("base_version_id", Integer, ForeignKey("resume_versions.id", ondelete="SET NULL", use_alter=True)),
    Column("sent_version_id", Integer, ForeignKey("resume_versions.id", ondelete="SET NULL", use_alter=True)),
    Column("sent_at", DateTime(timezone=True)),
    Column("coverage", JSONB),  # {matched, wanted} as last computed, for the jobs list
    _now("created_at"),
    _now("updated_at"))

job_links = Table(
    "job_links", metadata,
    Column("id", Integer, primary_key=True),
    Column("job_id", Integer, ForeignKey("jobs.id", ondelete="CASCADE"), nullable=False, index=True),
    Column("url", Text, nullable=False),
    Column("normalized_url", Text, nullable=False, unique=True),
    Column("host", Text, nullable=False, server_default=""),
    _now("added_at"))

# Frozen resume snapshots. `content_id` is tools.repository.resume_id: saving the same resume twice keeps one row.
resume_versions = Table(
    "resume_versions", metadata,
    Column("id", Integer, primary_key=True),
    Column("job_id", Integer, ForeignKey("jobs.id", ondelete="CASCADE"), nullable=False, index=True),
    Column("content_id", Text, nullable=False),
    Column("title", Text, nullable=False, server_default=""),
    Column("posting", Text, nullable=False, server_default=""),
    Column("posting_keywords", _list(), nullable=False, server_default="{}"),
    Column("resume", JSONB, nullable=False),
    _now("saved_at"),
    UniqueConstraint("job_id", "content_id"))


# The job feed's pool: postings fetched from job boards or added by hand. `data` is a backend.feed.pool.Job as a
# dict; `status` is '' or what the user did with it ('saved', 'removed'). `tags` are the posting's dictionary
# keywords; `tag_key` says which dictionary and text they were found with (tagging is too slow to redo per search).
feed_postings = Table(
    "feed_postings", metadata,
    Column("id", Text, primary_key=True),
    Column("data", JSONB, nullable=False),
    Column("tags", _list(), nullable=False, server_default="{}"),
    Column("tag_key", Text, nullable=False, server_default=""),
    Column("status", Text, nullable=False, server_default=""),
    Column("status_at", DateTime(timezone=True)))


# Applications sent (or being sent) by the auto-apply worker: one row per attempt. `questions` and `answers` are the
# form as read and what was (or will be) filled in; `needs` says what the user must do, `waiting_for` what a run is
# waiting for right now ('', 'code', 'captcha', 'login'). `diagnosis` is what the self-repair found after a failure
# (backend/apply/healing.py), `fix` the repair its runs use (backend/apply/fixes.py). `batch` numbers the applications
# sent together (null: asked for alone), `turn` says when the queue takes it. See backend/apply/model.py for the shapes,
# statuses and turns.
applications = Table(
    "applications", metadata,
    Column("id", Integer, primary_key=True),
    Column("job_id", Integer, ForeignKey("jobs.id", ondelete="CASCADE"), nullable=False, index=True),
    Column("version_id", Integer, ForeignKey("resume_versions.id", ondelete="SET NULL")),
    Column("status", Text, nullable=False, server_default="queued"),
    Column("mode", Text, nullable=False, server_default="auto"),
    *(Column(c, Text, nullable=False, server_default="") for c in (
        "recipe", "apply_url", "needs", "waiting_for", "error")),
    *(Column(c, Boolean, nullable=False, server_default=text("false")) for c in ("dry_run", "attended")),
    *(Column(c, JSONB, nullable=False, server_default=text("'[]'::jsonb")) for c in ("questions", "answers")),
    *(Column(c, JSONB(none_as_null=True)) for c in ("diagnosis", "fix")),
    _now("created_at"),
    _now("updated_at"),
    Column("submitted_at", DateTime(timezone=True)),
    Column("heartbeat_at", DateTime(timezone=True)),
    Column("batch", Integer),
    Column("turn", SmallInteger, nullable=False, server_default=text("0")))

# At most one application in progress per job, even when Send is pressed twice at once.
Index("ix_applications_one_active", applications.c.job_id, unique=True,
      postgresql_where=applications.c.status.in_(ACTIVE))

# What happened during an application, with a screenshot where one was taken.
application_events = Table(
    "application_events", metadata,
    Column("id", Integer, primary_key=True),
    Column("application_id", Integer, ForeignKey("applications.id", ondelete="CASCADE"), nullable=False, index=True),
    _now("at"),
    *(Column(c, Text, nullable=False, server_default="") for c in ("kind", "message")),
    Column("shot", LargeBinary))


def database_url() -> str:
    return os.environ.get("DATABASE_URL") or DEFAULT_URL


_engine: Engine | None = None


def engine() -> Engine:
    global _engine
    if _engine is None:
        _engine = create_engine(database_url(), pool_pre_ping=True)
    return _engine


def use_database(url: str) -> Engine:
    """Point the app at another database (tests)."""
    global _engine
    if _engine is not None:
        _engine.dispose()
    _engine = create_engine(url, pool_pre_ping=True)
    return _engine
