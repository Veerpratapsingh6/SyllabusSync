"""Extensions and reusable PostgreSQL integrity trigger functions.

Revision ID: 0001_extensions_and_helpers
Revises: None
Create Date: 2026-12-29
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0001_extensions_and_helpers"
down_revision: str | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute("CREATE EXTENSION IF NOT EXISTS pgcrypto")
    op.execute("CREATE EXTENSION IF NOT EXISTS pg_trgm")
    op.execute("CREATE EXTENSION IF NOT EXISTS vector")

    # 1. Generic updated_at maintainer
    op.execute(
        """
        CREATE OR REPLACE FUNCTION set_updated_at()
        RETURNS TRIGGER AS $$
        BEGIN
            NEW.updated_at = now();
            RETURN NEW;
        END;
        $$ LANGUAGE plpgsql;
        """
    )

    # 2. Append-only protection for admin_activity_logs
    op.execute(
        """
        CREATE OR REPLACE FUNCTION block_audit_mutation()
        RETURNS TRIGGER AS $$
        BEGIN
            RAISE EXCEPTION 'admin_activity_logs is append-only; % is forbidden', TG_OP
                USING ERRCODE = '23001';
        END;
        $$ LANGUAGE plpgsql;
        """
    )

    # 3. Ensures academic_regulations.department_id matches same university & programme (or shared)
    op.execute(
        """
        CREATE OR REPLACE FUNCTION validate_academic_regulation_department()
        RETURNS TRIGGER AS $$
        DECLARE
            v_univ_id UUID;
            v_prog_id UUID;
        BEGIN
            IF NEW.department_id IS NOT NULL THEN
                SELECT university_id, programme_id
                  INTO v_univ_id, v_prog_id
                  FROM departments
                 WHERE id = NEW.department_id;

                IF v_univ_id IS DISTINCT FROM NEW.university_id THEN
                    RAISE EXCEPTION 'Department % belongs to a different university',
                        NEW.department_id
                        USING ERRCODE = '23514';
                END IF;

                IF v_prog_id IS NOT NULL AND v_prog_id IS DISTINCT FROM NEW.programme_id THEN
                    RAISE EXCEPTION 'Department % belongs to a different programme',
                        NEW.department_id
                        USING ERRCODE = '23514';
                END IF;
            END IF;
            RETURN NEW;
        END;
        $$ LANGUAGE plpgsql;
        """
    )

    # 4. Prevents reassigning a department away from academic_regulations referencing it
    op.execute(
        """
        CREATE OR REPLACE FUNCTION guard_department_reassignment()
        RETURNS TRIGGER AS $$
        BEGIN
            IF NEW.university_id IS DISTINCT FROM OLD.university_id
               OR NEW.programme_id IS DISTINCT FROM OLD.programme_id THEN
                IF EXISTS (
                    SELECT 1
                      FROM academic_regulations ar
                     WHERE ar.department_id = OLD.id
                       AND (
                           ar.university_id IS DISTINCT FROM NEW.university_id
                           OR (
                               NEW.programme_id IS NOT NULL
                               AND ar.programme_id IS DISTINCT FROM NEW.programme_id
                           )
                       )
                ) THEN
                    RAISE EXCEPTION
                        'Cannot reassign department % while referenced by academic_regulations',
                        OLD.id
                        USING ERRCODE = '23001';
                END IF;
            END IF;
            RETURN NEW;
        END;
        $$ LANGUAGE plpgsql;
        """
    )

    # 5. Protects immutable AI coverage evidence columns and supersession direction
    op.execute(
        """
        CREATE OR REPLACE FUNCTION protect_coverage_evidence_ai_fields()
        RETURNS TRIGGER AS $$
        BEGIN
            IF NEW.id IS DISTINCT FROM OLD.id
               OR NEW.topic_id IS DISTINCT FROM OLD.topic_id
               OR NEW.subtopic_id IS DISTINCT FROM OLD.subtopic_id
               OR NEW.resource_id IS DISTINCT FROM OLD.resource_id
               OR NEW.video_resource_id IS DISTINCT FROM OLD.video_resource_id
               OR NEW.evidence_tier IS DISTINCT FROM OLD.evidence_tier
               OR NEW.ai_coverage_status IS DISTINCT FROM OLD.ai_coverage_status
               OR NEW.coverage_reason_code IS DISTINCT FROM OLD.coverage_reason_code
               OR NEW.ai_confidence_score IS DISTINCT FROM OLD.ai_confidence_score
               OR NEW.semantic_similarity_score IS DISTINCT FROM OLD.semantic_similarity_score
               OR NEW.timestamp_start_sec IS DISTINCT FROM OLD.timestamp_start_sec
               OR NEW.timestamp_end_sec IS DISTINCT FROM OLD.timestamp_end_sec
               OR NEW.transcript_excerpt IS DISTINCT FROM OLD.transcript_excerpt
               OR NEW.explanation IS DISTINCT FROM OLD.explanation
               OR NEW.analysis_model IS DISTINCT FROM OLD.analysis_model
               OR NEW.prompt_version IS DISTINCT FROM OLD.prompt_version
               OR NEW.evidence_hash IS DISTINCT FROM OLD.evidence_hash
               OR NEW.created_at IS DISTINCT FROM OLD.created_at THEN
                RAISE EXCEPTION
                    'AI coverage evidence fields are immutable; insert a new row to reanalyze'
                    USING ERRCODE = '23514';
            END IF;

            IF OLD.is_current = false AND NEW.is_current = true THEN
                RAISE EXCEPTION 'Superseded coverage_evidence row cannot be reactivated'
                    USING ERRCODE = '23514';
            END IF;

            IF OLD.superseded_by_id IS NOT NULL
               AND NEW.superseded_by_id IS DISTINCT FROM OLD.superseded_by_id THEN
                RAISE EXCEPTION 'superseded_by_id cannot be changed once set'
                    USING ERRCODE = '23514';
            END IF;

            RETURN NEW;
        END;
        $$ LANGUAGE plpgsql;
        """
    )

    # 6. Blocks direct deletes of AI coverage history
    op.execute(
        """
        CREATE OR REPLACE FUNCTION block_coverage_evidence_delete()
        RETURNS TRIGGER AS $$
        BEGIN
            RAISE EXCEPTION 'coverage_evidence rows cannot be deleted; supersede them instead'
                USING ERRCODE = '23001';
        END;
        $$ LANGUAGE plpgsql;
        """
    )

    # 7. Enforces unit L2 norm on embeddings whose profile requires normalization
    op.execute(
        """
        CREATE OR REPLACE FUNCTION validate_embedding_l2_norm()
        RETURNS TRIGGER AS $$
        DECLARE
            v_requires_norm BOOLEAN;
            v_norm DOUBLE PRECISION;
        BEGIN
            SELECT is_l2_normalized
              INTO v_requires_norm
              FROM embedding_profiles
             WHERE id = NEW.embedding_profile_id;

            IF v_requires_norm THEN
                v_norm := vector_norm(NEW.embedding);
                IF v_norm < 0.995 OR v_norm > 1.005 THEN
                    RAISE EXCEPTION
                        'Embedding vector must be L2-normalized (got norm %)', v_norm
                        USING ERRCODE = '23514';
                END IF;
            END IF;
            RETURN NEW;
        END;
        $$ LANGUAGE plpgsql;
        """
    )


def downgrade() -> None:
    op.execute("DROP FUNCTION IF EXISTS validate_embedding_l2_norm()")
    op.execute("DROP FUNCTION IF EXISTS block_coverage_evidence_delete()")
    op.execute("DROP FUNCTION IF EXISTS protect_coverage_evidence_ai_fields()")
    op.execute("DROP FUNCTION IF EXISTS guard_department_reassignment()")
    op.execute("DROP FUNCTION IF EXISTS validate_academic_regulation_department()")
    op.execute("DROP FUNCTION IF EXISTS block_audit_mutation()")
    op.execute("DROP FUNCTION IF EXISTS set_updated_at()")
