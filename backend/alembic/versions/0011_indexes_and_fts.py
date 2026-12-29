"""GIN trigram, full-text search (simple/multilingual), and partial queue indexes.

Revision ID: 0011_indexes_and_fts
Revises: 0010_ops_tables
Create Date: 2026-12-29
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0011_indexes_and_fts"
down_revision: str | None = "0010_ops_tables"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_index(
        "ix_subjects_title_trgm",
        "subjects",
        ["title"],
        postgresql_using="gin",
        postgresql_ops={"title": "gin_trgm_ops"},
    )
    op.create_index(
        "ix_topics_title_trgm",
        "topics",
        ["title"],
        postgresql_using="gin",
        postgresql_ops={"title": "gin_trgm_ops"},
    )
    op.create_index(
        "ix_resources_title_trgm",
        "resources",
        ["title"],
        postgresql_using="gin",
        postgresql_ops={"title": "gin_trgm_ops"},
    )
    op.create_index(
        "ix_resources_fts_simple",
        "resources",
        [sa.text("to_tsvector('simple', title || ' ' || COALESCE(description, ''))")],
        postgresql_using="gin",
    )
    op.create_index(
        "ix_background_jobs_queued_poll",
        "background_jobs",
        ["status", sa.text("priority DESC"), "next_run_at"],
        postgresql_where=sa.text("status = 'queued'"),
    )


def downgrade() -> None:
    op.drop_index("ix_background_jobs_queued_poll", table_name="background_jobs")
    op.drop_index("ix_resources_fts_simple", table_name="resources")
    op.drop_index("ix_resources_title_trgm", table_name="resources")
    op.drop_index("ix_topics_title_trgm", table_name="topics")
    op.drop_index("ix_subjects_title_trgm", table_name="subjects")
