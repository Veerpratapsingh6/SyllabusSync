"""Multi-university academic hierarchy ORM models (11 tables)."""

import uuid
from datetime import datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    Numeric,
    SmallInteger,
    String,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base
from app.models.base import SoftArchiveMixin, TimestampMixin, UUIDPrimaryKeyMixin
from app.models.constants import NIL_UUID


class University(UUIDPrimaryKeyMixin, TimestampMixin, SoftArchiveMixin, Base):
    __tablename__ = "universities"
    __table_args__ = (
        CheckConstraint(
            "official_website IS NULL OR official_website ~* '^https?://'",
            name="ck_universities_website_scheme",
        ),
        Index("ix_universities_name_lower", func.lower(text("name"))),
        Index("ix_universities_is_archived", "is_archived"),
    )

    name: Mapped[str] = mapped_column(String(240), nullable=False)
    short_name: Mapped[str | None] = mapped_column(String(60), nullable=True)
    slug: Mapped[str] = mapped_column(String(120), nullable=False, unique=True)
    country: Mapped[str] = mapped_column(
        String(100), nullable=False, server_default=text("'India'")
    )
    state: Mapped[str | None] = mapped_column(String(100), nullable=True)
    city: Mapped[str | None] = mapped_column(String(100), nullable=True)
    official_website: Mapped[str | None] = mapped_column(Text, nullable=True)
    logo_url: Mapped[str | None] = mapped_column(Text, nullable=True)
    is_verified: Mapped[bool] = mapped_column(
        Boolean, nullable=False, server_default=text("false")
    )
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )


class Programme(UUIDPrimaryKeyMixin, TimestampMixin, SoftArchiveMixin, Base):
    __tablename__ = "programmes"
    __table_args__ = (
        UniqueConstraint("university_id", "id", name="uq_programmes_univ_id"),
        CheckConstraint(
            "duration_years IS NULL OR (duration_years >= 0.5 AND duration_years <= 10)",
            name="ck_programmes_duration_years",
        ),
        Index(
            "uq_programmes_univ_code",
            "university_id",
            func.lower(text("code")),
            unique=True,
        ),
    )

    university_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("universities.id", ondelete="RESTRICT"), nullable=False
    )
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    code: Mapped[str] = mapped_column(String(40), nullable=False)
    degree_level: Mapped[str | None] = mapped_column(String(60), nullable=True)
    duration_years: Mapped[Decimal | None] = mapped_column(Numeric(3, 1), nullable=True)


class Department(UUIDPrimaryKeyMixin, TimestampMixin, SoftArchiveMixin, Base):
    __tablename__ = "departments"
    __table_args__ = (
        UniqueConstraint("university_id", "id", name="uq_departments_univ_id"),
        ForeignKeyConstraint(
            ["university_id", "programme_id"],
            ["programmes.university_id", "programmes.id"],
            ondelete="RESTRICT",
            name="fk_departments_univ_programme",
        ),
        Index(
            "uq_departments_univ_prog_code",
            "university_id",
            text(f"COALESCE(programme_id, '{NIL_UUID}'::uuid)"),
            func.lower(text("code")),
            unique=True,
        ),
    )

    university_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("universities.id", ondelete="RESTRICT"), nullable=False
    )
    programme_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), nullable=True)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    code: Mapped[str] = mapped_column(String(40), nullable=False)


class AcademicRegulation(UUIDPrimaryKeyMixin, TimestampMixin, SoftArchiveMixin, Base):
    __tablename__ = "academic_regulations"
    __table_args__ = (
        UniqueConstraint("university_id", "id", name="uq_academic_regulations_univ_id"),
        ForeignKeyConstraint(
            ["university_id", "programme_id"],
            ["programmes.university_id", "programmes.id"],
            ondelete="RESTRICT",
            name="fk_acad_reg_univ_programme",
        ),
        ForeignKeyConstraint(
            ["university_id", "department_id"],
            ["departments.university_id", "departments.id"],
            ondelete="RESTRICT",
            name="fk_acad_reg_univ_department",
        ),
        CheckConstraint(
            "effective_from_year BETWEEN 1950 AND 2100",
            name="ck_acad_reg_from_year",
        ),
        CheckConstraint(
            "effective_to_year IS NULL OR effective_to_year >= effective_from_year",
            name="ck_acad_reg_to_year",
        ),
        Index(
            "ix_acad_reg_univ_prog_dept",
            "university_id",
            "programme_id",
            "department_id",
        ),
    )

    university_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("universities.id", ondelete="RESTRICT"), nullable=False
    )
    programme_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    department_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), nullable=True)
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    effective_from_year: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    effective_to_year: Mapped[int | None] = mapped_column(SmallInteger, nullable=True)


class SyllabusVersion(UUIDPrimaryKeyMixin, TimestampMixin, SoftArchiveMixin, Base):
    __tablename__ = "syllabus_versions"
    __table_args__ = (
        UniqueConstraint("academic_regulation_id", "id", name="uq_syllabus_versions_reg_id"),
        CheckConstraint(
            "visibility IN ('public_official', 'community_pending', 'private_user')",
            name="ck_syllabus_versions_visibility",
        ),
        CheckConstraint(
            "approval_status IN ('draft', 'pending_review', 'approved', 'rejected', 'superseded')",
            name="ck_syllabus_versions_approval_status",
        ),
        CheckConstraint(
            "previous_version_id IS DISTINCT FROM id",
            name="ck_syllabus_versions_no_self_cycle",
        ),
        CheckConstraint(
            "visibility <> 'public_official' OR academic_regulation_id IS NOT NULL",
            name="ck_syllabus_versions_public_has_reg",
        ),
        Index("ix_syllabus_versions_reg_approval", "academic_regulation_id", "approval_status"),
        Index("ix_syllabus_versions_owner_vis", "owner_user_id", "visibility"),
    )

    academic_regulation_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("academic_regulations.id", ondelete="RESTRICT"),
        nullable=True,
    )
    owner_user_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    visibility: Mapped[str] = mapped_column(
        String(30), nullable=False, server_default=text("'private_user'")
    )
    version_label: Mapped[str] = mapped_column(String(80), nullable=False)
    effective_year: Mapped[int | None] = mapped_column(SmallInteger, nullable=True)
    previous_version_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("syllabus_versions.id", ondelete="SET NULL"),
        nullable=True,
    )
    source_upload_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey(
            "syllabus_uploads.id",
            ondelete="SET NULL",
            use_alter=True,
            name="fk_syllabus_versions_source_upload",
        ),
        nullable=True,
    )
    approval_status: Mapped[str] = mapped_column(
        String(30), nullable=False, server_default=text("'draft'")
    )
    approved_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class Semester(UUIDPrimaryKeyMixin, TimestampMixin, SoftArchiveMixin, Base):
    __tablename__ = "semesters"
    __table_args__ = (
        UniqueConstraint("syllabus_version_id", "semester_number", name="uq_semesters_ver_num"),
        UniqueConstraint("syllabus_version_id", "id", name="uq_semesters_ver_id"),
        CheckConstraint("semester_number > 0", name="ck_semesters_num_pos"),
    )

    syllabus_version_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("syllabus_versions.id", ondelete="RESTRICT"), nullable=False
    )
    semester_number: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    label: Mapped[str] = mapped_column(String(80), nullable=False)
    display_order: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("0"))


class Subject(UUIDPrimaryKeyMixin, TimestampMixin, SoftArchiveMixin, Base):
    __tablename__ = "subjects"
    __table_args__ = (
        CheckConstraint(
            "subject_type IN ('core', 'elective', 'lab', 'project', 'audit')",
            name="ck_subjects_type",
        ),
        CheckConstraint("credits >= 0", name="ck_subjects_credits_nonneg"),
        Index("uq_subjects_sem_code", "semester_id", func.lower(text("code")), unique=True),
        Index("ix_subjects_semester_id", "semester_id"),
        Index(
            "ix_subjects_title_trgm",
            "title",
            postgresql_using="gin",
            postgresql_ops={"title": "gin_trgm_ops"},
        ),
    )

    semester_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("semesters.id", ondelete="RESTRICT"), nullable=False
    )
    code: Mapped[str] = mapped_column(String(40), nullable=False)
    title: Mapped[str] = mapped_column(String(240), nullable=False)
    credits: Mapped[Decimal] = mapped_column(
        Numeric(4, 1), nullable=False, server_default=text("0")
    )
    subject_type: Mapped[str] = mapped_column(
        String(20), nullable=False, server_default=text("'core'")
    )
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    official_outcomes_json: Mapped[dict[str, Any] | list[Any] | None] = mapped_column(
        JSONB, nullable=True
    )


class Unit(UUIDPrimaryKeyMixin, TimestampMixin, SoftArchiveMixin, Base):
    __tablename__ = "units"
    __table_args__ = (
        UniqueConstraint("subject_id", "unit_number", name="uq_units_subject_num"),
        CheckConstraint("unit_number > 0", name="ck_units_num_pos"),
        CheckConstraint(
            "recommended_hours IS NULL OR recommended_hours >= 0",
            name="ck_units_hours_nonneg",
        ),
        Index("ix_units_subject_id", "subject_id"),
    )

    subject_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("subjects.id", ondelete="RESTRICT"), nullable=False
    )
    unit_number: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    title: Mapped[str] = mapped_column(String(240), nullable=False)
    summary: Mapped[str | None] = mapped_column(Text, nullable=True)
    recommended_hours: Mapped[Decimal | None] = mapped_column(Numeric(5, 1), nullable=True)
    display_order: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("0"))


class Topic(UUIDPrimaryKeyMixin, TimestampMixin, SoftArchiveMixin, Base):
    __tablename__ = "topics"
    __table_args__ = (
        CheckConstraint(
            "difficulty_level IN ('beginner', 'intermediate', 'advanced', 'unspecified')",
            name="ck_topics_difficulty",
        ),
        CheckConstraint(
            "estimated_minutes IS NULL OR estimated_minutes > 0",
            name="ck_topics_estimated_minutes_pos",
        ),
        Index("ix_topics_unit_id", "unit_id"),
        Index("ix_topics_canonical_title", "canonical_title"),
        Index(
            "ix_topics_title_trgm",
            "title",
            postgresql_using="gin",
            postgresql_ops={"title": "gin_trgm_ops"},
        ),
    )

    unit_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("units.id", ondelete="RESTRICT"), nullable=False
    )
    title: Mapped[str] = mapped_column(String(300), nullable=False)
    canonical_title: Mapped[str] = mapped_column(String(300), nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    difficulty_level: Mapped[str] = mapped_column(
        String(20), nullable=False, server_default=text("'unspecified'")
    )
    estimated_minutes: Mapped[int | None] = mapped_column(Integer, nullable=True)
    display_order: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("0"))
    keywords_json: Mapped[list[str] | None] = mapped_column(JSONB, nullable=True)
    is_verified_structure: Mapped[bool] = mapped_column(
        Boolean, nullable=False, server_default=text("false")
    )


class Subtopic(UUIDPrimaryKeyMixin, TimestampMixin, SoftArchiveMixin, Base):
    __tablename__ = "subtopics"
    __table_args__ = (
        UniqueConstraint("topic_id", "id", name="uq_subtopics_topic_id"),
        Index("ix_subtopics_topic_id", "topic_id"),
        Index("ix_subtopics_canonical_title", "canonical_title"),
    )

    topic_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("topics.id", ondelete="RESTRICT"), nullable=False
    )
    title: Mapped[str] = mapped_column(String(300), nullable=False)
    canonical_title: Mapped[str] = mapped_column(String(300), nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    display_order: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("0"))


class SyllabusTextbook(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "syllabus_textbooks"
    __table_args__ = (
        CheckConstraint(
            "book_role IN ('textbook', 'reference')", name="ck_syllabus_textbooks_role"
        ),
        CheckConstraint(
            "extraction_confidence IS NULL OR "
            "(extraction_confidence >= 0 AND extraction_confidence <= 1)",
            name="ck_syllabus_textbooks_confidence",
        ),
        CheckConstraint(
            "source_page_number IS NULL OR source_page_number >= 1",
            name="ck_syllabus_textbooks_page",
        ),
        Index("ix_syllabus_textbooks_subject_id", "subject_id"),
    )

    subject_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("subjects.id", ondelete="CASCADE"), nullable=False
    )
    resource_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("resources.id", ondelete="SET NULL"), nullable=True
    )
    raw_citation_text: Mapped[str] = mapped_column(Text, nullable=False)
    extracted_title: Mapped[str | None] = mapped_column(String(300), nullable=True)
    extracted_author: Mapped[str | None] = mapped_column(String(240), nullable=True)
    extracted_publisher: Mapped[str | None] = mapped_column(String(200), nullable=True)
    extracted_edition: Mapped[str | None] = mapped_column(String(80), nullable=True)
    book_role: Mapped[str] = mapped_column(
        String(20), nullable=False, server_default=text("'textbook'")
    )
    relevant_chapters_text: Mapped[str | None] = mapped_column(Text, nullable=True)
    is_chapter_mapping_verified: Mapped[bool] = mapped_column(
        Boolean, nullable=False, server_default=text("false")
    )
    extraction_confidence: Mapped[Decimal | None] = mapped_column(Numeric(4, 3), nullable=True)
    source_page_number: Mapped[int | None] = mapped_column(SmallInteger, nullable=True)
