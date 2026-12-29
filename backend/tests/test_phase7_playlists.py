"""Phase 7 tests: playlist sync, comparison, combine engine, evaluation, RBAC, and IDOR."""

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
from app.integrations import youtube_client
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
from app.models.ops import ApiQuotaUsage, BackgroundJob
from app.models.planner import UserProgress
from app.models.resource import Playlist, Resource, ResourceTopic
from app.models.user import User
from app.schemas.coverage import CoverageLLMVerdict
from app.services import playlist_service, quota_service, transcript_service
from app.services.ai import coverage_analysis_service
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
        email=f"{role}-{uuid.uuid4().hex[:8]}@example.edu",
        full_name=f"Phase7 {role.title()}",
        password_hash=hash_password("Str0ng!Pass#2026"),
        role=role,
        is_active=True,
    )
    db.add(user)
    db.flush()
    token, _ = create_access_token(user_id=user.id, role=user.role, session_id=uuid.uuid4())
    return user, {"Authorization": f"Bearer {token}", "Origin": ALLOWED_ORIGIN}


def _seed_subject(
    db: Session,
    *,
    visibility: str = "public_official",
    owner_user_id: uuid.UUID | None = None,
) -> dict[str, object]:
    suf = uuid.uuid4().hex[:6]
    univ = University(name=f"Univ {suf}", slug=f"univ-{suf}")
    db.add(univ)
    db.flush()
    prog = Programme(
        university_id=univ.id, name="B.Tech", code=f"BT{suf}", degree_level="undergraduate"
    )
    db.add(prog)
    db.flush()
    reg = AcademicRegulation(
        university_id=univ.id, programme_id=prog.id, name="R24", effective_from_year=2024
    )
    db.add(reg)
    db.flush()
    sv = SyllabusVersion(
        academic_regulation_id=reg.id if visibility == "public_official" else None,
        owner_user_id=owner_user_id,
        version_label="v1",
        visibility=visibility,
        approval_status="approved" if visibility == "public_official" else "draft",
    )
    db.add(sv)
    db.flush()
    sem = Semester(syllabus_version_id=sv.id, semester_number=4, label="Semester 4")
    db.add(sem)
    db.flush()
    subj = Subject(semester_id=sem.id, code=f"CS{suf}", title="DBMS", credits=4)
    db.add(subj)
    db.flush()
    unit = Unit(subject_id=subj.id, unit_number=1, title="Core Concepts")
    db.add(unit)
    db.flush()
    t1 = Topic(
        unit_id=unit.id,
        title="Database Normalization",
        canonical_title="database normalization",
        description="1NF, 2NF, 3NF, BCNF.",
        display_order=1,
    )
    t2 = Topic(
        unit_id=unit.id,
        title="Distributed Two-Phase Commit",
        canonical_title="distributed two-phase commit",
        description="Atomic commitment protocol across nodes.",
        display_order=2,
    )
    t3 = Topic(
        unit_id=unit.id,
        title="Query Optimization",
        canonical_title="query optimization",
        description="Cost-based execution plans.",
        display_order=3,
    )
    db.add_all([t1, t2, t3])
    db.flush()
    return {"sv": sv, "subject": subj, "t1": t1, "t2": t2, "t3": t3}


def _make_playlist(
    db: Session, *, title: str, language: str = "en", cost_type: str = "free"
) -> Resource:
    pid = f"PL{uuid.uuid4().hex[:10]}"
    res = Resource(
        resource_type="youtube_playlist",
        title=title,
        url=f"https://www.youtube.com/playlist?list={pid}",
        canonical_url=f"https://www.youtube.com/playlist?list={pid}",
        external_provider="youtube",
        external_id=pid,
        language=language,
        cost_type=cost_type,
        legal_link_type="official_free" if cost_type == "free" else "publisher_purchase",
        metadata_source="youtube_api",
    )
    db.add(res)
    db.flush()
    db.add(Playlist(resource_id=res.id, channel_title="Test Channel", sync_status="synced"))
    db.flush()
    return res


def _make_video(
    db: Session,
    *,
    title: str,
    duration_seconds: int = 900,
    caption_flag: str = "false",
    description: str | None = None,
) -> Resource:
    vid = f"V{uuid.uuid4().hex[:10]}"
    res = Resource(
        resource_type="youtube_video",
        title=title,
        description=description,
        url=f"https://www.youtube.com/watch?v={vid}",
        canonical_url=f"https://www.youtube.com/watch?v={vid}",
        external_provider="youtube",
        external_id=vid,
        language="en",
        cost_type="free",
        duration_seconds=duration_seconds,
        legal_link_type="official_free",
        metadata_json={"has_caption_metadata": caption_flag},
        metadata_source="youtube_api",
    )
    db.add(res)
    db.flush()
    return res


def test_playlist_sync_worker_rbac_and_quota_guard(
    client: TestClient, db: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    student, student_h = _make_user(db, "student")
    contrib, contrib_h = _make_user(db, "contributor")

    # Reject invalid non-YouTube playlist URL
    bad_url = client.post(
        "/api/v1/playlists/sync",
        json={"playlist_url": "https://example.org/not-a-playlist"},
        headers=student_h,
    )
    assert bad_url.status_code == 400

    # Mock upstream official YouTube API responses only (no network)
    monkeypatch.setattr(
        youtube_client,
        "fetch_playlist_details",
        lambda _db, playlist_id: {
            "id": playlist_id,
            "snippet": {
                "title": "DBMS Complete Series",
                "description": "University DBMS playlist",
                "channelTitle": "CS Lectures",
                "channelId": "UC_TEST",
            },
            "contentDetails": {"itemCount": 2},
        },
    )
    monkeypatch.setattr(
        youtube_client,
        "fetch_playlist_items",
        lambda _db, playlist_id, max_pages=3: [
            {"contentDetails": {"videoId": "vid_001"}},
            {"contentDetails": {"videoId": "vid_002"}},
        ],
    )
    monkeypatch.setattr(
        youtube_client,
        "fetch_videos_metadata",
        lambda _db, video_ids: [
            {
                "id": "vid_001",
                "snippet": {"title": "Normalization 1NF-BCNF", "channelTitle": "CS Lectures"},
                "contentDetails": {"duration": "PT20M", "caption": "true"},
            },
            {
                "id": "vid_002",
                "snippet": {"title": "SQL Joins", "channelTitle": "CS Lectures"},
                "contentDetails": {"duration": "PT15M", "caption": "false"},
            },
        ],
    )

    sync_resp = client.post(
        "/api/v1/playlists/sync",
        json={"playlist_url": "https://www.youtube.com/playlist?list=PLTESTSYNC12345"},
        headers=student_h,
    )
    assert sync_resp.status_code == 200, sync_resp.text
    pl = sync_resp.json()["playlist"]
    assert pl["video_count"] == 2
    assert pl["total_duration_seconds"] == 2100
    assert pl["caption_ready_count"] == 1
    assert pl["transcript_ready_count"] == 0
    assert pl["sync_status"] == "synced"

    # Detail endpoint lists ordered videos
    det = client.get(f"/api/v1/playlists/{pl['resource_id']}")
    assert det.status_code == 200
    assert [v["position"] for v in det.json()["videos"]] == [1, 2]

    # Attach video RBAC: student denied, contributor allowed
    extra_vid = _make_video(db, title="Transactions ACID", duration_seconds=600)
    attach_denied = client.post(
        f"/api/v1/playlists/{pl['resource_id']}/videos",
        json={"video_resource_id": str(extra_vid.id), "position": 3},
        headers=student_h,
    )
    assert attach_denied.status_code == 403
    attach_ok = client.post(
        f"/api/v1/playlists/{pl['resource_id']}/videos",
        json={"video_resource_id": str(extra_vid.id), "position": 3},
        headers=contrib_h,
    )
    assert attach_ok.status_code == 200
    assert attach_ok.json()["video_count"] == 3

    # Enqueue async sync_playlist job and verify worker dispatch
    q_resp = client.post(
        "/api/v1/playlists/sync",
        json={
            "playlist_url": "https://www.youtube.com/playlist?list=PLTESTSYNC12345",
            "async_job": True,
        },
        headers=student_h,
    )
    assert q_resp.status_code == 200
    assert q_resp.json()["queued"] is True
    job = db.get(BackgroundJob, uuid.UUID(q_resp.json()["job"]["id"]))
    assert job is not None and job.job_type == "sync_playlist"
    ok, err = worker_handlers.dispatch_job(db, job)
    assert ok is True and err is None

    # Quota exhaustion guard (isolated inside rolled-back test tx)
    today = quota_service.today_pt()
    db.query(ApiQuotaUsage).filter(
        ApiQuotaUsage.provider == "youtube_general",
        ApiQuotaUsage.usage_date == today,
    ).delete(synchronize_session=False)
    db.add(
        ApiQuotaUsage(
            provider="youtube_general",
            usage_date=today,
            units_used=10000,
            soft_limit=8000,
            hard_limit=10000,
        )
    )
    db.flush()
    monkeypatch.setattr(
        youtube_client,
        "fetch_playlist_details",
        lambda d, playlist_id: quota_service.consume_quota(
            d, provider="youtube_general", units=1, hard_limit=10000
        ),
    )
    with pytest.raises(AppError) as q_exc:
        playlist_service.sync_playlist_from_youtube(
            db,
            actor=contrib,
            playlist_url="https://www.youtube.com/playlist?list=PLQUOTATEST9999",
        )
    assert q_exc.value.code == "PROVIDER_QUOTA_EXCEEDED"


def test_evidence_based_comparison_combine_plan_and_progress_isolation(
    client: TestClient, db: Session
) -> None:
    student, student_h = _make_user(db, "student")
    admin, _ = _make_user(db, "admin")
    tree = _seed_subject(db)
    subj: Subject = tree["subject"]  # type: ignore[assignment]
    sv: SyllabusVersion = tree["sv"]  # type: ignore[assignment]
    t1: Topic = tree["t1"]  # type: ignore[assignment]
    t2: Topic = tree["t2"]  # type: ignore[assignment]
    t3: Topic = tree["t3"]  # type: ignore[assignment]

    # Seed independent student progress row (MUST NOT change)
    prog = UserProgress(
        user_id=student.id,
        syllabus_version_id=sv.id,
        topic_id=t1.id,
        status="completed",
        completion_percent=100,
    )
    db.add(prog)
    db.flush()

    pl_a = _make_playlist(db, title="Playlist A (Verified Transcripts)", language="en")
    pl_b = _make_playlist(db, title="Playlist B (Chapters & Title Only)", language="hi")

    vid_a1 = _make_video(
        db, title="Normalization Complete", duration_seconds=1200, caption_flag="true"
    )
    vid_b1 = _make_video(
        db,
        title="Query Optimization Complete",  # Title ONLY -> must remain UNKNOWN!
        duration_seconds=900,
        caption_flag="false",
        description="00:00 Intro\n05:00 Database Normalization 1NF 2NF\n",
    )
    playlist_service.add_video_to_playlist(
        db, playlist_resource_id=pl_a.id, video_resource_id=vid_a1.id, position=1
    )
    playlist_service.add_video_to_playlist(
        db, playlist_resource_id=pl_b.id, video_resource_id=vid_b1.id, position=1
    )

    # Playlist A video has verified Tier-1 transcript covering t1, NOT covering t2
    tx_a = transcript_service.submit_transcript(
        db,
        resource_id=vid_a1.id,
        actor=admin,
        source_type="creator_oauth_caption",
        fmt="vtt",
        language="en",
        content=(
            "WEBVTT\n\n"
            "00:02:00.000 --> 00:10:00.000\n"
            "Database Normalization 1NF 2NF 3NF BCNF proofs.\n"
        ),
    )
    assert tx_a.verification_status == "verified"

    ev_a1 = coverage_analysis_service.analyze_topic_resource(
        db,
        topic_id=t1.id,
        resource_id=vid_a1.id,
        llm_analyzer=lambda *_: (
            CoverageLLMVerdict(
                ai_coverage_status="fully_covered",
                ai_confidence_score=0.94,
                coverage_reason_code="FULL_TRANSCRIPT_MATCH",
                explanation="Covers 1NF through BCNF with proofs.",
                matched_chunk_index=0,
            ),
            "test-v1",
        ),
    )
    coverage_analysis_service.verify_coverage_evidence(
        db, evidence_id=ev_a1.id, actor=admin, human_status="confirmed"
    )

    # Both playlists confirm t2 absent via inspectable evidence -> t2 in missing_topics!
    tx_b = transcript_service.submit_transcript(
        db,
        resource_id=vid_b1.id,
        actor=admin,
        source_type="creator_oauth_caption",
        fmt="plain",
        language="hi",
        content="Only relational algebra basics covered here.",
    )
    assert tx_b.verification_status == "verified"

    for v in (vid_a1, vid_b1):
        coverage_analysis_service.analyze_topic_resource(
            db,
            topic_id=t2.id,
            resource_id=v.id,
            llm_analyzer=lambda *_: (
                CoverageLLMVerdict(
                    ai_coverage_status="missing",
                    ai_confidence_score=0.9,
                    coverage_reason_code="ABSENT_FROM_TRANSCRIPT",
                    explanation="Two-phase commit is absent from the full transcript.",
                    matched_chunk_index=0,
                ),
                "test-v1",
            ),
        )

    # Run comparison API
    resp = client.post(
        "/api/v1/playlists/compare",
        json={
            "subject_id": str(subj.id),
            "playlist_resource_ids": [str(pl_a.id), str(pl_b.id)],
        },
        headers=student_h,
    )
    assert resp.status_code == 200, resp.text
    data = resp.json()
    assert data["total_topics"] == 3

    # t2 is confirmed missing; t3 (no evidence, even with matching video title!) is UNKNOWN
    assert [m["topic_id"] for m in data["missing_topics"]] == [str(t2.id)]
    assert [u["topic_id"] for u in data["unknown_topics"]] == [str(t3.id)]

    # Combine plan chooses Playlist A for t1 with exact video & timestamp
    assert len(data["combine_plan"]) == 1
    step = data["combine_plan"][0]
    assert step["topic_id"] == str(t1.id)
    assert step["chosen_playlist_resource_id"] == str(pl_a.id)
    assert step["chosen_video_resource_id"] == str(vid_a1.id)
    assert step["timestamp_start_sec"] == 120
    assert step["source_origin"] == "verified_human"

    # Student progress plane untouched & reported separately
    assert data["student_progress_counts"]["completed"] == 1
    db.refresh(prog)
    assert prog.status == "completed"
    assert prog.completion_percent == 100

    # Invalid count (< 2 playlists) rejected cleanly
    too_few = client.post(
        "/api/v1/playlists/compare",
        json={"subject_id": str(subj.id), "playlist_resource_ids": [str(pl_a.id)]},
        headers=student_h,
    )
    assert too_few.status_code == 422


def test_private_syllabus_access_saved_comparison_idor_and_resource_evaluation(
    client: TestClient, db: Session
) -> None:
    owner, owner_h = _make_user(db, "student")
    other, other_h = _make_user(db, "student")
    priv = _seed_subject(db, visibility="private_user", owner_user_id=owner.id)
    subj: Subject = priv["subject"]  # type: ignore[assignment]
    t1: Topic = priv["t1"]  # type: ignore[assignment]
    pl1 = _make_playlist(db, title="Private Comp PL1")
    pl2 = _make_playlist(db, title="Private Comp PL2")

    # Other student cannot compare against owner's private syllabus
    hidden = client.post(
        "/api/v1/playlists/compare",
        json={
            "subject_id": str(subj.id),
            "playlist_resource_ids": [str(pl1.id), str(pl2.id)],
        },
        headers=other_h,
    )
    assert hidden.status_code == 404

    # Owner saves comparison
    saved = client.post(
        "/api/v1/comparisons",
        json={
            "subject_id": str(subj.id),
            "name": "My DBMS Comparison",
            "playlist_resource_ids": [str(pl1.id), str(pl2.id)],
            "notes": "Compare Hindi vs English",
        },
        headers=owner_h,
    )
    assert saved.status_code == 201, saved.text
    comp_id = saved.json()["id"]

    # Other student cannot list or delete owner's saved comparison (IDOR -> 404)
    other_list = client.get("/api/v1/comparisons", headers=other_h)
    assert other_list.status_code == 200
    assert other_list.json() == []
    idor_del = client.delete(f"/api/v1/comparisons/{comp_id}", headers=other_h)
    assert idor_del.status_code == 404

    owner_del = client.delete(f"/api/v1/comparisons/{comp_id}", headers=owner_h)
    assert owner_del.status_code == 204

    # Resource evaluation separates verified metadata from AI assessments
    vid = _make_video(db, title="Title Only Paid Preview", caption_flag="true")
    vid.cost_type = "preview_only"
    vid.legal_link_type = "google_preview"
    db.add(
        ResourceTopic(
            resource_id=vid.id,
            topic_id=t1.id,
            relevance_score=Decimal("0.820"),
            mapping_origin="semantic_match",
        )
    )
    db.flush()

    ev_resp = client.get(f"/api/v1/resources/{vid.id}/evaluation")
    assert ev_resp.status_code == 200, ev_resp.text
    ev_data = ev_resp.json()
    assert ev_data["cost_type"] == "preview_only"
    assert ev_data["accessibility"]["has_caption_metadata"] is True
    assert ev_data["syllabus_alignment"]["best_evidence_tier"] == "tier3_title_metadata_only"
    assert ev_data["ai_assessment"]["is_ai_generated"] is True
    assert ev_data["verified_metadata"]["is_human_verified_resource"] is False
    assert any("title/metadata" in n.lower() for n in ev_data["notices"])
