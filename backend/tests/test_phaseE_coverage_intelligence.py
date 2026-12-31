"""Phase E tests: Phase C bridging, video transcripts, IDOR, contradictions, and retries."""

import uuid
from collections.abc import Generator
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.config import get_settings
from app.core.exceptions import AppError
from app.core.rate_limit import rate_limiter
from app.core.security import create_access_token, hash_password
from app.database import engine, get_db
from app.main import create_app
from app.models.academic import Semester, Subject, SyllabusVersion, Topic, Unit
from app.models.embedding import ContentEmbedding
from app.models.learning_path import TopicResourceRecommendation
from app.models.ops import BackgroundJob
from app.models.planner import StudyPlan, StudyPlanTask, UserProgress
from app.models.resource import Resource
from app.models.user import User
from app.schemas.coverage import CoverageLLMVerdict
from app.services import transcript_service
from app.services.ai import coverage_analysis_service, embedding_service
from app.workers import handlers as worker_handlers

ALLOWED_ORIGIN = "http://localhost:5173"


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
        email=f"pe-{role}-{uuid.uuid4().hex[:8]}@example.edu",
        full_name=f"PhaseE {role.title()}",
        password_hash=hash_password("Str0ng!Pass#2026"),
        role=role,
        is_active=True,
    )
    db.add(user)
    db.flush()
    token, _ = create_access_token(user_id=user.id, role=user.role, session_id=uuid.uuid4())
    return user, {"Authorization": f"Bearer {token}", "Origin": ALLOWED_ORIGIN}


def _make_private_syllabus(
    db: Session, owner: User
) -> tuple[SyllabusVersion, Subject, list[Topic]]:
    sv = SyllabusVersion(
        academic_regulation_id=None,
        owner_user_id=owner.id,
        visibility="private_user",
        version_label=f"PE-{uuid.uuid4().hex[:6]}",
        approval_status="draft",
    )
    db.add(sv)
    db.flush()
    sem = Semester(syllabus_version_id=sv.id, semester_number=4, label="Sem 4", display_order=4)
    db.add(sem)
    db.flush()
    subj = Subject(
        semester_id=sem.id,
        code=f"PE{uuid.uuid4().hex[:4].upper()}",
        title="Algorithms & Complexity",
        credits=Decimal("4.0"),
    )
    db.add(subj)
    db.flush()
    unit = Unit(subject_id=subj.id, unit_number=1, title="Core Algorithms")
    db.add(unit)
    db.flush()
    topics: list[Topic] = []
    for idx, title in enumerate(
        ["Dynamic Programming", "Greedy Algorithms", "Graph Shortest Paths", "NP-Completeness"]
    ):
        t = Topic(
            unit_id=unit.id,
            title=title,
            canonical_title=title.lower(),
            display_order=idx,
        )
        db.add(t)
        db.flush()
        topics.append(t)
    return sv, subj, topics


def _make_resource(db: Session, *, rtype: str = "youtube_video", title: str) -> Resource:
    tag = uuid.uuid4().hex[:8]
    r = Resource(
        resource_type=rtype,
        title=title,
        url=f"https://www.youtube.com/watch?v={tag}",
        canonical_url=f"https://www.youtube.com/watch?v={tag}",
        external_provider="youtube",
        external_id=tag,
        language="en",
        cost_type="free",
        legal_link_type="official_free",
        metadata_source="youtube_api",
    )
    db.add(r)
    db.flush()
    return r


def test_phaseC_recommendation_bridge_video_transcript_and_progress_isolation(
    client: TestClient, db: Session
) -> None:
    owner, owner_h = _make_user(db, "student")
    admin, admin_h = _make_user(db, "admin")
    sv, subj, topics = _make_private_syllabus(db, owner)
    t_dp, t_greedy, _t_graph, _t_np = topics

    playlist = _make_resource(db, rtype="youtube_playlist", title="Algorithms Master Playlist")
    video_dp = _make_resource(db, rtype="youtube_video", title="DP Memoization & Tabulation")
    video_alt = _make_resource(db, rtype="youtube_video", title="Unrelated Sorting Video")

    # Save Phase C recommendations (playlist + specific video IDs, NO ResourceTopic rows!)
    db.add(
        TopicResourceRecommendation(
            user_id=owner.id,
            syllabus_version_id=sv.id,
            subject_id=subj.id,
            topic_id=t_dp.id,
            preferred_language="en",
            role="primary",
            discovery_status="candidate_found_unverified",
            resource_id=playlist.id,
            video_resource_id=video_dp.id,
            timestamp_start_sec=90,
            match_score=Decimal("0.820"),
            match_reason="Phase C chapter match",
        )
    )
    db.add(
        TopicResourceRecommendation(
            user_id=owner.id,
            syllabus_version_id=sv.id,
            subject_id=subj.id,
            topic_id=t_dp.id,
            preferred_language="en",
            role="supplementary",
            discovery_status="candidate_found_unverified",
            resource_id=video_alt.id,
            match_score=Decimal("0.400"),
            match_reason="Alt video checked",
        )
    )
    db.add(
        TopicResourceRecommendation(
            user_id=owner.id,
            syllabus_version_id=sv.id,
            subject_id=subj.id,
            topic_id=t_greedy.id,
            preferred_language="en",
            role="primary",
            discovery_status="not_searched",
            resource_id=None,
        )
    )

    # Student progress & study plan task exist BEFORE coverage evaluation
    prog = UserProgress(
        user_id=owner.id,
        syllabus_version_id=sv.id,
        topic_id=t_dp.id,
        status="completed",
        completion_percent=100,
        personal_notes="Finished DP before AI audit.",
    )
    db.add(prog)
    db.flush()

    from datetime import date, timedelta

    plan = StudyPlan(
        user_id=owner.id,
        syllabus_version_id=sv.id,
        subject_id=subj.id,
        title="PE Plan",
        daily_study_hours=Decimal("2.00"),
        start_date=date.today(),
        target_completion_date=date.today() + timedelta(days=14),
        preferred_language="en",
    )
    db.add(plan)
    db.flush()
    task = StudyPlanTask(
        study_plan_id=plan.id,
        topic_id=t_dp.id,
        week_number=1,
        scheduled_date=date.today(),
        estimated_minutes=60,
        task_type="learn",
        is_completed=True,
        task_status="completed",
    )
    db.add(task)
    db.flush()

    # Attach compliant Tier-1 transcripts to BOTH video_dp and video_alt (NOT playlist!)
    tx_dp = transcript_service.submit_transcript(
        db,
        resource_id=video_dp.id,
        actor=admin,
        source_type="creator_oauth_caption",
        fmt="vtt",
        language="en",
        content=(
            "WEBVTT\n\n"
            "00:01:30.000 --> 00:05:00.000\n"
            "Dynamic Programming combines overlapping subproblems with memoization and tabulation."
        ),
    )
    assert tx_dp.verification_status == "verified"

    transcript_service.submit_transcript(
        db,
        resource_id=video_alt.id,
        actor=admin,
        source_type="creator_oauth_caption",
        fmt="plain",
        language="en",
        content="This entire video covers only bubble sort and selection sort basics.",
    )

    def _analyzer(topic_title: str, _desc: str | None, _tier: str, chunks: list[dict]):
        blob = " ".join(c["text"].lower() for c in chunks)
        if "dynamic programming" in topic_title.lower() and "memoization" in blob:
            return (
                CoverageLLMVerdict(
                    ai_coverage_status="fully_covered",
                    ai_confidence_score=0.93,
                    coverage_reason_code="DIRECT_TRANSCRIPT_MATCH",
                    explanation="Video directly teaches DP memoization and tabulation.",
                    matched_chunk_index=0,
                    cited_excerpt="memoization and tabulation",
                ),
                "test-gemini-e",
            )
        return (
            CoverageLLMVerdict(
                ai_coverage_status="missing",
                ai_confidence_score=0.88,
                coverage_reason_code="TOPIC_ABSENT_IN_TRANSCRIPT",
                explanation="Inspectable transcript covers sorting only, not dynamic programming.",
                matched_chunk_index=0,
            ),
            "test-gemini-e",
        )

    summary = coverage_analysis_service.analyze_batch(
        db, subject_id=subj.id, user=owner, llm_analyzer=_analyzer
    )
    assert summary["topics_scanned"] == 4
    assert summary["pairs_analyzed"] == 2

    # Check API response: video-level metadata, contradiction flag, discovery state, suppression
    resp = client.get(f"/api/v1/subjects/{subj.id}/coverage", headers=owner_h)
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["total_topics"] == 4
    assert body["evaluated_topics_count"] == 1
    assert body["unknown_share_percent"] == 75.0
    assert body["suppress_coverage_percentage"] is True  # 3/4 unknown >= 50%!

    dp_topic = next(t for t in body["units"][0]["topics"] if t["topic_id"] == str(t_dp.id))
    assert dp_topic["effective_status"] == "fully_covered"
    # Phase C discovery_status remains strictly separate from Phase E effective_status!
    assert dp_topic["discovery_status"] == "candidate_found_unverified"
    # One Tier-1 video says fully_covered, the other Tier-1 video says missing -> contradictory!
    assert dp_topic["has_contradictory_evidence"] is True

    pl_ev = next(
        e for e in dp_topic["evidence_items"] if e["video_resource_id"] == str(video_dp.id)
    )
    assert pl_ev["video_title"] == video_dp.title
    assert pl_ev["video_url"] == video_dp.url
    assert pl_ev["transcript_source_type"] == "creator_oauth_caption"
    assert pl_ev["transcript_verification_status"] == "verified"
    assert pl_ev["timestamp_start_sec"] == 90
    assert pl_ev["transcript_excerpt"] == "memoization and tabulation"

    # Supersession history endpoint returns immutable chain
    coverage_analysis_service.analyze_topic_resource(
        db,
        topic_id=t_dp.id,
        resource_id=playlist.id,
        video_resource_id=video_dp.id,
        force=True,
        llm_analyzer=lambda *_: (
            CoverageLLMVerdict(
                ai_coverage_status="partially_covered",
                ai_confidence_score=0.65,
                coverage_reason_code="RECHECK_PARTIAL",
                explanation="Rechecked and downgraded to partial.",
                matched_chunk_index=0,
            ),
            "test-gemini-e-v2",
        ),
    )
    hist = client.get(f"/api/v1/coverage/{pl_ev['id']}/history", headers=owner_h)
    assert hist.status_code == 200
    h_rows = hist.json()
    assert len(h_rows) == 2
    assert sum(1 for r in h_rows if r["is_current"]) == 1
    assert sum(1 for r in h_rows if r["superseded_by_id"] is not None) == 1

    # Admin can verify private evidence; student progress & planner task remain 100% untouched!
    admin_get = client.get(f"/api/v1/subjects/{subj.id}/coverage", headers=admin_h)
    assert admin_get.status_code == 200
    db.refresh(prog)
    db.refresh(task)
    assert prog.status == "completed"
    assert prog.completion_percent == 100
    assert prog.personal_notes == "Finished DP before AI audit."
    assert task.is_completed is True
    assert task.task_status == "completed"


def test_private_coverage_idor_and_cross_user_protection(client: TestClient, db: Session) -> None:
    owner, owner_h = _make_user(db, "student")
    stranger, stranger_h = _make_user(db, "student")
    contrib, contrib_h = _make_user(db, "contributor")
    admin, admin_h = _make_user(db, "admin")

    sv, subj, topics = _make_private_syllabus(db, owner)
    t1 = topics[0]
    res = _make_resource(db, title="Private Resource")
    ev = coverage_analysis_service.analyze_topic_resource(db, topic_id=t1.id, resource_id=res.id)

    # Unauthenticated cannot access private syllabus coverage
    assert client.get(f"/api/v1/subjects/{subj.id}/coverage").status_code == 401
    assert client.get(f"/api/v1/topics/{t1.id}/coverage").status_code == 401
    assert client.get(f"/api/v1/coverage/{ev.id}/history").status_code == 401

    # Another student blocked from reading or analyzing private syllabus
    assert client.get(f"/api/v1/subjects/{subj.id}/coverage", headers=stranger_h).status_code == 403
    assert client.get(f"/api/v1/topics/{t1.id}/coverage", headers=stranger_h).status_code == 403
    assert client.get(f"/api/v1/coverage/{ev.id}/history", headers=stranger_h).status_code == 403
    assert (
        client.post(
            "/api/v1/coverage/analyze",
            json={"subject_id": str(subj.id)},
            headers=stranger_h,
        ).status_code
        == 403
    )

    # Unrelated contributor blocked from verifying another user's private syllabus evidence
    assert (
        client.patch(
            f"/api/v1/coverage/{ev.id}/verify",
            json={"human_verification_status": "confirmed"},
            headers=contrib_h,
        ).status_code
        == 403
    )

    # Owner can view & enqueue job; admin can verify
    assert client.get(f"/api/v1/subjects/{subj.id}/coverage", headers=owner_h).status_code == 200
    enq = client.post(
        "/api/v1/coverage/analyze",
        json={"subject_id": str(subj.id)},
        headers=owner_h,
    )
    assert enq.status_code == 202
    job = db.get(BackgroundJob, uuid.UUID(enq.json()["id"]))
    assert job is not None
    ok, err = worker_handlers.dispatch_job(db, job)
    assert ok is True and err is None

    assert (
        client.patch(
            f"/api/v1/coverage/{ev.id}/verify",
            json={"human_verification_status": "confirmed"},
            headers=admin_h,
        ).status_code
        == 200
    )


def test_embedding_retry_policy_and_no_fake_vectors(
    db: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    # 1) Non-retryable HTTP errors (400/401/403/404) MUST fail after exactly 1 call
    for status in (400, 401, 403, 404):
        calls = 0

        def _non_retryable(_texts, _tt, _dims, _model, _st=status):
            nonlocal calls
            calls += 1
            exc = RuntimeError(f"HTTP {_st}")
            exc.code = _st  # type: ignore[attr-defined]
            raise exc

        with pytest.raises(AppError) as ei:
            embedding_service.embed_texts(
                db,
                texts=[f"non-retryable-{status}-{uuid.uuid4().hex}"],
                task_type="SEMANTIC_SIMILARITY",
                embed_fn=_non_retryable,
                max_retries=2,
            )
        assert ei.value.code == "EMBEDDING_PROVIDER_ERROR"
        assert calls == 1, f"HTTP {status} must NOT be retried"

    # 2) Transient error (503) MUST retry up to max_retries then succeed
    retry_calls = 0
    monkeypatch.setattr(embedding_service.time, "sleep", lambda _s: None)

    def _transient_then_ok(texts, _tt, dims, _model):
        nonlocal retry_calls
        retry_calls += 1
        if retry_calls < 2:
            exc = RuntimeError("Service Unavailable")
            exc.code = 503  # type: ignore[attr-defined]
            raise exc
        return [[1.0] + [0.0] * (dims - 1) for _ in texts]

    vecs = embedding_service.embed_texts(
        db,
        texts=[f"transient-ok-{uuid.uuid4().hex}"],
        task_type="SEMANTIC_SIMILARITY",
        embed_fn=_transient_then_ok,
        max_retries=2,
    )
    assert retry_calls == 2
    assert len(vecs[0]) == 768

    # 3) Missing GEMINI_API_KEY raises GEMINI_NOT_CONFIGURED and stores ZERO fake vectors
    before_cnt = db.query(ContentEmbedding).count()
    monkeypatch.setattr(get_settings(), "gemini_api_key", "")
    with pytest.raises(AppError) as ei:
        embedding_service.embed_texts(
            db,
            texts=[f"no-key-{uuid.uuid4().hex}"],
            task_type="SEMANTIC_SIMILARITY",
            embed_fn=None,
        )
    assert ei.value.code == "GEMINI_NOT_CONFIGURED"
    assert db.query(ContentEmbedding).count() == before_cnt


def test_quota_failure_never_marks_topic_missing(db: Session) -> None:
    owner, _ = _make_user(db, "student")
    admin, _ = _make_user(db, "admin")
    _sv, _subj, topics = _make_private_syllabus(db, owner)
    t1 = topics[0]
    res = _make_resource(db, title="Quota Test Video")
    transcript_service.submit_transcript(
        db,
        resource_id=res.id,
        actor=admin,
        source_type="creator_oauth_caption",
        fmt="plain",
        language="en",
        content="Complete dynamic programming lecture with optimal substructure proofs.",
    )

    def _quota_boom(*_a):
        raise AppError(
            code="AI_QUOTA_EXCEEDED",
            message="Daily quota reached.",
            status_code=429,
        )

    ev = coverage_analysis_service.analyze_topic_resource(
        db, topic_id=t1.id, resource_id=res.id, llm_analyzer=_quota_boom
    )
    assert ev.ai_coverage_status == "unknown_not_verified"
    assert ev.coverage_reason_code == "AI_ANALYSIS_UNAVAILABLE"


def test_missing_rule_blocks_toc_and_incomplete_inspection_but_allows_human_correction(
    client: TestClient, db: Session
) -> None:
    """Audit regression test for `missing` coverage classification rules."""
    from sqlalchemy.exc import IntegrityError

    from app.models.coverage import CoverageEvidence

    owner, _ = _make_user(db, "student")
    admin, admin_h = _make_user(db, "admin")
    _sv, _subj, topics = _make_private_syllabus(db, owner)
    t_toc, t_partial_tx, t_full_tx, _t_extra = topics

    def _propose_missing(*_a):
        return (
            CoverageLLMVerdict(
                ai_coverage_status="missing",
                ai_confidence_score=0.90,
                coverage_reason_code="PROPOSED_MISSING",
                explanation="LLM proposed missing.",
                matched_chunk_index=0,
            ),
            "test-audit-llm",
        )

    # 1) official_syllabus_toc MUST NEVER produce AI `missing` -> unknown_not_verified
    toc_res = _make_resource(db, title="Syllabus TOC Only Resource")
    toc_res.metadata_json = {"toc_text": "Unit 1: Sorting Algorithms\nUnit 2: Hashing"}
    db.flush()
    ev_toc = coverage_analysis_service.analyze_topic_resource(
        db, topic_id=t_toc.id, resource_id=toc_res.id, llm_analyzer=_propose_missing
    )
    assert ev_toc.evidence_tier == "official_syllabus_toc"
    assert ev_toc.ai_coverage_status == "unknown_not_verified"
    assert ev_toc.coverage_reason_code == "TOC_CANNOT_CONFIRM_MISSING"

    # 2) PostgreSQL CHECK constraint MUST reject official_syllabus_toc + ai_coverage_status=missing
    with pytest.raises(IntegrityError), db.begin_nested():
        db.add(
            CoverageEvidence(
                topic_id=t_toc.id,
                resource_id=toc_res.id,
                evidence_tier="official_syllabus_toc",
                ai_coverage_status="missing",
                coverage_reason_code="DB_BLOCK_TEST",
                ai_confidence_score=Decimal("0.900"),
                explanation="Should be rejected by DB CHECK constraint.",
                analysis_model="test",
                prompt_version="v1",
                evidence_hash=uuid.uuid4().hex * 2,
                is_current=False,
            )
        )
        db.flush()

    # 3) Incomplete transcript inspection (> 4 chunks, only top_k=4 inspected) -> unknown
    long_res = _make_resource(db, title="Long Lecture (>4 chunks)")
    long_text = "\n\n".join(
        f"Section {i}: " + ("sorting and searching fundamentals " * 25) for i in range(6)
    )
    transcript_service.submit_transcript(
        db,
        resource_id=long_res.id,
        actor=admin,
        source_type="creator_oauth_caption",
        fmt="plain",
        language="en",
        content=long_text,
    )
    ev_incomplete = coverage_analysis_service.analyze_topic_resource(
        db, topic_id=t_partial_tx.id, resource_id=long_res.id, llm_analyzer=_propose_missing
    )
    assert ev_incomplete.evidence_tier == "tier1_transcript_verified"
    assert ev_incomplete.ai_coverage_status == "unknown_not_verified"
    assert ev_incomplete.coverage_reason_code == "INCOMPLETE_TRANSCRIPT_INSPECTION"

    # 4) Complete Tier-1 transcript inspection (<= 4 chunks) -> MAY classify as `missing`
    short_res = _make_resource(db, title="Short Complete Lecture")
    transcript_service.submit_transcript(
        db,
        resource_id=short_res.id,
        actor=admin,
        source_type="creator_oauth_caption",
        fmt="plain",
        language="en",
        content="This entire lecture explains only bubble sort and insertion sort.",
    )
    ev_complete = coverage_analysis_service.analyze_topic_resource(
        db, topic_id=t_full_tx.id, resource_id=short_res.id, llm_analyzer=_propose_missing
    )
    assert ev_complete.evidence_tier == "tier1_transcript_verified"
    assert ev_complete.ai_coverage_status == "missing"

    # 5) Authorized human reviewer MAY set human_corrected_status='missing' on human plane
    #    while original immutable AI verdict stays unknown_not_verified!
    patch_resp = client.patch(
        f"/api/v1/coverage/{ev_toc.id}/verify",
        json={
            "human_verification_status": "corrected",
            "human_corrected_status": "missing",
            "human_correction_note": "Reviewer checked the full resource directly; topic absent.",
        },
        headers=admin_h,
    )
    assert patch_resp.status_code == 200, patch_resp.text
    body = patch_resp.json()
    assert body["ai_coverage_status"] == "unknown_not_verified"
    assert body["human_verification_status"] == "corrected"
    assert body["human_corrected_status"] == "missing"
    assert body["effective_coverage_status"] == "missing"
