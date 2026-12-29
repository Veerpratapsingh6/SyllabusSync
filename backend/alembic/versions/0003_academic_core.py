"""Multi-university academic hierarchy tables and user academic profiles.

Revision ID: 0003_academic_core
Revises: 0002_identity_and_auth
Create Date: 2026-12-29
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0003_academic_core"
down_revision: str | None = "0002_identity_and_auth"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_NIL_UUID = "00000000-0000-0000-0000-000000000000"


def upgrade() -> None:
    op.create_table(
        "universities",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("name", sa.String(length=240), nullable=False),
        sa.Column("short_name", sa.String(length=60), nullable=True),
        sa.Column("slug", sa.String(length=120), nullable=False),
        sa.Column(
            "country", sa.String(length=100), server_default=sa.text("'India'"), nullable=False
        ),
        sa.Column("state", sa.String(length=100), nullable=True),
        sa.Column("city", sa.String(length=100), nullable=True),
        sa.Column("official_website", sa.Text(), nullable=True),
        sa.Column("logo_url", sa.Text(), nullable=True),
        sa.Column("is_verified", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column("is_archived", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column("archived_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_by", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.CheckConstraint(
            "official_website IS NULL OR official_website ~* '^https?://'",
            name="ck_universities_website_scheme",
        ),
        sa.ForeignKeyConstraint(["created_by"], ["users.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("slug"),
    )
    op.create_index("ix_universities_name_lower", "universities", [sa.text("lower(name)")])
    op.create_index("ix_universities_is_archived", "universities", ["is_archived"])

    op.create_table(
        "programmes",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("university_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("name", sa.String(length=200), nullable=False),
        sa.Column("code", sa.String(length=40), nullable=False),
        sa.Column("degree_level", sa.String(length=60), nullable=True),
        sa.Column("duration_years", sa.Numeric(3, 1), nullable=True),
        sa.Column("is_archived", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column("archived_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.CheckConstraint(
            "duration_years IS NULL OR (duration_years >= 0.5 AND duration_years <= 10)",
            name="ck_programmes_duration_years",
        ),
        sa.ForeignKeyConstraint(["university_id"], ["universities.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("university_id", "id", name="uq_programmes_univ_id"),
    )
    op.create_index(
        "uq_programmes_univ_code",
        "programmes",
        ["university_id", sa.text("lower(code)")],
        unique=True,
    )

    op.create_table(
        "departments",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("university_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("programme_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("name", sa.String(length=200), nullable=False),
        sa.Column("code", sa.String(length=40), nullable=False),
        sa.Column("is_archived", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column("archived_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.ForeignKeyConstraint(["university_id"], ["universities.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(
            ["university_id", "programme_id"],
            ["programmes.university_id", "programmes.id"],
            ondelete="RESTRICT",
            name="fk_departments_univ_programme",
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("university_id", "id", name="uq_departments_univ_id"),
    )
    op.create_index(
        "uq_departments_univ_prog_code",
        "departments",
        [
            "university_id",
            sa.text(f"COALESCE(programme_id, '{_NIL_UUID}'::uuid)"),
            sa.text("lower(code)"),
        ],
        unique=True,
    )

    op.create_table(
        "academic_regulations",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("university_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("programme_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("department_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("name", sa.String(length=160), nullable=False),
        sa.Column("effective_from_year", sa.SmallInteger(), nullable=False),
        sa.Column("effective_to_year", sa.SmallInteger(), nullable=True),
        sa.Column("is_archived", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column("archived_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.CheckConstraint(
            "effective_from_year BETWEEN 1950 AND 2100", name="ck_acad_reg_from_year"
        ),
        sa.CheckConstraint(
            "effective_to_year IS NULL OR effective_to_year >= effective_from_year",
            name="ck_acad_reg_to_year",
        ),
        sa.ForeignKeyConstraint(["university_id"], ["universities.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(
            ["university_id", "programme_id"],
            ["programmes.university_id", "programmes.id"],
            ondelete="RESTRICT",
            name="fk_acad_reg_univ_programme",
        ),
        sa.ForeignKeyConstraint(
            ["university_id", "department_id"],
            ["departments.university_id", "departments.id"],
            ondelete="RESTRICT",
            name="fk_acad_reg_univ_department",
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("university_id", "id", name="uq_academic_regulations_univ_id"),
    )
    op.create_index(
        "ix_acad_reg_univ_prog_dept",
        "academic_regulations",
        ["university_id", "programme_id", "department_id"],
    )

    # source_upload_id FK is intentionally added in 0012 to avoid circular dependency.
    op.create_table(
        "syllabus_versions",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("academic_regulation_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("owner_user_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column(
            "visibility",
            sa.String(length=30),
            server_default=sa.text("'private_user'"),
            nullable=False,
        ),
        sa.Column("version_label", sa.String(length=80), nullable=False),
        sa.Column("effective_year", sa.SmallInteger(), nullable=True),
        sa.Column("previous_version_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("source_upload_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column(
            "approval_status",
            sa.String(length=30),
            server_default=sa.text("'draft'"),
            nullable=False,
        ),
        sa.Column("approved_by", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("approved_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("is_archived", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column("archived_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.CheckConstraint(
            "visibility IN ('public_official', 'community_pending', 'private_user')",
            name="ck_syllabus_versions_visibility",
        ),
        sa.CheckConstraint(
            "approval_status IN ('draft', 'pending_review', 'approved', 'rejected', 'superseded')",
            name="ck_syllabus_versions_approval_status",
        ),
        sa.CheckConstraint(
            "previous_version_id IS DISTINCT FROM id",
            name="ck_syllabus_versions_no_self_cycle",
        ),
        sa.CheckConstraint(
            "visibility <> 'public_official' OR academic_regulation_id IS NOT NULL",
            name="ck_syllabus_versions_public_has_reg",
        ),
        sa.ForeignKeyConstraint(
            ["academic_regulation_id"], ["academic_regulations.id"], ondelete="RESTRICT"
        ),
        sa.ForeignKeyConstraint(["owner_user_id"], ["users.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(
            ["previous_version_id"], ["syllabus_versions.id"], ondelete="SET NULL"
        ),
        sa.ForeignKeyConstraint(["approved_by"], ["users.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("academic_regulation_id", "id", name="uq_syllabus_versions_reg_id"),
    )
    op.create_index(
        "ix_syllabus_versions_reg_approval",
        "syllabus_versions",
        ["academic_regulation_id", "approval_status"],
    )
    op.create_index(
        "ix_syllabus_versions_owner_vis", "syllabus_versions", ["owner_user_id", "visibility"]
    )

    op.create_table(
        "semesters",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("syllabus_version_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("semester_number", sa.SmallInteger(), nullable=False),
        sa.Column("label", sa.String(length=80), nullable=False),
        sa.Column("display_order", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.Column("is_archived", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column("archived_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.CheckConstraint("semester_number > 0", name="ck_semesters_num_pos"),
        sa.ForeignKeyConstraint(
            ["syllabus_version_id"], ["syllabus_versions.id"], ondelete="RESTRICT"
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("syllabus_version_id", "semester_number", name="uq_semesters_ver_num"),
        sa.UniqueConstraint("syllabus_version_id", "id", name="uq_semesters_ver_id"),
    )

    op.create_table(
        "subjects",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("semester_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("code", sa.String(length=40), nullable=False),
        sa.Column("title", sa.String(length=240), nullable=False),
        sa.Column("credits", sa.Numeric(4, 1), server_default=sa.text("0"), nullable=False),
        sa.Column(
            "subject_type", sa.String(length=20), server_default=sa.text("'core'"), nullable=False
        ),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("official_outcomes_json", postgresql.JSONB(), nullable=True),
        sa.Column("is_archived", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column("archived_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.CheckConstraint(
            "subject_type IN ('core', 'elective', 'lab', 'project', 'audit')",
            name="ck_subjects_type",
        ),
        sa.CheckConstraint("credits >= 0", name="ck_subjects_credits_nonneg"),
        sa.ForeignKeyConstraint(["semester_id"], ["semesters.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "uq_subjects_sem_code",
        "subjects",
        ["semester_id", sa.text("lower(code)")],
        unique=True,
    )
    op.create_index("ix_subjects_semester_id", "subjects", ["semester_id"])

    op.create_table(
        "units",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("subject_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("unit_number", sa.SmallInteger(), nullable=False),
        sa.Column("title", sa.String(length=240), nullable=False),
        sa.Column("summary", sa.Text(), nullable=True),
        sa.Column("recommended_hours", sa.Numeric(5, 1), nullable=True),
        sa.Column("display_order", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.Column("is_archived", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column("archived_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.CheckConstraint("unit_number > 0", name="ck_units_num_pos"),
        sa.CheckConstraint(
            "recommended_hours IS NULL OR recommended_hours >= 0", name="ck_units_hours_nonneg"
        ),
        sa.ForeignKeyConstraint(["subject_id"], ["subjects.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("subject_id", "unit_number", name="uq_units_subject_num"),
    )
    op.create_index("ix_units_subject_id", "units", ["subject_id"])

    op.create_table(
        "topics",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("unit_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("title", sa.String(length=300), nullable=False),
        sa.Column("canonical_title", sa.String(length=300), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column(
            "difficulty_level",
            sa.String(length=20),
            server_default=sa.text("'unspecified'"),
            nullable=False,
        ),
        sa.Column("estimated_minutes", sa.Integer(), nullable=True),
        sa.Column("display_order", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.Column("keywords_json", postgresql.JSONB(), nullable=True),
        sa.Column(
            "is_verified_structure", sa.Boolean(), server_default=sa.text("false"), nullable=False
        ),
        sa.Column("is_archived", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column("archived_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.CheckConstraint(
            "difficulty_level IN ('beginner', 'intermediate', 'advanced', 'unspecified')",
            name="ck_topics_difficulty",
        ),
        sa.CheckConstraint(
            "estimated_minutes IS NULL OR estimated_minutes > 0",
            name="ck_topics_estimated_minutes_pos",
        ),
        sa.ForeignKeyConstraint(["unit_id"], ["units.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_topics_unit_id", "topics", ["unit_id"])
    op.create_index("ix_topics_canonical_title", "topics", ["canonical_title"])

    op.create_table(
        "subtopics",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("topic_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("title", sa.String(length=300), nullable=False),
        sa.Column("canonical_title", sa.String(length=300), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("display_order", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.Column("is_archived", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column("archived_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.ForeignKeyConstraint(["topic_id"], ["topics.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("topic_id", "id", name="uq_subtopics_topic_id"),
    )
    op.create_index("ix_subtopics_topic_id", "subtopics", ["topic_id"])
    op.create_index("ix_subtopics_canonical_title", "subtopics", ["canonical_title"])

    op.create_table(
        "user_academic_profiles",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("university_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("programme_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("department_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("academic_regulation_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("syllabus_version_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("current_semester_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("custom_university_name", sa.String(length=240), nullable=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["university_id"], ["universities.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["programme_id"], ["programmes.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["department_id"], ["departments.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(
            ["academic_regulation_id"], ["academic_regulations.id"], ondelete="RESTRICT"
        ),
        sa.ForeignKeyConstraint(
            ["syllabus_version_id"], ["syllabus_versions.id"], ondelete="RESTRICT"
        ),
        sa.ForeignKeyConstraint(["current_semester_id"], ["semesters.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(
            ["university_id", "programme_id"],
            ["programmes.university_id", "programmes.id"],
            ondelete="RESTRICT",
            name="fk_uap_univ_programme",
        ),
        sa.ForeignKeyConstraint(
            ["university_id", "department_id"],
            ["departments.university_id", "departments.id"],
            ondelete="RESTRICT",
            name="fk_uap_univ_department",
        ),
        sa.ForeignKeyConstraint(
            ["university_id", "academic_regulation_id"],
            ["academic_regulations.university_id", "academic_regulations.id"],
            ondelete="RESTRICT",
            name="fk_uap_univ_regulation",
        ),
        sa.ForeignKeyConstraint(
            ["academic_regulation_id", "syllabus_version_id"],
            ["syllabus_versions.academic_regulation_id", "syllabus_versions.id"],
            ondelete="RESTRICT",
            name="fk_uap_reg_syllabus_version",
        ),
        sa.ForeignKeyConstraint(
            ["syllabus_version_id", "current_semester_id"],
            ["semesters.syllabus_version_id", "semesters.id"],
            ondelete="RESTRICT",
            name="fk_uap_version_semester",
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("user_id"),
    )
    op.create_index("ix_uap_university_id", "user_academic_profiles", ["university_id"])
    op.create_index("ix_uap_syllabus_version_id", "user_academic_profiles", ["syllabus_version_id"])


def downgrade() -> None:
    op.drop_table("user_academic_profiles")
    op.drop_table("subtopics")
    op.drop_table("topics")
    op.drop_table("units")
    op.drop_table("subjects")
    op.drop_table("semesters")
    op.drop_table("syllabus_versions")
    op.drop_table("academic_regulations")
    op.drop_table("departments")
    op.drop_table("programmes")
    op.drop_table("universities")
