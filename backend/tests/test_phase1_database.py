"""Phase 1 database schema, composite FK, immutability trigger, and constraint tests.

Every test runs against the real SyllabusSync PostgreSQL database inside an outer
transaction rolled back on teardown so zero test rows persist.
"""

import math
import uuid
from collections.abc import Generator
from datetime import UTC, date, datetime
from decimal import Decimal

import pytest
from sqlalchemy import inspect, text
from sqlalchemy.exc import DBAPIError, IntegrityError
from sqlalchemy.orm import Session

import app.models  # noqa: F401
from app.core.exceptions import AppError
from app.database import Base, engine
from app.models.academic import (
    AcademicRegulation,
    Department,
    Programme,
    Semester,
    Subject,
    Subtopic,
    SyllabusVersion,
    Topic,
    Unit,
    University,
)
from app.models.admin import AdminActivityLog
from app.models.constants import (
    DEFAULT_EMBEDDING_DIMENSIONS,
    EMBEDDING_PROFILE_RETRIEVAL_DOC_ID,
    EMBEDDING_PROFILE_SEMANTIC_SIM_ID,
)
from app.models.coverage import CoverageEvidence
from app.models.embedding import ContentEmbedding, EmbeddingProfile
from app.models.planner import Bookmark, StudyPlan, StudyPlanTask, UserProgress
from app.models.resource import Resource, ResourceTopic
from app.models.syllabus_upload import SyllabusExtractionRun, SyllabusUpload
from app.models.user import User, UserAcademicProfile
from app.services.integrity import (
    apply_human_verification,
    validate_academic_regulation_hierarchy,
    validate_topic_subtopic_pair,
    validate_user_academic_profile_chain,
)


def _unit_vector(seed_index: int = 0, dims: int = DEFAULT_EMBEDDING_DIMENSIONS) -> list[float]:
    vec = [0.0] * dims
    vec[seed_index % dims] = 1.0
    return vec


@pytest.fixture
def db() -> Generator[Session, None, None]:
    connection = engine.connect()
    outer_tx = connection.begin()
    session = Session(bind=connection, join_transaction_mode="create_savepoint")
    try:
        yield session
    finally:
        session.close()
        outer_tx.rollback()
        connection.close()


@pytest.fixture
def fixture_graph(db: Session) -> dict[str, object]:
    """Build two universities with programmes, departments, subjects, topics, and resources."""
    user = User(
        email=f"student-{uuid.uuid4().hex[:8]}@example.edu",
        password_hash="argon2id-hash-placeholder",
        full_name="Test Student",
        role="student",
    )
    admin = User(
        email=f"admin-{uuid.uuid4().hex[:8]}@example.edu",
        password_hash="argon2id-hash-placeholder",
        full_name="Test Admin",
        role="admin",
    )
    db.add_all([user, admin])
    db.flush()

    u1 = University(name="University One", slug=f"univ-1-{uuid.uuid4().hex[:6]}")
    u2 = University(name="University Two", slug=f"univ-2-{uuid.uuid4().hex[:6]}")
    db.add_all([u1, u2])
    db.flush()

    p1a = Programme(university_id=u1.id, name="B.Tech", code="BTECH")
    p1b = Programme(university_id=u1.id, name="M.Tech", code="MTECH")
    p2a = Programme(university_id=u2.id, name="B.Tech", code="BTECH")
    db.add_all([p1a, p1b, p2a])
    db.flush()

    d1_p1a = Department(university_id=u1.id, programme_id=p1a.id, name="CSE", code="CSE")
    d1_p1b = Department(university_id=u1.id, programme_id=p1b.id, name="AI", code="AI")
    d1_shared = Department(university_id=u1.id, programme_id=None, name="Applied Sci", code="AS")
    d2_p2a = Department(university_id=u2.id, programme_id=p2a.id, name="ECE", code="ECE")
    db.add_all([d1_p1a, d1_p1b, d1_shared, d2_p2a])
    db.flush()

    reg1 = AcademicRegulation(
        university_id=u1.id,
        programme_id=p1a.id,
        department_id=d1_p1a.id,
        name="R-2024",
        effective_from_year=2024,
    )
    reg2 = AcademicRegulation(
        university_id=u2.id,
        programme_id=p2a.id,
        department_id=d2_p2a.id,
        name="R-2024",
        effective_from_year=2024,
    )
    db.add_all([reg1, reg2])
    db.flush()

    sv1 = SyllabusVersion(
        academic_regulation_id=reg1.id,
        visibility="public_official",
        version_label="v1.0",
        approval_status="approved",
    )
    sv2 = SyllabusVersion(
        academic_regulation_id=reg2.id,
        visibility="public_official",
        version_label="v1.0",
        approval_status="approved",
    )
    db.add_all([sv1, sv2])
    db.flush()

    sem1 = Semester(syllabus_version_id=sv1.id, semester_number=3, label="Semester 3")
    sem2 = Semester(syllabus_version_id=sv2.id, semester_number=3, label="Semester 3")
    db.add_all([sem1, sem2])
    db.flush()

    subj = Subject(semester_id=sem1.id, code="BCS301", title="Database Management Systems")
    db.add(subj)
    db.flush()

    unit = Unit(subject_id=subj.id, unit_number=1, title="Relational Model")
    db.add(unit)
    db.flush()

    t1 = Topic(unit_id=unit.id, title="Normalization", canonical_title="normalization")
    t2 = Topic(unit_id=unit.id, title="Transactions", canonical_title="transactions")
    db.add_all([t1, t2])
    db.flush()

    st1 = Subtopic(topic_id=t1.id, title="BCNF", canonical_title="bcnf")
    st2 = Subtopic(topic_id=t2.id, title="ACID", canonical_title="acid")
    db.add_all([st1, st2])
    db.flush()

    res1 = Resource(
        resource_type="youtube_video",
        title="DBMS Normalization Deep Dive",
        url=f"https://example.edu/video/{uuid.uuid4().hex[:8]}",
        canonical_url=f"https://example.edu/video/{uuid.uuid4().hex[:8]}",
        external_provider="youtube",
        external_id=f"vid-{uuid.uuid4().hex[:8]}",
        metadata_source="youtube_api",
    )
    res2 = Resource(
        resource_type="youtube_video",
        title="Transactions Lecture",
        url=f"https://example.edu/video/{uuid.uuid4().hex[:8]}",
        canonical_url=f"https://example.edu/video/{uuid.uuid4().hex[:8]}",
        external_provider="youtube",
        external_id=f"vid-{uuid.uuid4().hex[:8]}",
        metadata_source="youtube_api",
    )
    db.add_all([res1, res2])
    db.flush()

    return {
        "user": user,
        "admin": admin,
        "u1": u1,
        "u2": u2,
        "p1a": p1a,
        "p1b": p1b,
        "p2a": p2a,
        "d1_p1a": d1_p1a,
        "d1_p1b": d1_p1b,
        "d1_shared": d1_shared,
        "d2_p2a": d2_p2a,
        "reg1": reg1,
        "reg2": reg2,
        "sv1": sv1,
        "sv2": sv2,
        "sem1": sem1,
        "sem2": sem2,
        "subj": subj,
        "unit": unit,
        "t1": t1,
        "t2": t2,
        "st1": st1,
        "st2": st2,
        "res1": res1,
        "res2": res2,
    }


def test_all_40_tables_present_and_match_metadata() -> None:
    inspector = inspect(engine)
    db_tables = set(inspector.get_table_names(schema="public")) - {"alembic_version"}
    orm_tables = set(Base.metadata.tables.keys())
    # 40 original Phase 1 tables + 6 additive Phase A tables + 3 additive Phase G tables = 49
    assert len(orm_tables) == 49
    assert db_tables == orm_tables


def test_seeded_embedding_profiles_and_single_active_per_task(db: Session) -> None:
    profiles = db.query(EmbeddingProfile).all()
    ids = {p.id for p in profiles}
    assert EMBEDDING_PROFILE_RETRIEVAL_DOC_ID in ids
    assert EMBEDDING_PROFILE_SEMANTIC_SIM_ID in ids

    with pytest.raises(IntegrityError), db.begin_nested():
        db.add(
            EmbeddingProfile(
                provider="gemini",
                model_name="gemini-embedding-002",
                dimensions=768,
                task_type="RETRIEVAL_DOCUMENT",
                is_l2_normalized=True,
                is_active=True,
            )
        )
        db.flush()


def test_content_embeddings_dimension_and_l2_norm_enforced(db: Session) -> None:
    entity_id = uuid.uuid4()

    # Unnormalized vector must fail trigger check
    with pytest.raises(DBAPIError, match="L2-normalized"), db.begin_nested():
        db.add(
            ContentEmbedding(
                embedding_profile_id=EMBEDDING_PROFILE_RETRIEVAL_DOC_ID,
                entity_type="topic",
                entity_id=entity_id,
                chunk_index=0,
                embedding=[1.0] * DEFAULT_EMBEDDING_DIMENSIONS,
                content_hash="a" * 64,
            )
        )
        db.flush()

    # Wrong dimension vector must fail type/check constraint
    with pytest.raises(DBAPIError), db.begin_nested():
        db.execute(
            text(
                "INSERT INTO content_embeddings "
                "(embedding_profile_id, entity_type, entity_id, chunk_index, "
                "embedding, content_hash) "
                "VALUES (:pid, 'topic', :eid, 0, '[1,0,0]'::vector, :h)"
            ),
            {
                "pid": str(EMBEDDING_PROFILE_RETRIEVAL_DOC_ID),
                "eid": str(entity_id),
                "h": "b" * 64,
            },
        )
        db.flush()

    # Valid normalized vector succeeds in both task spaces independently
    half_sqrt2 = 1.0 / math.sqrt(2)
    sim_vec = [half_sqrt2, half_sqrt2] + [0.0] * (DEFAULT_EMBEDDING_DIMENSIONS - 2)
    db.add_all(
        [
            ContentEmbedding(
                embedding_profile_id=EMBEDDING_PROFILE_RETRIEVAL_DOC_ID,
                entity_type="topic",
                entity_id=entity_id,
                chunk_index=0,
                embedding=_unit_vector(0),
                content_hash="c" * 64,
            ),
            ContentEmbedding(
                embedding_profile_id=EMBEDDING_PROFILE_SEMANTIC_SIM_ID,
                entity_type="topic",
                entity_id=entity_id,
                chunk_index=0,
                embedding=sim_vec,
                content_hash="d" * 64,
            ),
        ]
    )
    db.flush()

    distance = db.execute(
        text(
            "SELECT embedding <=> CAST(:q AS vector) "
            "FROM content_embeddings "
            "WHERE embedding_profile_id = :pid AND entity_id = :eid"
        ),
        {
            "q": str(_unit_vector(0)),
            "pid": str(EMBEDDING_PROFILE_RETRIEVAL_DOC_ID),
            "eid": str(entity_id),
        },
    ).scalar_one()
    assert distance == pytest.approx(0.0, abs=1e-5)


def test_academic_regulation_department_consistency(
    db: Session, fixture_graph: dict[str, object]
) -> None:
    u1, u2 = fixture_graph["u1"], fixture_graph["u2"]
    p1a, p1b = fixture_graph["p1a"], fixture_graph["p1b"]
    d1_p1a = fixture_graph["d1_p1a"]
    d1_p1b = fixture_graph["d1_p1b"]
    d1_shared = fixture_graph["d1_shared"]
    d2_p2a = fixture_graph["d2_p2a"]
    reg1 = fixture_graph["reg1"]

    # Cross-university department rejected by composite FK / trigger
    with pytest.raises((IntegrityError, DBAPIError)), db.begin_nested():
        db.add(
            AcademicRegulation(
                university_id=u1.id,
                programme_id=p1a.id,
                department_id=d2_p2a.id,
                name="Bad Univ Reg",
                effective_from_year=2025,
            )
        )
        db.flush()

    # Same university but DIFFERENT programme department rejected by DB trigger
    with pytest.raises(DBAPIError, match="different programme"), db.begin_nested():
        db.add(
            AcademicRegulation(
                university_id=u1.id,
                programme_id=p1a.id,
                department_id=d1_p1b.id,
                name="Bad Prog Reg",
                effective_from_year=2025,
            )
        )
        db.flush()

    # Shared department (programme_id IS NULL) in same university allowed
    db.add(
        AcademicRegulation(
            university_id=u1.id,
            programme_id=p1a.id,
            department_id=d1_shared.id,
            name="Shared Dept Reg",
            effective_from_year=2025,
        )
    )
    db.flush()

    # Reassigning a referenced department to another programme must fail trigger
    with pytest.raises(DBAPIError, match="referenced by academic_regulations"), db.begin_nested():
        d1_p1a.programme_id = p1b.id
        db.flush()
    db.expire(d1_p1a)

    # Transactional validator raises typed AppError for cross-university/programme
    with pytest.raises(AppError) as exc_info:
        validate_academic_regulation_hierarchy(
            db, university_id=u1.id, programme_id=p1a.id, department_id=d1_p1b.id
        )
    assert exc_info.value.code == "HIERARCHY_DEPARTMENT_PROGRAMME_MISMATCH"
    assert reg1.university_id != u2.id


def test_user_academic_profile_composite_fk_integrity(
    db: Session, fixture_graph: dict[str, object]
) -> None:
    user = fixture_graph["user"]
    u1, p1a, reg1, sv2, sem2 = (
        fixture_graph["u1"],
        fixture_graph["p1a"],
        fixture_graph["reg1"],
        fixture_graph["sv2"],
        fixture_graph["sem2"],
    )

    with pytest.raises(IntegrityError), db.begin_nested():
        db.add(
            UserAcademicProfile(
                user_id=user.id,
                university_id=u1.id,
                programme_id=p1a.id,
                academic_regulation_id=reg1.id,
                syllabus_version_id=sv2.id,
                current_semester_id=sem2.id,
            )
        )
        db.flush()

    with pytest.raises(AppError) as exc_info:
        validate_user_academic_profile_chain(
            db,
            university_id=u1.id,
            programme_id=p1a.id,
            department_id=None,
            academic_regulation_id=reg1.id,
            syllabus_version_id=sv2.id,
            current_semester_id=sem2.id,
        )
    assert exc_info.value.code == "HIERARCHY_SYLLABUS_VERSION_MISMATCH"


def test_topic_subtopic_composite_fk_on_all_children(
    db: Session, fixture_graph: dict[str, object]
) -> None:
    user, sv1, t1, st2, res1 = (
        fixture_graph["user"],
        fixture_graph["sv1"],
        fixture_graph["t1"],
        fixture_graph["st2"],  # belongs to t2, NOT t1
        fixture_graph["res1"],
    )

    with pytest.raises(AppError) as exc_info:
        validate_topic_subtopic_pair(db, topic_id=t1.id, subtopic_id=st2.id)
    assert exc_info.value.code == "HIERARCHY_SUBTOPIC_MISMATCH"

    with pytest.raises(IntegrityError), db.begin_nested():
        db.add(
            ResourceTopic(
                resource_id=res1.id,
                topic_id=t1.id,
                subtopic_id=st2.id,
                relevance_score=Decimal("0.800"),
                mapping_origin="semantic_match",
            )
        )
        db.flush()

    with pytest.raises(IntegrityError), db.begin_nested():
        db.add(
            UserProgress(
                user_id=user.id,
                syllabus_version_id=sv1.id,
                topic_id=t1.id,
                subtopic_id=st2.id,
                status="in_progress",
                completion_percent=50,
            )
        )
        db.flush()

    plan = StudyPlan(
        user_id=user.id,
        syllabus_version_id=sv1.id,
        title="Exam Prep",
        daily_study_hours=Decimal("2.50"),
        start_date=date(2026, 12, 29),
        target_completion_date=date(2027, 1, 20),
    )
    db.add(plan)
    db.flush()

    with pytest.raises(IntegrityError), db.begin_nested():
        db.add(
            StudyPlanTask(
                study_plan_id=plan.id,
                topic_id=t1.id,
                subtopic_id=st2.id,
                scheduled_date=date(2026, 12, 30),
                week_number=1,
                estimated_minutes=60,
            )
        )
        db.flush()

    with pytest.raises(IntegrityError), db.begin_nested():
        db.add(
            CoverageEvidence(
                topic_id=t1.id,
                subtopic_id=st2.id,
                resource_id=res1.id,
                evidence_tier="tier3_title_metadata_only",
                ai_coverage_status="unknown_not_verified",
                coverage_reason_code="title_only_insufficient",
                ai_confidence_score=Decimal("0.200"),
                explanation="Title only.",
                analysis_model="gemini-2.5-flash",
                prompt_version="v1",
                evidence_hash="e" * 64,
            )
        )
        db.flush()


def test_circular_fks_uploads_versions_runs(db: Session, fixture_graph: dict[str, object]) -> None:
    user = fixture_graph["user"]
    upload = SyllabusUpload(
        user_id=user.id,
        object_storage_key=f"uploads/{uuid.uuid4().hex}.pdf",
        original_filename="syllabus.pdf",
        declared_mime_type="application/pdf",
        file_size_bytes=1024,
        status="uploaded",
    )
    db.add(upload)
    db.flush()

    run = SyllabusExtractionRun(
        syllabus_upload_id=upload.id,
        run_number=1,
        extractor_version="1.0",
        status="succeeded",
    )
    db.add(run)
    db.flush()

    sv = SyllabusVersion(
        owner_user_id=user.id,
        visibility="private_user",
        version_label="custom-v1",
        source_upload_id=upload.id,
        approval_status="draft",
    )
    db.add(sv)
    db.flush()

    upload.latest_run_id = run.id
    upload.target_syllabus_version_id = sv.id
    db.flush()
    assert sv.source_upload_id == upload.id
    assert upload.latest_run_id == run.id


def test_coverage_evidence_check_constraints(db: Session, fixture_graph: dict[str, object]) -> None:
    t1, res1, admin = fixture_graph["t1"], fixture_graph["res1"], fixture_graph["admin"]

    def _make(**overrides: object) -> CoverageEvidence:
        base: dict[str, object] = {
            "topic_id": t1.id,
            "resource_id": res1.id,
            "evidence_tier": "tier3_title_metadata_only",
            "ai_coverage_status": "unknown_not_verified",
            "coverage_reason_code": "title_only_insufficient",
            "ai_confidence_score": Decimal("0.300"),
            "explanation": "Insufficient evidence.",
            "analysis_model": "gemini-2.5-flash",
            "prompt_version": "v1",
            "evidence_hash": uuid.uuid4().hex * 2,
        }
        base.update(overrides)
        return CoverageEvidence(**base)

    weak_tiers = ("tier2_chapters_description", "tier3_title_metadata_only", "none_insufficient")
    for bad_tier in weak_tiers:
        with pytest.raises(IntegrityError), db.begin_nested():
            db.add(_make(evidence_tier=bad_tier, ai_coverage_status="fully_covered"))
            db.flush()

        with pytest.raises(IntegrityError), db.begin_nested():
            db.add(_make(evidence_tier=bad_tier, ai_coverage_status="missing"))
            db.flush()

    # official_syllabus_toc proves syllabus membership, NOT resource absence.
    with pytest.raises(IntegrityError), db.begin_nested():
        db.add(_make(evidence_tier="official_syllabus_toc", ai_coverage_status="missing"))
        db.flush()

    for bad_tier in ("tier3_title_metadata_only", "none_insufficient"):
        with pytest.raises(IntegrityError), db.begin_nested():
            db.add(_make(evidence_tier=bad_tier, ai_coverage_status="partially_covered"))
            db.flush()

    with pytest.raises(IntegrityError), db.begin_nested():
        db.add(
            _make(
                human_verification_status="corrected",
                human_corrected_status=None,
                human_verified_by=admin.id,
                human_verified_at=datetime.now(UTC),
            )
        )
        db.flush()

    with pytest.raises(IntegrityError), db.begin_nested():
        db.add(_make(human_verification_status="unverified", human_verified_at=datetime.now(UTC)))
        db.flush()

    with pytest.raises(IntegrityError), db.begin_nested():
        db.add(
            _make(
                human_verification_status="disputed",
                human_verified_by=admin.id,
                human_verified_at=datetime.now(UTC),
                human_correction_note="   ",
            )
        )
        db.flush()

    # Valid unknown_not_verified row on title-only evidence passes
    db.add(_make())
    db.flush()


def test_coverage_evidence_immutability_and_three_plane_isolation(
    db: Session, fixture_graph: dict[str, object]
) -> None:
    user, admin, sv1, t1, res1 = (
        fixture_graph["user"],
        fixture_graph["admin"],
        fixture_graph["sv1"],
        fixture_graph["t1"],
        fixture_graph["res1"],
    )

    ev1 = CoverageEvidence(
        topic_id=t1.id,
        resource_id=res1.id,
        evidence_tier="tier1_transcript_verified",
        ai_coverage_status="partially_covered",
        coverage_reason_code="transcript_partial_match",
        ai_confidence_score=Decimal("0.640"),
        explanation="Covers basic definitions only.",
        analysis_model="gemini-2.5-flash",
        prompt_version="v1",
        evidence_hash="1" * 64,
    )
    db.add(ev1)
    db.flush()

    # Modifying immutable AI column blocked by DB trigger
    with pytest.raises(DBAPIError, match="immutable"), db.begin_nested():
        ev1.ai_coverage_status = "fully_covered"
        db.flush()
    db.expire(ev1)

    # Direct DELETE blocked by DB trigger
    with pytest.raises(DBAPIError, match="cannot be deleted"), db.begin_nested():
        db.delete(ev1)
        db.flush()
    db.expire(ev1)

    # No-op human correction rejected by service helper
    with pytest.raises(AppError) as exc_info:
        apply_human_verification(
            ev1,
            reviewer_id=admin.id,
            human_status="corrected",
            corrected_status="partially_covered",
        )
    assert exc_info.value.code == "NOOP_CORRECTION"

    # Valid human verification preserves AI columns
    apply_human_verification(
        ev1,
        reviewer_id=admin.id,
        human_status="corrected",
        corrected_status="fully_covered",
        note="Verified full lecture transcript manually.",
    )
    db.flush()
    assert ev1.ai_coverage_status == "partially_covered"
    assert ev1.ai_confidence_score == Decimal("0.640")
    assert ev1.human_verification_status == "corrected"
    assert ev1.human_corrected_status == "fully_covered"
    assert ev1.effective_coverage_status == "fully_covered"

    # Duplicate is_current row rejected by partial unique index
    with pytest.raises(IntegrityError), db.begin_nested():
        db.add(
            CoverageEvidence(
                topic_id=t1.id,
                resource_id=res1.id,
                evidence_tier="tier1_transcript_verified",
                ai_coverage_status="fully_covered",
                coverage_reason_code="transcript_full_match",
                ai_confidence_score=Decimal("0.910"),
                explanation="Reanalysis.",
                analysis_model="gemini-2.5-flash",
                prompt_version="v2",
                evidence_hash="2" * 64,
            )
        )
        db.flush()

    # Proper supersession succeeds; reactivation and re-pointing blocked by trigger
    ev1.is_current = False
    db.flush()
    ev2 = CoverageEvidence(
        topic_id=t1.id,
        resource_id=res1.id,
        evidence_tier="tier1_transcript_verified",
        ai_coverage_status="fully_covered",
        coverage_reason_code="transcript_full_match",
        ai_confidence_score=Decimal("0.910"),
        explanation="Reanalysis with updated transcript.",
        analysis_model="gemini-2.5-flash",
        prompt_version="v2",
        evidence_hash="2" * 64,
    )
    db.add(ev2)
    db.flush()
    ev1.superseded_by_id = ev2.id
    db.flush()

    with pytest.raises(DBAPIError, match="cannot be reactivated"), db.begin_nested():
        ev1.is_current = True
        db.flush()
    db.expire(ev1)

    with pytest.raises(DBAPIError, match="cannot be changed once set"), db.begin_nested():
        ev1.superseded_by_id = uuid.uuid4()
        db.flush()
    db.expire(ev1)

    # Plane 3: Student progress strictly decoupled + completed requires 100%
    with pytest.raises(IntegrityError), db.begin_nested():
        db.add(
            UserProgress(
                user_id=user.id,
                syllabus_version_id=sv1.id,
                topic_id=t1.id,
                status="completed",
                completion_percent=50,
            )
        )
        db.flush()

    prog = UserProgress(
        user_id=user.id,
        syllabus_version_id=sv1.id,
        topic_id=t1.id,
        status="completed",
        completion_percent=100,
    )
    db.add(prog)
    db.flush()
    assert ev2.ai_coverage_status == "fully_covered"
    assert ev2.human_verification_status == "unverified"
    assert prog.status == "completed"


def test_admin_activity_logs_append_only(db: Session, fixture_graph: dict[str, object]) -> None:
    admin = fixture_graph["admin"]
    log = AdminActivityLog(
        actor_user_id=admin.id,
        action="university.create",
        entity_type="university",
        entity_id=fixture_graph["u1"].id,
        after_snapshot_json={"name": "University One"},
    )
    db.add(log)
    db.flush()

    with pytest.raises(DBAPIError, match="append-only"), db.begin_nested():
        log.action = "tampered"
        db.flush()
    db.expire(log)

    with pytest.raises(DBAPIError, match="append-only"), db.begin_nested():
        db.delete(log)
        db.flush()


def test_null_safe_expression_unique_indexes(db: Session, fixture_graph: dict[str, object]) -> None:
    user, u1, t1, res1, sv1 = (
        fixture_graph["user"],
        fixture_graph["u1"],
        fixture_graph["t1"],
        fixture_graph["res1"],
        fixture_graph["sv1"],
    )

    with pytest.raises(IntegrityError), db.begin_nested():
        db.add(User(email=user.email.upper(), password_hash="hash", full_name="Duplicate Email"))
        db.flush()

    with pytest.raises(IntegrityError), db.begin_nested():
        db.add(Department(university_id=u1.id, programme_id=None, name="AS Dup", code="as"))
        db.flush()

    db.add(Bookmark(user_id=user.id, resource_id=res1.id, topic_id=None))
    db.flush()
    with pytest.raises(IntegrityError), db.begin_nested():
        db.add(Bookmark(user_id=user.id, resource_id=res1.id, topic_id=None))
        db.flush()

    db.add(
        ResourceTopic(
            resource_id=res1.id,
            topic_id=t1.id,
            subtopic_id=None,
            relevance_score=Decimal("0.500"),
            mapping_origin="semantic_match",
        )
    )
    db.flush()
    with pytest.raises(IntegrityError), db.begin_nested():
        db.add(
            ResourceTopic(
                resource_id=res1.id,
                topic_id=t1.id,
                subtopic_id=None,
                relevance_score=Decimal("0.600"),
                mapping_origin="ai_discovery",
            )
        )
        db.flush()

    db.add(
        UserProgress(
            user_id=user.id,
            syllabus_version_id=sv1.id,
            topic_id=t1.id,
            subtopic_id=None,
            status="in_progress",
            completion_percent=20,
        )
    )
    db.flush()
    with pytest.raises(IntegrityError), db.begin_nested():
        db.add(
            UserProgress(
                user_id=user.id,
                syllabus_version_id=sv1.id,
                topic_id=t1.id,
                subtopic_id=None,
                status="in_progress",
                completion_percent=40,
            )
        )
        db.flush()
