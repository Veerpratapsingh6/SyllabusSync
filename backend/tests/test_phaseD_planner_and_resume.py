"""Phase D tests: persistent dashboard, resume without quota, weekly planner & progress sync."""

import uuid
from collections.abc import Generator
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.core.security import create_access_token, hash_password
from app.database import engine, get_db
from app.main import create_app
from app.models.academic import Semester, Subject, SyllabusVersion, Topic, Unit
from app.models.learning_path import (
    ResourceGenerationRun,
    ResourceGenerationSubjectItem,
    SubjectPlaylistCandidate,
    TopicResourceRecommendation,
    UserSelectedSubject,
)
from app.models.ops import BackgroundJob
from app.models.planner import StudyPlan, StudyPlanSubject, StudyPlanTask, UserProgress
from app.models.resource import Playlist, Resource
from app.models.user import User
from app.services import learning_path_service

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
    monkeypatch.setattr(get_settings(), "rate_limit_enabled", False)
    app = create_app()

    def _override_db() -> Generator[Session, None, None]:
        yield db

    app.dependency_overrides[get_db] = _override_db
    with TestClient(app) as tc:
        yield tc
    app.dependency_overrides.clear()


def _make_user(db: Session) -> tuple[User, dict[str, str]]:
    user = User(
        email=f"pd-{uuid.uuid4().hex[:8]}@example.edu",
        password_hash=hash_password("StrongPass@2026!"),
        full_name="PhaseD Student",
        role="student",
        preferred_language="en",
        is_active=True,
    )
    db.add(user)
    db.flush()
    token, _ = create_access_token(user_id=user.id, role=user.role, session_id=uuid.uuid4())
    return user, {"Authorization": f"Bearer {token}", "Origin": ALLOWED_ORIGIN}


def _make_private_syllabus(
    db: Session, user: User, label: str = "Sem3 v1"
) -> tuple[SyllabusVersion, list[Subject], list[Topic]]:
    sv = SyllabusVersion(
        owner_user_id=user.id,
        visibility="private_user",
        version_label=label,
        effective_year=2026,
        approval_status="draft",
    )
    db.add(sv)
    db.flush()
    sem = Semester(
        syllabus_version_id=sv.id, semester_number=3, label="Semester 3", display_order=3
    )
    db.add(sem)
    db.flush()

    subjects: list[Subject] = []
    all_topics: list[Topic] = []
    for code, title, t_names in [
        ("CS301", "Data Structures", ["Arrays", "Trees", "Graphs"]),
        ("MA201", "Mathematics I", ["Calculus", "Matrices"]),
    ]:
        s = Subject(semester_id=sem.id, code=code, title=title, credits=Decimal("4.0"))
        db.add(s)
        db.flush()
        u = Unit(subject_id=s.id, unit_number=1, title=f"Unit 1 {title}")
        db.add(u)
        db.flush()
        for idx, tname in enumerate(t_names):
            t = Topic(
                unit_id=u.id,
                title=tname,
                canonical_title=tname.lower(),
                estimated_minutes=60,
                display_order=idx,
            )
            db.add(t)
            db.flush()
            all_topics.append(t)
        subjects.append(s)
    return sv, subjects, all_topics


def test_dashboard_setup_states_and_resume_without_regeneration_or_quota(
    client: TestClient, db: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    user, headers = _make_user(db)
    user_b, headers_b = _make_user(db)

    # 1. No syllabus uploaded
    d0 = client.get("/api/v1/dashboard", headers=headers)
    assert d0.status_code == 200
    assert d0.json()["setup_state"] == "no_syllabus_uploaded"

    # 2. Syllabus uploaded / created, no subjects selected
    sv1, subjs1, topics1 = _make_private_syllabus(db, user, label="Syllabus v1")
    d1 = client.get("/api/v1/dashboard", headers=headers).json()
    assert d1["setup_state"] == "syllabus_uploaded_no_selection"
    assert len(d1["saved_syllabi"]) == 1

    # 3. Subjects selected, no resources generated yet
    db.add(
        UserSelectedSubject(
            user_id=user.id, syllabus_version_id=sv1.id, subject_id=subjs1[0].id, priority_order=0
        )
    )
    db.add(
        UserSelectedSubject(
            user_id=user.id, syllabus_version_id=sv1.id, subject_id=subjs1[1].id, priority_order=1
        )
    )
    db.flush()
    d2 = client.get("/api/v1/dashboard", headers=headers).json()
    assert d2["setup_state"] == "subjects_selected_no_resources"
    assert len(d2["saved_subjects"]) == 2

    # 4. Seed existing Phase C completed run + primary playlist + mapped video
    tag = uuid.uuid4().hex[:8]
    pl_res = Resource(
        resource_type="youtube_playlist",
        title="Existing Saved DSA Playlist",
        url=f"https://www.youtube.com/playlist?list=PL{tag}",
        canonical_url=f"https://www.youtube.com/playlist?list=PL{tag}",
        external_provider="youtube",
        external_id=f"PL{tag}",
        language="en",
        cost_type="free",
        legal_link_type="official_free",
        metadata_source="youtube_api",
    )
    db.add(pl_res)
    db.flush()
    db.add(
        Playlist(
            resource_id=pl_res.id,
            channel_title="Saved Channel",
            video_count=10,
            sync_status="synced",
        )
    )
    vid_res = Resource(
        resource_type="youtube_video",
        title="Arrays Lecture",
        url=f"https://www.youtube.com/watch?v=v{tag}12",
        canonical_url=f"https://www.youtube.com/watch?v=v{tag}12",
        external_provider="youtube",
        external_id=f"v{tag}12",
        language="en",
        cost_type="free",
        legal_link_type="official_free",
        metadata_source="youtube_api",
    )
    db.add(vid_res)
    db.flush()

    run = ResourceGenerationRun(
        user_id=user.id,
        syllabus_version_id=sv1.id,
        preferred_language="en",
        status="completed",
        total_subjects=1,
        completed_subjects=1,
        completed_at=datetime.now(UTC),
    )
    db.add(run)
    db.flush()
    db.add(
        ResourceGenerationSubjectItem(
            run_id=run.id,
            subject_id=subjs1[0].id,
            status="completed",
            stage="completed",
            primary_playlist_resource_id=pl_res.id,
            completed_at=datetime.now(UTC),
        )
    )
    db.add(
        SubjectPlaylistCandidate(
            user_id=user.id,
            syllabus_version_id=sv1.id,
            subject_id=subjs1[0].id,
            preferred_language="en",
            generation_run_id=run.id,
            playlist_resource_id=pl_res.id,
            is_primary=True,
            rank_position=1,
            coverage_score=Decimal("80.00"),
            language_match=True,
        )
    )
    db.add(
        TopicResourceRecommendation(
            user_id=user.id,
            syllabus_version_id=sv1.id,
            subject_id=subjs1[0].id,
            topic_id=topics1[0].id,
            preferred_language="en",
            generation_run_id=run.id,
            role="primary",
            discovery_status="candidate_found_unverified",
            resource_id=pl_res.id,
            video_resource_id=vid_res.id,
            timestamp_start_sec=120,
            match_score=Decimal("0.750"),
            match_reason="Saved chapter match",
        )
    )
    db.flush()

    # Uploading a second syllabus version preserves the first syllabus & its saved learning path.
    sv2, _subjs2, _ = _make_private_syllabus(db, user, label="Syllabus v2")
    d3 = client.get("/api/v1/dashboard", headers=headers).json()
    assert len(d3["saved_syllabi"]) == 2
    assert {s["version_label"] for s in d3["saved_syllabi"]} == {"Syllabus v1", "Syllabus v2"}
    assert d3["setup_state"] == "learning_path_ready"

    # Reopening existing learning path MUST NOT call YouTube API, consume quota, or create jobs!
    def _must_not_call(*_a, **_kw):
        raise AssertionError("YouTube API must NOT be called when resuming a saved learning path!")

    monkeypatch.setattr(learning_path_service.youtube_client, "search_resources", _must_not_call)
    jobs_before = db.execute(select(func.count(BackgroundJob.id))).scalar_one()

    lp = client.get(f"/api/v1/learning-paths/subjects/{subjs1[0].id}?lang=en", headers=headers)
    assert lp.status_code == 200
    body = lp.json()
    assert body["primary_playlist"]["playlist_resource_id"] == str(pl_res.id)
    assert body["playback_tracking_supported"] is False
    assert "playback position" in body["playback_tracking_note"].lower()
    jobs_after = db.execute(select(func.count(BackgroundJob.id))).scalar_one()
    assert jobs_after == jobs_before

    # IDOR: user_b cannot read user's saved subjects or learning path
    saved_b = client.get("/api/v1/learning-paths/subjects", headers=headers_b).json()
    assert saved_b == []
    assert (
        client.get(f"/api/v1/learning-paths/subjects/{subjs1[0].id}", headers=headers_b).status_code
        == 404
    )
    assert user_b.id is not None
    assert sv2.id is not None


def test_weekly_multisubject_planner_completed_exclusion_and_progress_sync(
    client: TestClient, db: Session
) -> None:
    user, headers = _make_user(db)
    _other, other_headers = _make_user(db)
    sv, subjects, topics = _make_private_syllabus(db, user)
    t_arrays, t_trees, t_graphs = topics[0], topics[1], topics[2]

    # Mark Arrays completed & add personal note via PUT /progress
    prog_res = client.put(
        "/api/v1/progress",
        json={
            "syllabus_version_id": str(sv.id),
            "topic_id": str(t_arrays.id),
            "status": "completed",
            "completion_percent": 100,
            "personal_notes": "Reviewed dynamic array resizing.",
        },
        headers=headers,
    )
    assert prog_res.status_code == 200

    # Invalid target date and invalid study day rejected
    today = date.today()
    bad_date = client.post(
        "/api/v1/study-plans/generate",
        json={
            "syllabus_version_id": str(sv.id),
            "title": "Bad Date Plan",
            "daily_study_hours": 2,
            "start_date": today.isoformat(),
            "target_completion_date": (today - timedelta(days=2)).isoformat(),
            "use_ai_tips": False,
        },
        headers=headers,
    )
    assert bad_date.status_code == 422

    bad_day = client.post(
        "/api/v1/study-plans/generate",
        json={
            "syllabus_version_id": str(sv.id),
            "title": "Bad Day Plan",
            "daily_study_hours": 2,
            "study_days_of_week": [7],
            "start_date": today.isoformat(),
            "target_completion_date": (today + timedelta(days=14)).isoformat(),
            "use_ai_tips": False,
        },
        headers=headers,
    )
    assert bad_day.status_code == 422

    # Generate multi-subject weekly plan on Mon/Wed/Fri ONLY excluding completed Arrays!
    gen = client.post(
        "/api/v1/study-plans/generate",
        json={
            "syllabus_version_id": str(sv.id),
            "subject_ids": [str(subjects[0].id), str(subjects[1].id)],
            "title": "Midterm Multi-Subject Plan",
            "daily_study_hours": 2,
            "hours_mode": "weekly",
            "weekly_study_hours": 9,
            "study_days_of_week": [0, 2, 4],
            "start_date": today.isoformat(),
            "target_completion_date": (today + timedelta(days=28)).isoformat(),
            "include_revision_and_buffer": False,
            "exclude_completed_topics": True,
            "use_ai_tips": False,
        },
        headers=headers,
    )
    assert gen.status_code == 201, gen.text
    plan = gen.json()
    plan_id = plan["id"]
    assert plan["hours_mode"] == "weekly"
    assert set(plan["subject_codes"]) == {"CS301", "MA201"}
    assert len(plan["tasks"]) == 4  # 5 total - 1 completed Arrays!
    assert all(tk["topic_id"] != str(t_arrays.id) for tk in plan["tasks"])
    for tk in plan["tasks"]:
        sched = date.fromisoformat(tk["scheduled_date"])
        assert sched.weekday() in {0, 2, 4}

    # Verify StudyPlanSubject join rows persisted
    sps = (
        db.execute(
            select(StudyPlanSubject).where(StudyPlanSubject.study_plan_id == uuid.UUID(plan_id))
        )
        .scalars()
        .all()
    )
    assert len(sps) == 2

    # 3-state task lifecycle: pending -> in_progress -> completed -> pending (reopen)
    trees_task = next(tk for tk in plan["tasks"] if tk["topic_id"] == str(t_trees.id))
    r_ip = client.patch(
        f"/api/v1/study-plans/{plan_id}/tasks/{trees_task['id']}",
        json={"task_status": "in_progress"},
        headers=headers,
    )
    assert r_ip.status_code == 200
    t_row = db.get(StudyPlanTask, uuid.UUID(trees_task["id"]))
    assert t_row.task_status == "in_progress"
    assert t_row.is_completed is False

    # Save personal note on Trees first, then complete task and confirm note preserved!
    client.put(
        "/api/v1/progress",
        json={
            "syllabus_version_id": str(sv.id),
            "topic_id": str(t_trees.id),
            "status": "in_progress",
            "completion_percent": 50,
            "personal_notes": "Practice AVL rotations",
        },
        headers=headers,
    )
    r_done = client.patch(
        f"/api/v1/study-plans/{plan_id}/tasks/{trees_task['id']}",
        json={"task_status": "completed"},
        headers=headers,
    )
    assert r_done.status_code == 200
    db.refresh(t_row)
    assert t_row.task_status == "completed"
    assert t_row.is_completed is True
    prog_trees = db.execute(
        select(UserProgress).where(
            UserProgress.user_id == user.id, UserProgress.topic_id == t_trees.id
        )
    ).scalar_one()
    assert prog_trees.status == "completed"
    assert prog_trees.personal_notes == "Practice AVL rotations"

    # Editing plan settings preserves completed task!
    r_edit = client.patch(
        f"/api/v1/study-plans/{plan_id}",
        json={"title": "Updated Plan Title", "weekly_study_hours": 12},
        headers=headers,
    )
    assert r_edit.status_code == 200
    assert r_edit.json()["completed_tasks"] == 1
    assert r_edit.json()["title"] == "Updated Plan Title"

    # Reschedule Graphs task into the past -> shows up in overdue view & dashboard!
    graphs_task = next(tk for tk in plan["tasks"] if tk["topic_id"] == str(t_graphs.id))
    client.patch(
        f"/api/v1/study-plans/{plan_id}/tasks/{graphs_task['id']}",
        json={"scheduled_date": (today - timedelta(days=3)).isoformat()},
        headers=headers,
    )
    overdue_tasks = client.get(
        f"/api/v1/study-plans/{plan_id}/tasks?view=overdue", headers=headers
    ).json()
    assert len(overdue_tasks) == 1
    assert overdue_tasks[0]["topic_id"] == str(t_graphs.id)

    dash = client.get("/api/v1/dashboard", headers=headers).json()
    assert len(dash["overdue_tasks"]) == 1

    # Reopening completed task sets status back to pending / not_started
    r_reopen = client.patch(
        f"/api/v1/study-plans/{plan_id}/tasks/{trees_task['id']}",
        json={"task_status": "pending"},
        headers=headers,
    )
    assert r_reopen.status_code == 200
    db.refresh(t_row)
    assert t_row.is_completed is False
    assert t_row.task_status == "pending"

    # Completed Arrays note persists in learning-path read
    lp = client.get(f"/api/v1/learning-paths/subjects/{subjects[0].id}", headers=headers).json()
    arrays_out = next(t for t in lp["units"][0]["topics"] if t["topic_id"] == str(t_arrays.id))
    assert arrays_out["progress_status"] == "completed"
    assert arrays_out["personal_notes"] == "Reviewed dynamic array resizing."

    # IDOR: other user cannot read/edit/delete this study plan
    assert client.get(f"/api/v1/study-plans/{plan_id}", headers=other_headers).status_code == 404
    assert (
        client.patch(
            f"/api/v1/study-plans/{plan_id}", json={"title": "Hack"}, headers=other_headers
        ).status_code
        == 404
    )
    assert client.delete(f"/api/v1/study-plans/{plan_id}", headers=other_headers).status_code == 404
    assert db.get(StudyPlan, uuid.UUID(plan_id)) is not None
