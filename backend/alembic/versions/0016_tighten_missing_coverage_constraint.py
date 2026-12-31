"""Tighten ck_coverage_missing_requires_inspectable to disallow official_syllabus_toc.

An official syllabus TOC proves a topic belongs to the syllabus; it does not prove that a
learning resource fails to teach it. AI `missing` verdicts require complete, inspectable
Tier-1 resource transcript evidence (`tier1_transcript_verified` or
`tier1_transcript_unverified`). Authorized human reviewers may still set
`human_corrected_status = 'missing'` on the separate human verification plane.

Revision ID: 0016_tighten_missing_rule
Revises: 0015_multisubject_planner
Create Date: 2026-12-30
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0016_tighten_missing_rule"
down_revision: str | None = "0015_multisubject_planner"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.drop_constraint(
        "ck_coverage_missing_requires_inspectable",
        "coverage_evidence",
        type_="check",
    )
    op.create_check_constraint(
        "ck_coverage_missing_requires_inspectable",
        "coverage_evidence",
        "ai_coverage_status <> 'missing' OR evidence_tier IN "
        "('tier1_transcript_verified', 'tier1_transcript_unverified')",
    )


def downgrade() -> None:
    op.drop_constraint(
        "ck_coverage_missing_requires_inspectable",
        "coverage_evidence",
        type_="check",
    )
    op.create_check_constraint(
        "ck_coverage_missing_requires_inspectable",
        "coverage_evidence",
        "ai_coverage_status <> 'missing' OR evidence_tier IN "
        "('tier1_transcript_verified', 'tier1_transcript_unverified', 'official_syllabus_toc')",
    )
