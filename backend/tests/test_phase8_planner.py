"""Phase 8 tests: student dashboard, independent progress, study planner CRUD, AI, and IDOR."""

import uuid
from collections.abc import Generator
from datetime import date, timedelta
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
    Department,
    Programme,
    Semester,
    Subject,
    SyllabusVersion,
    Topic,
    Unit,
    University,
)
from app.models.coverage import CoverageEvidence
from app.models.planner import Bookmark, SavedPlaylistComparison
from app.models.resource import Playlist, Resource, ResourceTopic
from app.models.user import User, UserAcademicProfile
from app.schemas.coverage import CoverageLLMVerdict
from app.schemas.planner import AIStudyTipsOutput
from app.services import transcript_service
from app.services.ai import base_llm_client, coverage_analysis_service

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
        email=f"{role}-{uuid.uuid4().hex[:8]}@example.edu",
        full_name=f"Phase8 {role.title()}",
        password_hash=hash_password("Str0ng!Pass#2026"),
        role=role,
        is_active=True,
    )
    db.add(user)
    db.flush()
    token, _ = create_access_token(user_id=user.id, role=user.role, session_id=uuid.uuid4())
    return user, {"Authorization": f"Bearer {token}", "Origin": ALLOWED_ORIGIN}


def _seed_academic_context(
    db: Session,
    *,
    visibility: str = "public_official",
    owner_user_id: uuid.UUID | None = None,
) -> dict[str, object]:
    suf = uuid.uuid4().hex[:6]
    univ = University(name=f"State Tech {suf}", slug=f"state-tech-{suf}")
    db.add(univ)
    db.flush()
    prog = Programme(
        university_id=univ.id, name="B.Tech", code=f"BT{suf}", degree_level="undergraduate"
    )
    db.add(prog)
    db.flush()
    dept = Department(
        university_id=univ.id, programme_id=prog.id, name="Computer Science", code=f"CS{suf}"
    )
    db.add(dept)
    db.flush()
    reg = AcademicRegulation(
        university_id=univ.id,
        programme_id=prog.id,
        department_id=dept.id,
        name="Reg 2024",
        effective_from_year=2024,
    )
    db.add(reg)
    db.flush()
    sv = SyllabusVersion(
        academic_regulation_id=reg.id if visibility == "public_official" else None,
        owner_user_id=owner_user_id,
        version_label="v2024",
        visibility=visibility,
        approval_status="approved" if visibility == "public_official" else "draft",
    )
    db.add(sv)
    db.flush()
    sem = Semester(syllabus_version_id=sv.id, semester_number=4, label="Semester 4")
    db.add(sem)
    db.flush()
    subj = Subject(semester_id=sem.id, code=f"CS401-{suf}", title="Database Systems", credits=4)
    db.add(subj)
    db.flush()
    unit = Unit(subject_id=subj.id, unit_number=1, title="Relational Theory")
    db.add(unit)
    db.flush()

    topics = []
    for i, (ttl, mins) in enumerate(
        [
            ("Normalization", 60),
            ("SQL Joins", 45),
            ("Transactions ACID", 90),
            ("Distributed Commit", 60),
        ],
        start=1,
    ):
        t = Topic(
            unit_id=unit.id,
            title=ttl,
            canonical_title=ttl.lower(),
            estimated_minutes=mins,
            display_order=i,
        )
        db.add(t)
        topics.append(t)
    db.flush()
    return {
        "univ": univ,
        "prog": prog,
        "dept": dept,
        "reg": reg,
        "sv": sv,
        "sem": sem,
        "subject": subj,
        "topics": topics,
    }


def _make_resource(db: Session, *, title: str, lang: str = "en") -> Resource:
    uid = uuid.uuid4().hex[:8]
    r = Resource(
        resource_type="youtube_video",
        title=title,
        url=f"https://www.youtube.com/watch?v={uid}",
        canonical_url=f"https://www.youtube.com/watch?v={uid}",
        external_provider="youtube",
        external_id=uid,
        language=lang,
        cost_type="free",
        legal_link_type="official_free",
        metadata_source="youtube_api",
    )
    db.add(r)
    db.flush()
    return r


def test_dashboard_three_independent_planes_and_recent_activity(
    client: TestClient, db: Session
) -> None:
    # Unauthenticated blocked
    assert client.get("/api/v1/dashboard").status_code == 401

    # Fresh user without academic profile gets clean notice
    new_u, new_h = _make_user(db, "student")
    empty_resp = client.get("/api/v1/dashboard", headers=new_h)
    assert empty_resp.status_code == 200
    assert empty_resp.json()["academic_context"]["has_profile"] is False
    assert empty_resp.json()["notices"]

    # Configured student with all 4 AI coverage states + human review + independent progress
    student, student_h = _make_user(db, "student")
    admin, _ = _make_user(db, "admin")
    ctx = _seed_academic_context(db)
    sv: SyllabusVersion = ctx["sv"]  # type: ignore[assignment]
    t1, t2, t3, t4 = ctx["topics"]  # type: ignore[misc]

    db.add(
        UserAcademicProfile(
            user_id=student.id,
            university_id=ctx["univ"].id,  # type: ignore[union-attr]
            programme_id=ctx["prog"].id,  # type: ignore[union-attr]
            department_id=ctx["dept"].id,  # type: ignore[union-attr]
            academic_regulation_id=ctx["reg"].id,  # type: ignore[union-attr]
            syllabus_version_id=sv.id,
            current_semester_id=ctx["sem"].id,  # type: ignore[union-attr]
        )
    )
    db.flush()

    res = _make_resource(db, title="DBMS Complete Lecture")
    tx = transcript_service.submit_transcript(
        db,
        resource_id=res.id,
        actor=admin,
        source_type="creator_oauth_caption",
        fmt="plain",
        language="en",
        content="Detailed lecture on Normalization and partial intro to SQL Joins.",
    )
    assert tx.verification_status == "verified"

    ev_full = coverage_analysis_service.analyze_topic_resource(
        db,
        topic_id=t1.id,
        resource_id=res.id,
        llm_analyzer=lambda *_: (
            CoverageLLMVerdict(
                ai_coverage_status="fully_covered",
                ai_confidence_score=0.95,
                coverage_reason_code="FULL",
                explanation="Full normalization coverage.",
                matched_chunk_index=0,
            ),
            "test-v1",
        ),
    )
    coverage_analysis_service.verify_coverage_evidence(
        db, evidence_id=ev_full.id, actor=admin, human_status="confirmed"
    )
    coverage_analysis_service.analyze_topic_resource(
        db,
        topic_id=t2.id,
        resource_id=res.id,
        llm_analyzer=lambda *_: (
            CoverageLLMVerdict(
                ai_coverage_status="partially_covered",
                ai_confidence_score=0.65,
                coverage_reason_code="PARTIAL",
                explanation="Brief intro to SQL joins.",
                matched_chunk_index=0,
            ),
            "test-v1",
        ),
    )
    coverage_analysis_service.analyze_topic_resource(
        db,
        topic_id=t4.id,
        resource_id=res.id,
        llm_analyzer=lambda *_: (
            CoverageLLMVerdict(
                ai_coverage_status="missing",
                ai_confidence_score=0.9,
                coverage_reason_code="ABSENT",
                explanation="Distributed commit absent from transcript.",
                matched_chunk_index=0,
            ),
            "test-v1",
        ),
    )
    # t3 has no evidence -> unknown_not_verified

    # Update personal student progress on t4 (AI says missing, student says completed!)
    prog_resp = client.put(
        "/api/v1/progress",
        json={
            "syllabus_version_id": str(sv.id),
            "topic_id": str(t4.id),
            "status": "completed",
            "completion_percent": 40,  # auto-normalized to 100
            "personal_notes": "Studied from textbook.",
        },
        headers=student_h,
    )
    assert prog_resp.status_code == 200, prog_resp.text
    assert prog_resp.json()["completion_percent"] == 100

    # Add bookmark & saved comparison for stats + recent activity
    db.add(Bookmark(user_id=student.id, resource_id=res.id, note="Great lecture"))
    pl1 = Resource(
        resource_type="youtube_playlist",
        title="PL1",
        url=f"https://www.youtube.com/playlist?list=PL{uuid.uuid4().hex[:8]}",
        canonical_url=f"https://www.youtube.com/playlist?list=PL{uuid.uuid4().hex[:8]}",
        external_provider="youtube",
        external_id=f"PL{uuid.uuid4().hex[:8]}",
        language="en",
        cost_type="free",
        legal_link_type="official_free",
        metadata_source="youtube_api",
    )
    pl2 = Resource(
        resource_type="youtube_playlist",
        title="PL2",
        url=f"https://www.youtube.com/playlist?list=PL{uuid.uuid4().hex[:8]}",
        canonical_url=f"https://www.youtube.com/playlist?list=PL{uuid.uuid4().hex[:8]}",
        external_provider="youtube",
        external_id=f"PL{uuid.uuid4().hex[:8]}",
        language="hi",
        cost_type="free",
        legal_link_type="official_free",
        metadata_source="youtube_api",
    )
    db.add_all([pl1, pl2])
    db.flush()
    db.add_all(
        [
            Playlist(resource_id=pl1.id, sync_status="synced"),
            Playlist(resource_id=pl2.id, sync_status="synced"),
            SavedPlaylistComparison(
                user_id=student.id,
                subject_id=ctx["subject"].id,  # type: ignore[union-attr]
                name="Hindi vs English",
                playlist_resource_ids=[pl1.id, pl2.id],
            ),
        ]
    )
    db.flush()

    dash = client.get("/api/v1/dashboard", headers=student_h)
    assert dash.status_code == 200, dash.text
    d = dash.json()
    assert d["academic_context"]["university_name"] == ctx["univ"].name  # type: ignore[union-attr]
    assert d["academic_context"]["department_name"] == "Computer Science"
    assert d["total_topics"] == 4

    # All 4 AI coverage states reported distinctly
    assert d["ai_coverage_counts"] == {
        "fully_covered": 1,
        "partially_covered": 1,
        "missing": 1,
        "unknown_not_verified": 1,
    }
    # Human verification plane separate from AI confidence
    assert d["human_verification_counts"]["confirmed"] == 1
    assert d["human_verification_counts"]["unverified"] == 2
    # Student progress plane untouched & independent from AI coverage
    assert d["student_progress_counts"]["completed"] == 1
    assert d["student_progress_counts"]["not_started"] == 3
    assert d["study_stats"]["bookmarks_count"] == 1
    assert d["study_stats"]["saved_comparisons_count"] == 1
    assert len(d["recent_activity"]) >= 3

    # Re-running AI coverage on t4 MUST NOT overwrite student progress!
    coverage_analysis_service.analyze_topic_resource(
        db,
        topic_id=t4.id,
        resource_id=res.id,
        force=True,
        llm_analyzer=lambda *_: (
            CoverageLLMVerdict(
                ai_coverage_status="missing",
                ai_confidence_score=0.99,
                coverage_reason_code="STILL_ABSENT",
                explanation="Still absent in video.",
                matched_chunk_index=0,
            ),
            "test-v2",
        ),
    )
    progs = client.get("/api/v1/progress", headers=student_h).json()
    assert progs[0]["status"] == "completed"
    assert progs[0]["completion_percent"] == 100
    t4_ev = db.query(CoverageEvidence).filter_by(topic_id=t4.id, is_current=True).one()
    assert t4_ev.ai_coverage_status == "missing"

    # Unrelated user cannot see student's dashboard data
    other_dash = client.get("/api/v1/dashboard", headers=new_h).json()
    assert other_dash["recent_activity"] == []
    assert other_dash["study_stats"]["bookmarks_count"] == 0


def test_study_planner_generate_ai_fallback_crud_and_idor(
    client: TestClient, db: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    owner, owner_h = _make_user(db, "student")
    other, other_h = _make_user(db, "student")
    ctx = _seed_academic_context(db)
    sv: SyllabusVersion = ctx["sv"]  # type: ignore[assignment]
    subj: Subject = ctx["subject"]  # type: ignore[assignment]
    t1, t2, _t3, _t4 = ctx["topics"]  # type: ignore[misc]

    # Link real Hindi resource to t1 so planner picks real resource_id
    hi_res = _make_resource(db, title="Normalization Hindi Lecture", lang="hi")
    db.add(
        ResourceTopic(
            resource_id=hi_res.id,
            topic_id=t1.id,
            relevance_score=Decimal("0.910"),
            mapping_origin="semantic_match",
        )
    )
    db.flush()

    start = date.today()
    target = start + timedelta(days=1)  # Tight window triggers over_capacity warning

    # 1. Generate plan when GEMINI_API_KEY is unset -> graceful degradation (no crash!)
    monkeypatch.setattr(get_settings(), "gemini_api_key", "")
    gen1 = client.post(
        "/api/v1/study-plans/generate",
        json={
            "syllabus_version_id": str(sv.id),
            "subject_id": str(subj.id),
            "title": "DBMS Crash Sprint",
            "daily_study_hours": 1.0,
            "start_date": start.isoformat(),
            "target_completion_date": target.isoformat(),
            "preferred_language": "hi",
            "difficulty_preference": "balanced",
            "include_revision_and_buffer": True,
            "use_ai_tips": True,
        },
        headers=owner_h,
    )
    assert gen1.status_code == 201, gen1.text
    p1 = gen1.json()
    assert p1["total_tasks"] >= 5  # 4 learn + revision + buffer
    assert p1["generation_meta_json"]["ai_advice_status"] == "skipped_gemini_unconfigured"
    assert p1["generation_meta_json"]["warning_over_capacity"] is True
    assert p1["generation_meta_json"]["origin"] == "ai_suggested"
    t1_task = next(tk for tk in p1["tasks"] if tk["topic_id"] == str(t1.id))
    assert t1_task["recommended_resource_id"] == str(hi_res.id)

    # 2. Generate plan with Gemini tips mocked at SDK boundary -> tips stored cleanly
    monkeypatch.setattr(get_settings(), "gemini_api_key", "dummy-non-empty-test-only")
    monkeypatch.setattr(
        base_llm_client,
        "generate_structured_json",
        lambda *a, **kw: (
            AIStudyTipsOutput(
                pacing_summary="Focus on Normalization first, then ACID properties.",
                focus_tips=["Review 1NF-BCNF examples", "Practice SQL join queries"],
                revision_advice="Keep day 14 as buffer revision.",
            ),
            {"model": "gemini-2.5-flash"},
        ),
    )
    gen2 = client.post(
        "/api/v1/study-plans/generate",
        json={
            "syllabus_version_id": str(sv.id),
            "title": "DBMS Balanced Plan",
            "daily_study_hours": 3.0,
            "start_date": start.isoformat(),
            "target_completion_date": (start + timedelta(days=14)).isoformat(),
            "preferred_language": "en",
            "difficulty_preference": "balanced",
            "use_ai_tips": True,
        },
        headers=owner_h,
    )
    assert gen2.status_code == 201, gen2.text
    p2 = gen2.json()
    assert p2["generation_meta_json"]["ai_advice_status"] == "generated"
    assert p2["generation_meta_json"]["ai_tips"]["pacing_summary"].startswith("Focus on")

    plan_id = p1["id"]

    # 3. IDOR protection: other student CANNOT read, edit, delete, or modify tasks
    assert client.get(f"/api/v1/study-plans/{plan_id}", headers=other_h).status_code == 404
    assert (
        client.patch(
            f"/api/v1/study-plans/{plan_id}", json={"title": "Hacked"}, headers=other_h
        ).status_code
        == 404
    )
    assert client.delete(f"/api/v1/study-plans/{plan_id}", headers=other_h).status_code == 404
    assert (
        client.patch(
            f"/api/v1/study-plans/{plan_id}/tasks/{t1_task['id']}",
            json={"is_completed": True},
            headers=other_h,
        ).status_code
        == 404
    )

    # 4. Owner edits plan settings -> version bumped & manual_edits_count incremented
    upd_plan = client.patch(
        f"/api/v1/study-plans/{plan_id}",
        json={"title": "DBMS Sprint Adjusted", "daily_study_hours": 2.5},
        headers=owner_h,
    )
    assert upd_plan.status_code == 200
    assert upd_plan.json()["version_number"] == 2
    assert upd_plan.json()["generation_meta_json"]["manual_edits_count"] == 1

    # 5. Owner adds manual task, reschedules, completes, and checks progress stats
    add_task = client.post(
        f"/api/v1/study-plans/{plan_id}/tasks",
        json={
            "topic_id": str(t2.id),
            "task_type": "practice",
            "scheduled_date": (start + timedelta(days=8)).isoformat(),
            "estimated_minutes": 40,
            "notes": "Solve 5 join queries",
        },
        headers=owner_h,
    )
    assert add_task.status_code == 201
    added = next(tk for tk in add_task.json()["tasks"] if tk["notes"] == "Solve 5 join queries")
    assert added["week_number"] == 2
    assert added["is_student_edited"] is True

    done_resp = client.patch(
        f"/api/v1/study-plans/{plan_id}/tasks/{added['id']}",
        json={"is_completed": True},
        headers=owner_h,
    )
    assert done_resp.status_code == 200
    assert done_resp.json()["completed_tasks"] == 1
    assert done_resp.json()["completion_percent"] > 0

    # Delete task & delete plan
    del_tk = client.delete(f"/api/v1/study-plans/{plan_id}/tasks/{added['id']}", headers=owner_h)
    assert del_tk.status_code == 204
    assert client.delete(f"/api/v1/study-plans/{plan_id}", headers=owner_h).status_code == 204
    assert client.get(f"/api/v1/study-plans/{plan_id}", headers=owner_h).status_code == 404

    # Invalid date range rejected
    bad_dates = client.post(
        "/api/v1/study-plans/generate",
        json={
            "syllabus_version_id": str(sv.id),
            "title": "Bad Dates",
            "daily_study_hours": 2.0,
            "start_date": (start + timedelta(days=5)).isoformat(),
            "target_completion_date": start.isoformat(),
        },
        headers=owner_h,
    )
    assert bad_dates.status_code == 422


def test_private_syllabus_planner_and_progress_isolation(
    client: TestClient, db: Session
) -> None:
    owner, owner_h = _make_user(db, "student")
    stranger, stranger_h = _make_user(db, "student")
    priv = _seed_academic_context(db, visibility="private_user", owner_user_id=owner.id)
    sv: SyllabusVersion = priv["sv"]  # type: ignore[assignment]
    t1 = priv["topics"][0]  # type: ignore[index]

    # Stranger blocked from generating plan or writing progress on owner's private syllabus
    denied_plan = client.post(
        "/api/v1/study-plans/generate",
        json={
            "syllabus_version_id": str(sv.id),
            "title": "Sneak Plan",
            "daily_study_hours": 2.0,
            "start_date": date.today().isoformat(),
            "target_completion_date": (date.today() + timedelta(days=7)).isoformat(),
        },
        headers=stranger_h,
    )
    assert denied_plan.status_code == 404

    denied_prog = client.put(
        "/api/v1/progress",
        json={
            "syllabus_version_id": str(sv.id),
            "topic_id": str(t1.id),
            "status": "in_progress",
            "completion_percent": 50,
        },
        headers=stranger_h,
    )
    assert denied_prog.status_code == 404

    # Owner succeeds
    ok_prog = client.put(
        "/api/v1/progress",
        json={
            "syllabus_version_id": str(sv.id),
            "topic_id": str(t1.id),
            "status": "in_progress",
            "completion_percent": 50,
        },
        headers=owner_h,
    )
    assert ok_prog.status_code == 200
