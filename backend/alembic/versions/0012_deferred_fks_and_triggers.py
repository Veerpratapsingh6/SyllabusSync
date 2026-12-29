"""Deferred circular foreign keys and database-level integrity/immutability triggers.

Revision ID: 0012_deferred_fks_and_triggers
Revises: 0011_indexes_and_fts
Create Date: 2026-12-29
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0012_deferred_fks_and_triggers"
down_revision: str | None = "0011_indexes_and_fts"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_UPDATED_AT_TABLES = (
    "users",
    "user_sessions",
    "password_reset_tokens",
    "email_verification_tokens",
    "user_academic_profiles",
    "universities",
    "programmes",
    "departments",
    "academic_regulations",
    "syllabus_versions",
    "semesters",
    "subjects",
    "units",
    "topics",
    "subtopics",
    "syllabus_textbooks",
    "syllabus_uploads",
    "syllabus_extraction_runs",
    "resources",
    "playlists",
    "playlist_videos",
    "resource_transcripts",
    "resource_topics",
    "embedding_profiles",
    "content_embeddings",
    "coverage_evidence",
    "user_progress",
    "study_plans",
    "study_plan_tasks",
    "bookmarks",
    "saved_playlist_comparisons",
    "resource_reviews",
    "resource_reports",
    "contributor_submissions",
    "notifications",
    "background_jobs",
    "api_quota_usage",
)


def upgrade() -> None:
    # Deferred circular FKs
    op.create_foreign_key(
        "fk_syllabus_versions_source_upload",
        "syllabus_versions",
        "syllabus_uploads",
        ["source_upload_id"],
        ["id"],
        ondelete="SET NULL",
    )
    op.create_foreign_key(
        "fk_syllabus_uploads_latest_run",
        "syllabus_uploads",
        "syllabus_extraction_runs",
        ["latest_run_id"],
        ["id"],
        ondelete="SET NULL",
    )

    # Automatic updated_at triggers on all mutable tables (37 tables)
    for table in _UPDATED_AT_TABLES:
        op.execute(
            f"""
            CREATE TRIGGER trg_{table}_set_updated_at
                BEFORE UPDATE ON {table}
                FOR EACH ROW
                EXECUTE FUNCTION set_updated_at();
            """
        )

    # Append-only admin_activity_logs protection
    op.execute(
        """
        CREATE TRIGGER trg_admin_activity_logs_immutable
            BEFORE UPDATE OR DELETE ON admin_activity_logs
            FOR EACH ROW
            EXECUTE FUNCTION block_audit_mutation();
        """
    )

    # Academic regulation <-> department same-university & same-programme protection
    op.execute(
        """
        CREATE TRIGGER trg_academic_regulations_validate_dept
            BEFORE INSERT OR UPDATE ON academic_regulations
            FOR EACH ROW
            EXECUTE FUNCTION validate_academic_regulation_department();
        """
    )
    op.execute(
        """
        CREATE TRIGGER trg_departments_guard_reassignment
            BEFORE UPDATE OF university_id, programme_id ON departments
            FOR EACH ROW
            EXECUTE FUNCTION guard_department_reassignment();
        """
    )

    # Immutable AI coverage_evidence protection (update + delete)
    op.execute(
        """
        CREATE TRIGGER trg_coverage_evidence_protect_ai
            BEFORE UPDATE ON coverage_evidence
            FOR EACH ROW
            EXECUTE FUNCTION protect_coverage_evidence_ai_fields();
        """
    )
    op.execute(
        """
        CREATE TRIGGER trg_coverage_evidence_block_delete
            BEFORE DELETE ON coverage_evidence
            FOR EACH ROW
            EXECUTE FUNCTION block_coverage_evidence_delete();
        """
    )

    # Embedding unit L2 norm enforcement
    op.execute(
        """
        CREATE TRIGGER trg_content_embeddings_l2_norm
            BEFORE INSERT OR UPDATE ON content_embeddings
            FOR EACH ROW
            EXECUTE FUNCTION validate_embedding_l2_norm();
        """
    )


def downgrade() -> None:
    op.execute("DROP TRIGGER IF EXISTS trg_content_embeddings_l2_norm ON content_embeddings")
    op.execute("DROP TRIGGER IF EXISTS trg_coverage_evidence_block_delete ON coverage_evidence")
    op.execute("DROP TRIGGER IF EXISTS trg_coverage_evidence_protect_ai ON coverage_evidence")
    op.execute("DROP TRIGGER IF EXISTS trg_departments_guard_reassignment ON departments")
    op.execute(
        "DROP TRIGGER IF EXISTS trg_academic_regulations_validate_dept ON academic_regulations"
    )
    op.execute("DROP TRIGGER IF EXISTS trg_admin_activity_logs_immutable ON admin_activity_logs")

    for table in reversed(_UPDATED_AT_TABLES):
        op.execute(f"DROP TRIGGER IF EXISTS trg_{table}_set_updated_at ON {table}")

    op.drop_constraint(
        "fk_syllabus_uploads_latest_run", "syllabus_uploads", type_="foreignkey"
    )
    op.drop_constraint(
        "fk_syllabus_versions_source_upload", "syllabus_versions", type_="foreignkey"
    )
