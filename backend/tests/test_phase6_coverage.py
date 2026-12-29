"""Phase 6 tests: transcripts, 768d embeddings, evidence-based coverage, and independence."""

import math
import uuid
from collections.abc import Generator
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.config import get_settings
from app.core.exceptions import AppError
from app.core.rate_limit import rate_limiter
from app.core.security import create_access_token, hash_password
from app.database import engine, get_db
from app.main import create_app
from app.models.academic import (
    AcademicRegulation,
    Programme,
    Semester,
    Subject,
    SyllabusVersion,
    Topic,
    Unit,
    University,
)
from app.models.admin import AdminActivityLog
from app.models.coverage import CoverageEvidence
from app.models.embedding import ContentEmbedding
from app.models.ops import ApiQuotaUsage, BackgroundJob
from app.models.planner import UserProgress
from app.models.resource import Resource, ResourceTopic
from app.models.user import User
from app.schemas.coverage import CoverageLLMVerdict
from app.services import quota_service, transcript_service
from app.services.ai import coverage_analysis_service, embedding_service
from app.workers import handlers as worker_handlers

ALLOWED_ORIGIN = "http://localhost:5173"
DIMS = 768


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
def client(db: Session, monkeypatch: pytest.MonkeyPatch) -> Generator[TestClient, None, None]:
    rate_limiter.reset()
    monkeypatch.setattr(get_settings(), "rate_limit_enabled", False)
    app = create_app()

    def _override_db() -> Generator[Session, None, None]:
        yield db

    app.dependency_overrides[get_db] = _override_db
    with TestClient(app) as tc:
        yield tc
    app.dependency_overrides.clear()


def _make_user(db: Session, role: str = "student") -> tuple[User, dict[str, str]]:
    user = User(
        email=f"{role}-{uuid.uuid4().hex[:8]}@example.edu",
        full_name=f"Test {role.title()}",
        password_hash=hash_password("Str0ng!Pass#2026"),
        role=role,
        is_active=True,
    )
    db.add(user)
    db.flush()
    token, _jti = create_access_token(user_id=user.id, role=user.role, session_id=uuid.uuid4())
    return user, {"Authorization": f"Bearer {token}", "Origin": ALLOWED_ORIGIN}


def _seed_academic_tree(db: Session) -> dict[str, object]:
    suffix = uuid.uuid4().hex[:6]
    univ = University(name=f"Test Univ {suffix}", slug=f"test-univ-{suffix}")
    db.add(univ)
    db.flush()
    prog = Programme(
        university_id=univ.id, name="B.Tech", code=f"BT{suffix}", degree_level="undergraduate"
    )
    db.add(prog)
    db.flush()
    reg = AcademicRegulation(
        university_id=univ.id, programme_id=prog.id, name="Reg 2024", effective_from_year=2024
    )
    db.add(reg)
    db.flush()
    sv = SyllabusVersion(
        academic_regulation_id=reg.id,
        version_label="v1",
        visibility="public_official",
        approval_status="approved",
    )
    db.add(sv)
    db.flush()
    sem = Semester(syllabus_version_id=sv.id, semester_number=3, label="Semester 3")
    db.add(sem)
    db.flush()
    subj = Subject(semester_id=sem.id, code=f"CS{suffix}", title="Database Systems", credits=4)
    db.add(subj)
    db.flush()
    unit = Unit(subject_id=subj.id, unit_number=1, title="Relational Design")
    db.add(unit)
    db.flush()
    t1 = Topic(
        unit_id=unit.id,
        title="Database Normalization",
        canonical_title="database normalization",
        description="1NF, 2NF, 3NF, and BCNF decomposition.",
        keywords_json=["normalization", "1nf", "2nf", "3nf", "bcnf"],
        display_order=1,
    )
    t2 = Topic(
        unit_id=unit.id,
        title="B-Tree Indexing",
        canonical_title="b-tree indexing",
        description="Balanced multi-way search tree indexing in storage engines.",
        keywords_json=["btree", "indexing", "storage"],
        display_order=2,
    )
    db.add_all([t1, t2])
    db.flush()
    return {"sv": sv, "subject": subj, "unit": unit, "topic1": t1, "topic2": t2}


def _make_resource(
    db: Session,
    *,
    title: str = "DBMS Lecture",
    description: str | None = None,
    metadata_json: dict | None = None,
) -> Resource:
    uid = uuid.uuid4().hex[:8]
    res = Resource(
        resource_type="youtube_video",
        title=title,
        description=description,
        url=f"https://www.youtube.com/watch?v={uid}",
        canonical_url=f"https://www.youtube.com/watch?v={uid}",
        external_provider="youtube",
        external_id=uid,
        language="en",
        cost_type="free",
        legal_link_type="official_free",
        metadata_json=metadata_json,
        metadata_source="youtube_api",
    )
    db.add(res)
    db.flush()
    return res


def _deterministic_embed_fn(texts: list[str], task_type: str, dims: int, model: str):
    """Deterministic unit-ish vectors encoding topic keywords (test-only helper)."""
    vecs: list[list[float]] = []
    for txt in texts:
        low = txt.lower()
        v = [0.001] * dims
        if "normaliz" in low or "bcnf" in low or "3nf" in low:
            v[0] = 5.0
        if "btree" in low or "b-tree" in low or "index" in low:
            v[1] = 5.0
        if "transaction" in low or "acid" in low:
            v[2] = 5.0
        # Slight task-space marker so tests never confuse profiles
        if task_type == "RETRIEVAL_DOCUMENT":
            v[3] = 0.5
        vecs.append(v)
    return vecs


def test_transcript_parsing_provenance_dedup_and_rbac(
    client: TestClient, db: Session
) -> None:
    _student, student_h = _make_user(db, "student")
    _contrib, contrib_h = _make_user(db, "contributor")

    desc = (
        "Complete lecture series\n"
        "00:00 Introduction\n"
        "05:30 First and Second Normal Form\n"
        "18:00 BCNF Decomposition\n"
    )
    res = _make_resource(db, title="Normalization Deep Dive", description=desc)

    # Parse VTT and SRT helpers directly
    vtt = (
        "WEBVTT\n\n"
        "00:00:00.000 --> 00:00:45.000\n"
        "<b>Welcome</b> to database normalization.\n\n"
        "00:00:45.000 --> 00:02:10.000\n"
        "Let us cover 1NF, 2NF, 3NF, and BCNF.\n"
    )
    parsed_vtt = transcript_service.parse_vtt_or_srt(vtt)
    assert len(parsed_vtt) == 2
    assert parsed_vtt[0]["start_sec"] == 0
    assert parsed_vtt[0]["end_sec"] == 45
    assert "<b>" not in parsed_vtt[0]["text"]

    chunks = transcript_service.chunk_transcript_segments(parsed_vtt, max_chars=60)
    assert len(chunks) >= 2
    assert all(c["end_sec"] >= c["start_sec"] for c in chunks)

    # Student blocked from claiming creator_oauth_caption
    denied = client.post(
        f"/api/v1/resources/{res.id}/transcripts",
        json={
            "source_type": "creator_oauth_caption",
            "format": "vtt",
            "language": "en",
            "content": vtt,
        },
        headers=student_h,
    )
    assert denied.status_code == 403

    # open_licensed_transcript requires license_note
    missing_lic = client.post(
        f"/api/v1/resources/{res.id}/transcripts",
        json={
            "source_type": "open_licensed_transcript",
            "format": "vtt",
            "language": "en",
            "content": vtt,
        },
        headers=contrib_h,
    )
    assert missing_lic.status_code == 400
    assert missing_lic.json()["error"]["code"] == "LICENSE_NOTE_REQUIRED"

    # Student allowed to submit user_provided (always starts unverified)
    sub1 = client.post(
        f"/api/v1/resources/{res.id}/transcripts",
        json={
            "source_type": "user_provided",
            "format": "vtt",
            "language": "en",
            "content": vtt,
        },
        headers=student_h,
    )
    assert sub1.status_code == 201, sub1.text
    tx1 = sub1.json()
    assert tx1["verification_status"] == "unverified"
    assert tx1["segment_count"] == 2
    assert tx1["sha256_hash"] is not None

    # Deduplicated repeat returns same transcript id
    sub2 = client.post(
        f"/api/v1/resources/{res.id}/transcripts",
        json={
            "source_type": "user_provided",
            "format": "vtt",
            "language": "en",
            "content": vtt,
        },
        headers=student_h,
    )
    assert sub2.status_code == 201
    assert sub2.json()["id"] == tx1["id"]

    # Student cannot verify transcript
    verify_denied = client.post(
        f"/api/v1/transcripts/{tx1['id']}/verify",
        json={"verification_status": "verified"},
        headers=student_h,
    )
    assert verify_denied.status_code == 403

    # Contributor verifies transcript -> upgrades tier1_unverified -> tier1_verified
    verify_ok = client.post(
        f"/api/v1/transcripts/{tx1['id']}/verify",
        json={"verification_status": "verified", "license_note": "Verified caption"},
        headers=contrib_h,
    )
    assert verify_ok.status_code == 200
    assert verify_ok.json()["verification_status"] == "verified"

    # Description chapter extraction produces Tier-2 chapters
    chap = client.post(
        f"/api/v1/resources/{res.id}/transcripts/from-description",
        headers=student_h,
    )
    assert chap.status_code == 201, chap.text
    assert chap.json()["source_type"] == "description_chapters_only"
    assert chap.json()["segment_count"] == 3


def test_embeddings_normalization_isolation_quota_and_pgvector_search(
    db: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(get_settings(), "gemini_api_key", "")
    with pytest.raises(AppError) as no_key_exc:
        embedding_service.embed_texts(db, texts=["hello"], task_type="SEMANTIC_SIMILARITY")
    assert no_key_exc.value.code == "GEMINI_NOT_CONFIGURED"

    # L2 normalization rejects wrong dims & zero-norm vectors
    with pytest.raises(AppError) as dim_exc:
        embedding_service.l2_normalize([1.0, 2.0], expected_dims=DIMS)
    assert dim_exc.value.code == "EMBEDDING_DIMENSION_MISMATCH"

    with pytest.raises(AppError) as zero_exc:
        embedding_service.l2_normalize([0.0] * DIMS, expected_dims=DIMS)
    assert zero_exc.value.code == "EMBEDDING_ZERO_NORM"

    normed = embedding_service.l2_normalize([3.0, 4.0] + [0.0] * (DIMS - 2), expected_dims=DIMS)
    assert math.isclose(math.sqrt(sum(x * x for x in normed)), 1.0, rel_tol=1e-6)

    # Isolate today's gemini_embed quota row inside rolled-back transaction
    today = quota_service.today_pt()
    db.query(ApiQuotaUsage).filter(
        ApiQuotaUsage.provider == "gemini_embed",
        ApiQuotaUsage.usage_date == today,
    ).delete(synchronize_session=False)
    db.flush()

    tree = _seed_academic_tree(db)
    t1: Topic = tree["topic1"]  # type: ignore[assignment]
    t2: Topic = tree["topic2"]  # type: ignore[assignment]
    res = _make_resource(db, title="Normalization & BCNF Lecture")
    db.add(
        ResourceTopic(
            resource_id=res.id,
            topic_id=t1.id,
            relevance_score=Decimal("0.900"),
            mapping_origin="semantic_match",
        )
    )
    db.flush()

    # Embed into BOTH isolated task spaces using deterministic test embed_fn
    summary = embedding_service.embed_subject_entities(
        db, subject_id=tree["subject"].id, embed_fn=_deterministic_embed_fn  # type: ignore[union-attr]
    )
    assert summary["semantic_similarity_embedded"] >= 3
    assert summary["retrieval_document_embedded"] >= 3

    sim_profile = embedding_service.get_active_profile(db, task_type="SEMANTIC_SIMILARITY")
    doc_profile = embedding_service.get_active_profile(db, task_type="RETRIEVAL_DOCUMENT")
    assert sim_profile.id != doc_profile.id

    # Verify DB rows exist separately per profile and content-hash dedup skips re-embed
    count_sim = (
        db.query(ContentEmbedding)
        .filter_by(embedding_profile_id=sim_profile.id)
        .count()
    )
    count_doc = (
        db.query(ContentEmbedding)
        .filter_by(embedding_profile_id=doc_profile.id)
        .count()
    )
    assert count_sim >= 3
    assert count_doc >= 3

    second = embedding_service.embed_subject_entities(
        db, subject_id=tree["subject"].id, embed_fn=_deterministic_embed_fn  # type: ignore[union-attr]
    )
    assert second["semantic_similarity_embedded"] == 0
    assert second["retrieval_document_embedded"] == 0

    # pgvector cosine search scoped to SEMANTIC_SIMILARITY returns normalization first
    q_vec = _deterministic_embed_fn(
        ["bcnf normalization"], "SEMANTIC_SIMILARITY", DIMS, "gemini-embedding-001"
    )[0]
    hits = embedding_service.find_similar_embeddings(
        db,
        query_vector=q_vec,
        task_type="SEMANTIC_SIMILARITY",
        entity_types=["topic"],
        limit=2,
    )
    assert len(hits) == 2
    assert hits[0]["entity_id"] == t1.id
    assert hits[0]["cosine_similarity"] > hits[1]["cosine_similarity"]
    assert hits[1]["entity_id"] == t2.id

    # Ensure gemini_embed quota row was incremented
    quota_row = db.execute(
        text(
            "SELECT units_used FROM api_quota_usage "
            "WHERE provider = 'gemini_embed' AND usage_date = :d"
        ),
        {"d": today},
    ).scalar_one()
    assert quota_row >= 1


def test_evidence_ladder_all_four_states_and_unknown_distinct_from_missing(
    db: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    actor, _ = _make_user(db, "admin")
    tree = _seed_academic_tree(db)
    t1: Topic = tree["topic1"]  # type: ignore[assignment]
    t2: Topic = tree["topic2"]  # type: ignore[assignment]

    # 1. Title-only resource -> ALWAYS unknown_not_verified (NEVER missing!)
    r_title_only = _make_resource(db, title="Database Normalization Complete Course")
    ev_title = coverage_analysis_service.analyze_topic_resource(
        db, topic_id=t1.id, resource_id=r_title_only.id
    )
    assert ev_title.evidence_tier == "tier3_title_metadata_only"
    assert ev_title.ai_coverage_status == "unknown_not_verified"
    assert ev_title.coverage_reason_code == "TITLE_ONLY_INSUFFICIENT"

    # 2. Explicit none_available transcript -> none_insufficient -> unknown_not_verified
    r_none = _make_resource(db, title="No Captions Video")
    transcript_service.submit_transcript(
        db,
        resource_id=r_none.id,
        actor=actor,
        source_type="none_available",
        fmt="plain",
        language="en",
        content="N/A",
    )
    ev_none = coverage_analysis_service.analyze_topic_resource(
        db, topic_id=t1.id, resource_id=r_none.id
    )
    assert ev_none.evidence_tier == "none_insufficient"
    assert ev_none.ai_coverage_status == "unknown_not_verified"

    # 3. Description chapters (Tier 2) -> partially_covered (NEVER fully_covered)
    r_chap = _make_resource(
        db,
        title="DBMS Series",
        description="00:00 Overview\n04:00 Database Normalization 1NF 2NF 3NF\n15:00 Joins\n",
    )
    transcript_service.extract_chapters_from_resource_description(
        db, resource_id=r_chap.id, actor=actor
    )
    ev_chap = coverage_analysis_service.analyze_topic_resource(
        db, topic_id=t1.id, resource_id=r_chap.id
    )
    assert ev_chap.evidence_tier == "tier2_chapters_description"
    assert ev_chap.ai_coverage_status == "partially_covered"
    assert ev_chap.timestamp_start_sec == 240

    # 4. Tier 1 verified transcript -> fully_covered (t1) AND missing (t2) with verbatim excerpt
    r_tx = _make_resource(db, title="Normalization Verified Lecture")
    tx = transcript_service.submit_transcript(
        db,
        resource_id=r_tx.id,
        actor=actor,
        source_type="open_licensed_transcript",
        fmt="vtt",
        language="en",
        content=(
            "WEBVTT\n\n"
            "00:01:00.000 --> 00:05:00.000\n"
            "We explain Database Normalization including 1NF, 2NF, 3NF, and BCNF proofs.\n"
        ),
        license_note="CC BY 4.0",
    )
    transcript_service.verify_transcript(db, transcript_id=tx.id, verification_status="verified")

    # 4a. When Gemini key missing, does NOT fabricate coverage
    monkeypatch.setattr(get_settings(), "gemini_api_key", "")
    ev_no_llm = coverage_analysis_service.analyze_topic_resource(
        db, topic_id=t1.id, resource_id=r_tx.id
    )
    assert ev_no_llm.evidence_tier == "tier1_transcript_verified"
    assert ev_no_llm.ai_coverage_status == "unknown_not_verified"
    assert ev_no_llm.coverage_reason_code == "AI_VERIFIER_NOT_CONFIGURED"

    # 4b. With injected analyzer returning fully_covered + hallucinated excerpt -> clamped to real!
    def _full_analyzer(title, desc, tier, chunks):
        return (
            CoverageLLMVerdict(
                ai_coverage_status="fully_covered",
                ai_confidence_score=0.92,
                coverage_reason_code="TRANSCRIPT_FULL_MATCH",
                explanation="Transcript explains 1NF through BCNF with proofs.",
                matched_chunk_index=0,
                cited_excerpt="FABRICATED TEXT NOT IN TRANSCRIPT",
            ),
            "test-analyzer-v1",
        )

    ev_full = coverage_analysis_service.analyze_topic_resource(
        db,
        topic_id=t1.id,
        resource_id=r_tx.id,
        force=True,
        llm_analyzer=_full_analyzer,
    )
    assert ev_full.ai_coverage_status == "fully_covered"
    assert ev_full.evidence_tier == "tier1_transcript_verified"
    assert ev_full.timestamp_start_sec == 60
    assert "FABRICATED" not in (ev_full.transcript_excerpt or "")
    assert "BCNF proofs" in (ev_full.transcript_excerpt or "")

    # 4c. Absent topic inside inspectable full transcript -> missing (distinct from unknown!)
    def _missing_analyzer(title, desc, tier, chunks):
        return (
            CoverageLLMVerdict(
                ai_coverage_status="missing",
                ai_confidence_score=0.88,
                coverage_reason_code="ABSENT_FROM_TRANSCRIPT",
                explanation=(
                    "Inspectable transcript covers normalization only, not B-Tree indexing."
                ),
                matched_chunk_index=0,
            ),
            "test-analyzer-v1",
        )

    ev_missing = coverage_analysis_service.analyze_topic_resource(
        db,
        topic_id=t2.id,
        resource_id=r_tx.id,
        llm_analyzer=_missing_analyzer,
    )
    assert ev_missing.ai_coverage_status == "missing"

    # Verify DB trigger still protects immutable AI verdict
    with pytest.raises(Exception), db.begin_nested():  # noqa: B017
        ev_full.ai_coverage_status = "missing"
        db.flush()


def test_supersession_human_verification_audit_and_student_progress_independence(
    client: TestClient, db: Session
) -> None:
    student, student_h = _make_user(db, "student")
    admin, admin_h = _make_user(db, "admin")
    tree = _seed_academic_tree(db)
    t1: Topic = tree["topic1"]  # type: ignore[assignment]
    sv: SyllabusVersion = tree["sv"]  # type: ignore[assignment]
    subj: Subject = tree["subject"]  # type: ignore[assignment]

    # Seed personal student progress row (MUST NEVER be modified by AI or human coverage)
    prog = UserProgress(
        user_id=student.id,
        syllabus_version_id=sv.id,
        topic_id=t1.id,
        status="completed",
        completion_percent=100,
        personal_notes="Mastered before exams!",
    )
    db.add(prog)
    db.flush()

    res = _make_resource(db, title="DBMS Normalization")
    db.add(
        ResourceTopic(
            resource_id=res.id,
            topic_id=t1.id,
            relevance_score=Decimal("0.850"),
            mapping_origin="ai_discovery",
        )
    )
    tx = transcript_service.submit_transcript(
        db,
        resource_id=res.id,
        actor=admin,
        source_type="creator_oauth_caption",
        fmt="plain",
        language="en",
        content="Full discussion of 1NF, 2NF, 3NF, and BCNF decomposition.",
    )
    assert tx.verification_status == "verified"

    ev1 = coverage_analysis_service.analyze_topic_resource(
        db,
        topic_id=t1.id,
        resource_id=res.id,
        llm_analyzer=lambda *_: (
            CoverageLLMVerdict(
                ai_coverage_status="partially_covered",
                ai_confidence_score=0.71,
                coverage_reason_code="PARTIAL_MATCH",
                explanation="Covers 1NF-3NF briefly.",
                matched_chunk_index=0,
            ),
            "test-v1",
        ),
    )

    # Student blocked from human verification
    denied = client.patch(
        f"/api/v1/coverage/{ev1.id}/verify",
        json={"human_verification_status": "confirmed"},
        headers=student_h,
    )
    assert denied.status_code == 403

    # Disputed requires non-empty note
    bad_dispute = client.patch(
        f"/api/v1/coverage/{ev1.id}/verify",
        json={"human_verification_status": "disputed", "human_correction_note": "   "},
        headers=admin_h,
    )
    assert bad_dispute.status_code == 400

    # Admin corrects human plane -> AI column MUST remain immutable
    ok_verify = client.patch(
        f"/api/v1/coverage/{ev1.id}/verify",
        json={
            "human_verification_status": "corrected",
            "human_corrected_status": "fully_covered",
            "human_correction_note": "Confirmed complete BCNF walkthrough.",
        },
        headers=admin_h,
    )
    assert ok_verify.status_code == 200, ok_verify.text
    body = ok_verify.json()
    assert body["ai_coverage_status"] == "partially_covered"
    assert body["human_verification_status"] == "corrected"
    assert body["human_corrected_status"] == "fully_covered"
    assert body["effective_coverage_status"] == "fully_covered"

    # Admin action recorded in append-only admin_activity_logs
    log_row = (
        db.query(AdminActivityLog)
        .filter_by(action="coverage.human_verify", entity_id=ev1.id)
        .first()
    )
    assert log_row is not None

    # Re-analyze supersedes ev1 -> new row gets pending_human_recheck=True, old row immutable
    ev2 = coverage_analysis_service.analyze_topic_resource(
        db,
        topic_id=t1.id,
        resource_id=res.id,
        force=True,
        llm_analyzer=lambda *_: (
            CoverageLLMVerdict(
                ai_coverage_status="fully_covered",
                ai_confidence_score=0.95,
                coverage_reason_code="FULL_MATCH",
                explanation="Re-analyzed with full BCNF coverage.",
                matched_chunk_index=0,
            ),
            "test-v2",
        ),
    )
    db.refresh(ev1)
    assert ev1.is_current is False
    assert ev1.superseded_by_id == ev2.id
    assert ev1.ai_coverage_status == "partially_covered"
    assert ev1.human_verification_status == "corrected"
    assert ev2.is_current is True
    assert ev2.pending_human_recheck is True
    assert ev2.human_verification_status == "unverified"

    # Check GET /subjects/{id}/coverage keeps all 3 planes distinct
    subj_resp = client.get(f"/api/v1/subjects/{subj.id}/coverage", headers=student_h)
    assert subj_resp.status_code == 200
    sdata = subj_resp.json()
    assert sdata["ai_coverage_counts"]["fully_covered"] == 1
    assert sdata["ai_coverage_counts"]["unknown_not_verified"] == 1  # topic2 untouched!
    assert sdata["student_progress_counts"]["completed"] == 1

    # Check GET /topics/{id}/coverage?include_history=true
    hist_resp = client.get(
        f"/api/v1/topics/{t1.id}/coverage?include_history=true", headers=student_h
    )
    assert hist_resp.status_code == 200
    assert len(hist_resp.json()["current_evidence"]) == 1
    assert len(hist_resp.json()["history_evidence"]) == 1

    # Student progress plane MUST be 100% untouched
    db.refresh(prog)
    assert prog.status == "completed"
    assert prog.completion_percent == 100
    assert prog.personal_notes == "Mastered before exams!"


def test_coverage_profiles_and_background_job_dispatch(client: TestClient, db: Session) -> None:
    student, student_h = _make_user(db, "student")
    tree = _seed_academic_tree(db)
    subj: Subject = tree["subject"]  # type: ignore[assignment]
    t1: Topic = tree["topic1"]  # type: ignore[assignment]
    res = _make_resource(db, title="Title Only Resource")
    db.add(
        ResourceTopic(
            resource_id=res.id,
            topic_id=t1.id,
            relevance_score=Decimal("0.750"),
            mapping_origin="ai_discovery",
        )
    )
    db.flush()

    # Public profiles endpoint lists seeded 768d normalized profiles
    prof_resp = client.get("/api/v1/coverage/profiles")
    assert prof_resp.status_code == 200
    profs = prof_resp.json()
    assert len(profs) >= 2
    assert {p["task_type"] for p in profs} >= {"RETRIEVAL_DOCUMENT", "SEMANTIC_SIMILARITY"}
    assert all(p["dimensions"] == 768 and p["is_l2_normalized"] for p in profs)

    # Student cannot enqueue subject-level embeddings
    emb_denied = client.post(f"/api/v1/embeddings/subjects/{subj.id}", headers=student_h)
    assert emb_denied.status_code == 403

    # Enqueue coverage analysis job (202 Accepted) and dispatch through worker handler
    job_resp = client.post(
        "/api/v1/coverage/analyze",
        json={"subject_id": str(subj.id)},
        headers=student_h,
    )
    assert job_resp.status_code == 202, job_resp.text
    job_id = uuid.UUID(job_resp.json()["id"])
    job = db.get(BackgroundJob, job_id)
    assert job is not None
    assert job.job_type == "analyze_coverage"
    assert job.requested_by_user_id == student.id

    ok, err = worker_handlers.dispatch_job(db, job)
    assert ok is True
    assert err is None

    created = db.query(CoverageEvidence).filter_by(topic_id=t1.id, resource_id=res.id).one()
    assert created.ai_coverage_status == "unknown_not_verified"
