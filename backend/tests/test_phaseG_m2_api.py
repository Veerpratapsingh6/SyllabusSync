"""Phase G Milestone 2 tests: G1 workspace, G4 revision, G5 analytics, G6 next recommendations."""

import uuid
from collections.abc import Generator
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.config import get_settings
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
from app.models.learning_path import TopicResourceRecommendation, UserSelectedSubject
from app.models.learning_practice import PracticeAttempt, PracticeQuestion
from app.models.planner import StudyPlan, StudyPlanTask, UserProgress
from app.models.resource import Resource
from app.models.user import User
from app.schemas.smart_learning import (
    AIPracticeQuestionItem,
    AIPracticeQuestionsOutput,
    AIStudyAidOutput,
    AIStudyAidSection,
)
from app.services.ai import book_recommendation_service, learning_assistant_service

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
        email=f"pg-m2-{role}-{uuid.uuid4().hex[:8]}@example.edu",
        full_name=f"M2 {role.title()}",
        password_hash=hash_password("Str0ng!Pass#2026"),
        role=role,
        is_active=True,
    )
    db.add(user)
    db.flush()
    token, _ = create_access_token(user_id=user.id, role=user.role, session_id=uuid.uuid4())
    return user, {"Authorization": f"Bearer {token}", "Origin": ALLOWED_ORIGIN}


def _make_syllabus(
    db: Session, *, owner: User | None, public: bool = False
) -> tuple[SyllabusVersion, Subject, list[Topic]]:
    reg_id = None
    if public:
        univ = University(
            name=f"U-{uuid.uuid4().hex[:6]}", slug=f"u-{uuid.uuid4().hex[:6]}", country="India"
        )
        db.add(univ)
        db.flush()
        prog = Programme(
            university_id=univ.id,
            name="B.Tech",
            code="BT",
            degree_level="undergraduate",
            duration_years=Decimal("4.0"),
        )
        db.add(prog)
        db.flush()
        reg = AcademicRegulation(
            university_id=univ.id,
            programme_id=prog.id,
            name="R2026",
            effective_from_year=2026,
        )
        db.add(reg)
        db.flush()
        reg_id = reg.id

    sv = SyllabusVersion(
        academic_regulation_id=reg_id,
        owner_user_id=owner.id if owner else None,
        visibility="public_official" if public else "private_user",
        version_label=f"M2-{uuid.uuid4().hex[:6]}",
        approval_status="approved" if public else "draft",
    )
    db.add(sv)
    db.flush()
    sem = Semester(syllabus_version_id=sv.id, semester_number=3, label="Sem 3", display_order=3)
    db.add(sem)
    db.flush()
    subj = Subject(
        semester_id=sem.id,
        code=f"M2{uuid.uuid4().hex[:4].upper()}",
        title="Computer Architecture",
        credits=Decimal("4.0"),
    )
    db.add(subj)
    db.flush()
    u1 = Unit(subject_id=subj.id, unit_number=1, title="Pipelining")
    u2 = Unit(subject_id=subj.id, unit_number=2, title="Memory Hierarchy")
    db.add_all([u1, u2])
    db.flush()
    topics = [
        Topic(
            unit_id=u1.id,
            title="Instruction Hazards",
            canonical_title="instruction hazards",
            display_order=1,
        ),
        Topic(
            unit_id=u1.id,
            title="Branch Prediction",
            canonical_title="branch prediction",
            display_order=2,
        ),
        Topic(
            unit_id=u2.id, title="Cache Mapping", canonical_title="cache mapping", display_order=1
        ),
        Topic(
            unit_id=u2.id, title="Virtual Memory", canonical_title="virtual memory", display_order=2
        ),
    ]
    db.add_all(topics)
    db.flush()
    return sv, subj, topics


def _forbid_external_calls(monkeypatch: pytest.MonkeyPatch) -> None:
    def _boom(*_a, **_kw):
        raise AssertionError("External provider API MUST NOT be called by deterministic endpoints!")

    monkeypatch.setattr(
        learning_assistant_service.base_llm_client, "generate_structured_json", _boom
    )
    monkeypatch.setattr(book_recommendation_service.google_books_client, "search_books", _boom)
    monkeypatch.setattr(book_recommendation_service.open_library_client, "search_books", _boom)


def test_g1_workspace_ownership_public_isolation_and_zero_quota(
    client: TestClient, db: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    _forbid_external_calls(monkeypatch)
    owner, owner_h = _make_user(db)
    stranger, stranger_h = _make_user(db)
    sv_priv, subj_priv, priv_topics = _make_syllabus(db, owner=owner, public=False)
    sv_pub, _subj_pub, pub_topics = _make_syllabus(db, owner=None, public=True)

    # Private syllabus: unauth 401, stranger 403, owner 200 (empty workspace ok!)
    t_priv = priv_topics[0]
    assert client.get(f"/api/v1/topics/{t_priv.id}/workspace").status_code == 401
    assert (
        client.get(f"/api/v1/topics/{t_priv.id}/workspace", headers=stranger_h).status_code == 403
    )
    ws_priv = client.get(f"/api/v1/topics/{t_priv.id}/workspace", headers=owner_h)
    assert ws_priv.status_code == 200, ws_priv.text
    wp = ws_priv.json()
    assert wp["primary_resources"] == []
    assert wp["playback_tracking_supported"] is False
    assert wp["student_progress"]["status"] == "not_started"

    # Public official syllabus: owner's private notes/confidence must NOT leak to others!
    t_pub = pub_topics[0]
    db.add(
        UserProgress(
            user_id=owner.id,
            syllabus_version_id=sv_pub.id,
            topic_id=t_pub.id,
            status="in_progress",
            completion_percent=50,
            confidence_self_rating=2,
            personal_notes="SUPER PRIVATE NOTE",
        )
    )
    db.flush()

    pub_unauth = client.get(f"/api/v1/topics/{t_pub.id}/workspace")
    assert pub_unauth.status_code == 200
    assert pub_unauth.json()["student_progress"] is None

    pub_stranger = client.get(f"/api/v1/topics/{t_pub.id}/workspace", headers=stranger_h)
    assert pub_stranger.status_code == 200
    assert pub_stranger.json()["student_progress"]["personal_notes"] is None
    assert "SUPER PRIVATE NOTE" not in pub_stranger.text

    pub_owner = client.get(f"/api/v1/topics/{t_pub.id}/workspace", headers=owner_h)
    assert pub_owner.status_code == 200
    assert pub_owner.json()["student_progress"]["personal_notes"] == "SUPER PRIVATE NOTE"
    assert pub_owner.json()["student_progress"]["confidence_self_rating"] == 2

    # Ensure owner's private resource video appears on owner's workspace with timestamp
    vid = Resource(
        resource_type="youtube_video",
        title="Hazards Deep Dive",
        url=f"https://www.youtube.com/watch?v={uuid.uuid4().hex[:11]}",
        canonical_url=f"https://www.youtube.com/watch?v={uuid.uuid4().hex[:11]}",
        external_provider="youtube",
        language="en",
        cost_type="free",
        legal_link_type="official_free",
        metadata_source="youtube_api",
    )
    db.add(vid)
    db.flush()
    db.add(
        TopicResourceRecommendation(
            user_id=owner.id,
            syllabus_version_id=sv_priv.id,
            subject_id=subj_priv.id,
            topic_id=t_priv.id,
            preferred_language="en",
            role="primary",
            discovery_status="candidate_found_unverified",
            resource_id=vid.id,
            timestamp_start_sec=135,
        )
    )
    db.flush()
    ws2 = client.get(f"/api/v1/topics/{t_priv.id}/workspace", headers=owner_h).json()
    assert len(ws2["primary_resources"]) == 1
    assert "t=135s" in ws2["primary_resources"][0]["clickable_url"]


def test_g4_revision_scoring_confirmation_dedup_and_progress_preservation(
    client: TestClient, db: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    _forbid_external_calls(monkeypatch)
    owner, owner_h = _make_user(db)
    stranger, stranger_h = _make_user(db)
    sv, subj, topics = _make_syllabus(db, owner=owner)
    t_rev, t_lowconf, t_stale, t_other = topics
    db.add(UserSelectedSubject(user_id=owner.id, syllabus_version_id=sv.id, subject_id=subj.id))
    other_sv, _other_subj, other_topics = _make_syllabus(db, owner=owner)

    now = datetime.now(UTC)
    db.add_all(
        [
            UserProgress(
                user_id=owner.id,
                syllabus_version_id=sv.id,
                topic_id=t_rev.id,
                status="needs_revision",
                completion_percent=75,
                confidence_self_rating=2,
                last_studied_at=now - timedelta(days=5),
            ),
            UserProgress(
                user_id=owner.id,
                syllabus_version_id=sv.id,
                topic_id=t_lowconf.id,
                status="in_progress",
                completion_percent=40,
                confidence_self_rating=1,
                last_studied_at=now - timedelta(days=2),
            ),
            UserProgress(
                user_id=owner.id,
                syllabus_version_id=sv.id,
                topic_id=t_stale.id,
                status="completed",
                completion_percent=100,
                completed_at=now - timedelta(days=20),
                last_studied_at=now - timedelta(days=20),
                personal_notes="Keep intact!",
            ),
        ]
    )
    plan = StudyPlan(
        user_id=owner.id,
        syllabus_version_id=sv.id,
        subject_id=subj.id,
        title="CA Plan",
        daily_study_hours=Decimal("2.00"),
        start_date=date.today(),
        target_completion_date=date.today() + timedelta(days=14),
        preferred_language="en",
    )
    db.add(plan)
    db.flush()

    # Deterministic priority: t_rev (60+30=90) > t_lowconf (40) > t_stale (25)
    rev = client.get("/api/v1/learning/revision-suggestions", headers=owner_h)
    assert rev.status_code == 200
    items = rev.json()
    assert [i["topic_id"] for i in items[:3]] == [str(t_rev.id), str(t_lowconf.id), str(t_stale.id)]
    assert all(len(i["reasons"]) > 0 for i in items)

    # Scheduling requires confirmed=true
    unconf = client.post(
        "/api/v1/learning/revision-suggestions/schedule",
        json={
            "study_plan_id": str(plan.id),
            "topic_id": str(t_stale.id),
            "scheduled_date": date.today().isoformat(),
            "confirmed": False,
        },
        headers=owner_h,
    )
    assert unconf.status_code == 400
    assert unconf.json()["error"]["code"] == "CONFIRMATION_REQUIRED"

    # Cross-user plan scheduling rejected
    idor = client.post(
        "/api/v1/learning/revision-suggestions/schedule",
        json={
            "study_plan_id": str(plan.id),
            "topic_id": str(t_stale.id),
            "scheduled_date": date.today().isoformat(),
            "confirmed": True,
        },
        headers=stranger_h,
    )
    assert idor.status_code in {403, 404}

    # Topic from different syllabus rejected
    wrong_scope = client.post(
        "/api/v1/learning/revision-suggestions/schedule",
        json={
            "study_plan_id": str(plan.id),
            "topic_id": str(other_topics[0].id),
            "scheduled_date": date.today().isoformat(),
            "confirmed": True,
        },
        headers=owner_h,
    )
    assert wrong_scope.status_code == 400
    assert wrong_scope.json()["error"]["code"] == "TOPIC_NOT_IN_PLAN_SCOPE"

    # Confirmed revision scheduling succeeds & preserves completed progress!
    ok = client.post(
        "/api/v1/learning/revision-suggestions/schedule",
        json={
            "study_plan_id": str(plan.id),
            "topic_id": str(t_stale.id),
            "scheduled_date": date.today().isoformat(),
            "estimated_minutes": 30,
            "confirmed": True,
        },
        headers=owner_h,
    )
    assert ok.status_code == 200, ok.text
    assert any(
        tk["topic_id"] == str(t_stale.id) and tk["task_type"] == "revision"
        for tk in ok.json()["tasks"]
    )
    stale_prog = db.query(UserProgress).filter_by(user_id=owner.id, topic_id=t_stale.id).one()
    assert stale_prog.status == "completed"
    assert stale_prog.completion_percent == 100
    assert stale_prog.personal_notes == "Keep intact!"

    # Duplicate incomplete revision task blocked (409)
    dup = client.post(
        "/api/v1/learning/revision-suggestions/schedule",
        json={
            "study_plan_id": str(plan.id),
            "topic_id": str(t_stale.id),
            "scheduled_date": date.today().isoformat(),
            "confirmed": True,
        },
        headers=owner_h,
    )
    assert dup.status_code == 409
    assert dup.json()["error"]["code"] == "DUPLICATE_REVISION_TASK"


def test_g5_analytics_empty_timezone_streaks_and_g6_next_recommendations(
    client: TestClient, db: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    _forbid_external_calls(monkeypatch)
    empty_user, empty_h = _make_user(db)
    empty_a = client.get("/api/v1/learning/analytics", headers=empty_h)
    assert empty_a.status_code == 200
    ed = empty_a.json()
    assert ed["total_topics"] == 0
    assert ed["active_study_days"] == 0
    assert ed["current_streak_days"] == 0
    assert ed["average_quiz_accuracy"] is None
    assert ed["playback_tracking_supported"] is False

    # Invalid timezone rejected cleanly
    assert (
        client.get("/api/v1/learning/analytics?tz=Not/ATimezone", headers=empty_h).status_code
        == 400
    )

    # Active user with timezone boundary crossing (2026-12-30T20:00Z == 2026-12-31 in Asia/Kolkata!)
    owner, owner_h = _make_user(db)
    sv, subj, topics = _make_syllabus(db, owner=owner)
    t_overdue, t_quiz, t_inprog, t_next = topics
    db.add(UserSelectedSubject(user_id=owner.id, syllabus_version_id=sv.id, subject_id=subj.id))

    utc_ts = datetime(2026, 12, 30, 20, 0, tzinfo=UTC)
    db.add_all(
        [
            UserProgress(
                user_id=owner.id,
                syllabus_version_id=sv.id,
                topic_id=t_inprog.id,
                status="in_progress",
                completion_percent=50,
                last_studied_at=utc_ts,
            ),
            PracticeAttempt(
                user_id=owner.id,
                topic_id=t_quiz.id,
                score=1,
                total_questions=3,
                answers_json=[],
                submitted_at=utc_ts - timedelta(days=2),
            ),
        ]
    )
    plan = StudyPlan(
        user_id=owner.id,
        syllabus_version_id=sv.id,
        subject_id=subj.id,
        title="M2 Analytics Plan",
        daily_study_hours=Decimal("2.00"),
        start_date=date.today() - timedelta(days=5),
        target_completion_date=date.today() + timedelta(days=10),
        preferred_language="en",
    )
    db.add(plan)
    db.flush()
    db.add_all(
        [
            StudyPlanTask(
                study_plan_id=plan.id,
                topic_id=t_overdue.id,
                week_number=1,
                scheduled_date=date.today() - timedelta(days=2),
                estimated_minutes=60,
                task_type="learn",
                is_completed=False,
            ),
            StudyPlanTask(
                study_plan_id=plan.id,
                topic_id=t_next.id,
                week_number=1,
                scheduled_date=date.today(),
                estimated_minutes=45,
                task_type="learn",
                is_completed=True,
                task_status="completed",
                completed_at=utc_ts - timedelta(days=3),
            ),
        ]
    )
    db.flush()

    a_utc = client.get("/api/v1/learning/analytics?tz=UTC", headers=owner_h).json()
    a_ist = client.get("/api/v1/learning/analytics?tz=Asia/Kolkata", headers=owner_h).json()
    assert "2026-12-30" in a_utc["active_dates"]
    assert "2026-12-31" in a_ist["active_dates"]
    assert a_utc["planned_minutes_total"] == 105
    assert a_utc["completed_minutes_total"] == 45
    assert a_utc["remaining_minutes_total"] == 60
    assert a_utc["overdue_tasks_count"] == 1
    assert a_utc["active_study_days"] == 3
    assert a_utc["average_quiz_accuracy"] == 33.3
    assert a_utc["playback_tracking_supported"] is False

    # G6 deterministic order: overdue_task > weak_quiz > in_progress > next_pending
    recs = client.get("/api/v1/learning/next-recommendations", headers=owner_h)
    assert recs.status_code == 200
    rdata = recs.json()
    codes = [r["reason_code"] for r in rdata]
    assert codes == ["overdue_task", "weak_quiz", "in_progress", "next_pending"]
    assert rdata[0]["topic_id"] == str(t_overdue.id)
    assert rdata[1]["topic_id"] == str(t_quiz.id)


def test_g2_g3_api_routes_auth_and_hidden_answer_keys(
    client: TestClient, db: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    owner, owner_h = _make_user(db)
    _stranger, stranger_h = _make_user(db)
    _sv, _subj, topics = _make_syllabus(db, owner=owner)
    t = topics[0]

    def _mock_llm(_db, *, output_schema, **_kw):
        if output_schema is AIStudyAidOutput:
            return (
                AIStudyAidOutput(
                    title="Instruction Hazards",
                    overview="Overview of data, structural, and control hazards.",
                    sections=[
                        AIStudyAidSection(
                            heading="Data Hazards",
                            body="RAW, WAR, and WAW dependencies stall pipelines.",
                        )
                    ],
                    key_takeaways=["Forwarding resolves most RAW stalls."],
                ),
                {"model": "test-g"},
            )
        return (
            AIPracticeQuestionsOutput(
                questions=[
                    AIPracticeQuestionItem(
                        stem="Which hazard occurs when two instructions write the same register?",
                        options=["RAW", "WAR", "WAW", "Structural"],
                        correct_option_index=2,
                        explanation="Write-After-Write (WAW) is an output dependence.",
                    )
                ]
            ),
            {"model": "test-g"},
        )

    monkeypatch.setattr(
        learning_assistant_service.base_llm_client, "generate_structured_json", _mock_llm
    )

    # Generate & read study aid
    g_aid = client.post(
        f"/api/v1/topics/{t.id}/study-aids/generate",
        json={"aid_type": "explain", "difficulty": "beginner", "language": "en"},
        headers=owner_h,
    )
    assert g_aid.status_code == 200, g_aid.text
    assert g_aid.json()["grounding_mode"] == "syllabus_only"
    assert client.get(f"/api/v1/topics/{t.id}/study-aids", headers=stranger_h).status_code == 403

    # Generate & read MCQ without leaking answer key
    gen_q = client.post(
        f"/api/v1/topics/{t.id}/practice/generate",
        json={"count": 1, "difficulty": "intermediate", "language": "en"},
        headers=owner_h,
    )
    assert gen_q.status_code == 201, gen_q.text
    q_item = gen_q.json()[0]
    assert "correct_option_index" not in q_item
    assert "explanation" not in q_item

    # Submit attempt -> grades server-side & reveals explanation
    att = client.post(
        f"/api/v1/topics/{t.id}/practice/attempts",
        json={"answers": [{"question_id": q_item["id"], "selected_option_index": 2}]},
        headers=owner_h,
    )
    assert att.status_code == 201, att.text
    assert att.json()["score"] == 1
    assert att.json()["answers"][0]["correct_option_index"] == 2
    assert "WAW" in att.json()["answers"][0]["explanation"]
    assert att.json()["progress_modified"] is False

    # Own attempts readable; stranger blocked
    assert len(client.get(f"/api/v1/topics/{t.id}/practice/attempts", headers=owner_h).json()) == 1
    assert (
        client.get(f"/api/v1/topics/{t.id}/practice/attempts", headers=stranger_h).status_code
        == 403
    )
    assert db.query(PracticeQuestion).filter_by(topic_id=t.id).count() == 1


def test_m5_dashboard_needs_revision_matches_analytics(client: TestClient, db: Session) -> None:
    user, headers = _make_user(db)
    sv, subj, topics = _make_syllabus(db, owner=user)
    db.add(
        UserSelectedSubject(
            user_id=user.id,
            syllabus_version_id=sv.id,
            subject_id=subj.id,
            priority_order=0,
        )
    )
    db.add_all(
        [
            UserProgress(
                user_id=user.id,
                syllabus_version_id=sv.id,
                topic_id=topics[0].id,
                status="completed",
                completion_percent=100,
            ),
            UserProgress(
                user_id=user.id,
                syllabus_version_id=sv.id,
                topic_id=topics[1].id,
                status="in_progress",
                completion_percent=50,
            ),
            UserProgress(
                user_id=user.id,
                syllabus_version_id=sv.id,
                topic_id=topics[2].id,
                status="needs_revision",
                completion_percent=75,
            ),
        ]
    )
    db.flush()

    dash = client.get("/api/v1/dashboard", headers=headers)
    an = client.get("/api/v1/learning/analytics?tz=UTC", headers=headers)
    assert dash.status_code == 200, dash.text
    assert an.status_code == 200, an.text

    dp = dash.json()["student_progress_counts"]
    ap = an.json()
    assert dp["completed"] == ap["completed_topics"] == 1
    assert dp["in_progress"] == ap["in_progress_topics"] == 1
    assert dp["needs_revision"] == ap["needs_revision_topics"] == 1
    assert dp["not_started"] == ap["not_started_topics"] == 1

    ss = dash.json()["saved_subjects"][0]
    assert ss["completed_topics"] == 1
    assert ss["in_progress_topics"] == 1
    assert ss["needs_revision_topics"] == 1
    assert ss["pending_topics"] == 1


def test_m5_analytics_daily_weighted_quiz_trend_and_timezone(
    client: TestClient, db: Session
) -> None:
    user, headers = _make_user(db)
    sv, subj, topics = _make_syllabus(db, owner=user)
    db.add(
        UserSelectedSubject(
            user_id=user.id,
            syllabus_version_id=sv.id,
            subject_id=subj.id,
            priority_order=0,
        )
    )
    db.flush()

    # Empty state
    empty_res = client.get("/api/v1/learning/analytics?tz=UTC", headers=headers)
    assert empty_res.status_code == 200
    assert empty_res.json()["accuracy_trend"] == []
    assert empty_res.json()["practice_attempts_total"] == 0

    # Two attempts on same UTC date (2026-12-30): 1/2 (50%) + 3/4 (75%) -> 4/6 = 66.7%
    # Third attempt at 2026-12-30T23:30:00Z rolls into 2026-12-31 in Asia/Kolkata!
    db.add_all(
        [
            PracticeAttempt(
                user_id=user.id,
                topic_id=topics[0].id,
                score=1,
                total_questions=2,
                answers_json=[],
                submitted_at=datetime(2026, 12, 30, 8, 0, tzinfo=UTC),
            ),
            PracticeAttempt(
                user_id=user.id,
                topic_id=topics[0].id,
                score=3,
                total_questions=4,
                answers_json=[],
                submitted_at=datetime(2026, 12, 30, 12, 0, tzinfo=UTC),
            ),
            PracticeAttempt(
                user_id=user.id,
                topic_id=topics[1].id,
                score=2,
                total_questions=2,
                answers_json=[],
                submitted_at=datetime(2026, 12, 30, 23, 30, tzinfo=UTC),
            ),
        ]
    )
    db.flush()

    # UTC: all 3 attempts fall on 2026-12-30 -> 6/8 = 75.0%
    utc_res = client.get("/api/v1/learning/analytics?tz=UTC", headers=headers)
    assert utc_res.status_code == 200
    utc_data = utc_res.json()
    assert utc_data["practice_attempts_total"] == 3
    assert len(utc_data["accuracy_trend"]) == 1
    assert utc_data["accuracy_trend"][0]["submitted_date"] == "2026-12-30"
    assert utc_data["accuracy_trend"][0]["score"] == 6
    assert utc_data["accuracy_trend"][0]["total_questions"] == 8
    assert utc_data["accuracy_trend"][0]["attempts_count"] == 3
    assert utc_data["accuracy_trend"][0]["accuracy_percent"] == 75.0

    # Asia/Kolkata: first two on 2026-12-30 (4/6 = 66.7%, NOT 62.5%), third on 2026-12-31 (2/2)
    ist_res = client.get("/api/v1/learning/analytics?tz=Asia/Kolkata", headers=headers)
    assert ist_res.status_code == 200
    ist_trend = ist_res.json()["accuracy_trend"]
    assert len(ist_trend) == 2
    assert ist_trend[0]["submitted_date"] == "2026-12-30"
    assert ist_trend[0]["score"] == 4
    assert ist_trend[0]["total_questions"] == 6
    assert ist_trend[0]["attempts_count"] == 2
    assert ist_trend[0]["accuracy_percent"] == 66.7
    assert ist_trend[1]["submitted_date"] == "2026-12-31"
    assert ist_trend[1]["score"] == 2
    assert ist_trend[1]["total_questions"] == 2
    assert ist_trend[1]["attempts_count"] == 1
    assert ist_trend[1]["accuracy_percent"] == 100.0
    # Individual attempt history remains untouched
    assert db.query(PracticeAttempt).filter_by(user_id=user.id).count() == 3
