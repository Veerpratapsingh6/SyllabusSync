"""Phase C tests: multi-subject orchestration, ranking, video mapping, evidence & supplementary."""

import uuid
from collections.abc import Generator
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.core.exceptions import AppError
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
from app.models.coverage import CoverageEvidence
from app.models.learning_path import (
    ResourceGenerationRun,
    ResourceGenerationSubjectItem,
    SubjectPlaylistCandidate,
    TopicResourceRecommendation,
    UserSelectedSubject,
)
from app.models.ops import BackgroundJob
from app.models.resource import Playlist, PlaylistVideo, Resource
from app.models.user import User
from app.services import job_queue_service, learning_path_service
from app.workers import handlers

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


def _make_user(db: Session, role: str = "student", lang: str = "en") -> tuple[User, dict[str, str]]:
    user = User(
        email=f"pc-{uuid.uuid4().hex[:8]}@example.edu",
        password_hash=hash_password("StrongPass@2026!"),
        full_name=f"PhaseC {role}",
        role=role,
        preferred_language=lang,
        is_active=True,
    )
    db.add(user)
    db.flush()
    token, _ = create_access_token(user_id=user.id, role=user.role, session_id=uuid.uuid4())
    return user, {"Authorization": f"Bearer {token}", "Origin": ALLOWED_ORIGIN}


def _make_syllabus(
    db: Session, *, owner: User | None, public: bool = False
) -> tuple[SyllabusVersion, list[Subject], dict[uuid.UUID, list[Topic]]]:
    reg_id = None
    if public:
        univ = University(
            name=f"Univ-{uuid.uuid4().hex[:6]}",
            slug=f"univ-{uuid.uuid4().hex[:6]}",
            country="India",
        )
        db.add(univ)
        db.flush()
        prog = Programme(
            university_id=univ.id,
            name="B.Tech",
            code="BT",
            degree_level="undergraduate",
            duration_years=4.0,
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
        version_label=f"PC-{uuid.uuid4().hex[:6]}",
        effective_year=2026,
        approval_status="approved" if public else "draft",
    )
    db.add(sv)
    db.flush()
    sem = Semester(
        syllabus_version_id=sv.id, semester_number=3, label="Semester 3", display_order=3
    )
    db.add(sem)
    db.flush()

    specs = [
        (
            "CS301",
            "Data Structures",
            [
                ("Binary Search Trees", ["BST"]),
                ("AVL Trees and Rotations", ["AVL"]),
                ("Quantum Topology Enigma", []),
                ("Hyperbolic Lattice Oddity", []),
            ],
        ),
        (
            "CS302",
            "Operating Systems",
            [("CPU Scheduling Algorithms", ["FCFS", "SJF"]), ("Deadlock Avoidance", [])],
        ),
        ("MA201", "Discrete Mathematics", [("Graph Theory", [])]),
    ]
    subjects: list[Subject] = []
    topics_by_subj: dict[uuid.UUID, list[Topic]] = {}
    for code, title, topic_specs in specs:
        subj = Subject(semester_id=sem.id, code=code, title=title, credits=Decimal("4.0"))
        db.add(subj)
        db.flush()
        unit = Unit(subject_id=subj.id, unit_number=1, title=f"Core {title}")
        db.add(unit)
        db.flush()
        tlist: list[Topic] = []
        for idx, (t_title, kws) in enumerate(topic_specs):
            t = Topic(
                unit_id=unit.id,
                title=t_title,
                canonical_title=t_title.lower(),
                keywords_json=kws or None,
                display_order=idx,
            )
            db.add(t)
            db.flush()
            tlist.append(t)
        subjects.append(subj)
        topics_by_subj[subj.id] = tlist
    return sv, subjects, topics_by_subj


def _make_playlist_with_videos(
    db: Session,
    *,
    title: str,
    language: str,
    videos: list[tuple[str, str | None]],
) -> tuple[Resource, Playlist, list[Resource]]:
    tag = uuid.uuid4().hex[:8]
    pl_res = Resource(
        resource_type="youtube_playlist",
        title=title,
        description=f"{title} complete lecture playlist",
        author_or_instructor="Test Channel",
        url=f"https://www.youtube.com/playlist?list=PL{tag}",
        canonical_url=f"https://www.youtube.com/playlist?list=PL{tag}",
        external_provider="youtube",
        external_id=f"PL{tag}",
        language=language,
        cost_type="free",
        legal_link_type="official_free",
        metadata_source="youtube_api",
    )
    db.add(pl_res)
    db.flush()
    pl = Playlist(
        resource_id=pl_res.id,
        channel_title="Test Channel",
        video_count=len(videos),
        sync_status="synced",
    )
    db.add(pl)
    db.flush()

    v_resources: list[Resource] = []
    for pos, (v_title, v_desc) in enumerate(videos, start=1):
        vid = f"v{uuid.uuid4().hex[:10]}"
        vr = Resource(
            resource_type="youtube_video",
            title=v_title,
            description=v_desc,
            author_or_instructor="Test Channel",
            url=f"https://www.youtube.com/watch?v={vid}",
            canonical_url=f"https://www.youtube.com/watch?v={vid}",
            external_provider="youtube",
            external_id=vid,
            language=language,
            cost_type="free",
            duration_seconds=900,
            legal_link_type="official_free",
            metadata_source="youtube_api",
        )
        db.add(vr)
        db.flush()
        db.add(PlaylistVideo(playlist_id=pl.id, video_resource_id=vr.id, position=pos))
        v_resources.append(vr)
    db.flush()
    return pl_res, pl, v_resources


def test_generate_orchestration_idempotency_auth_idor_and_partial_enqueue(
    client: TestClient, db: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    user_a, headers_a = _make_user(db)
    _user_b, headers_b = _make_user(db)
    sv, subjects, _ = _make_syllabus(db, owner=user_a)

    # Unauthenticated blocked
    assert (
        client.post(
            "/api/v1/learning-paths/generate",
            json={"syllabus_version_id": str(sv.id)},
            headers={"Origin": ALLOWED_ORIGIN},
        ).status_code
        == 401
    )
    # IDOR blocked
    assert (
        client.post(
            "/api/v1/learning-paths/generate",
            json={"syllabus_version_id": str(sv.id)},
            headers=headers_b,
        ).status_code
        == 404
    )
    # Zero persisted selections rejected
    assert (
        client.post(
            "/api/v1/learning-paths/generate",
            json={"syllabus_version_id": str(sv.id)},
            headers=headers_a,
        ).status_code
        == 400
    )

    # Persist 2 selected subjects (CS301, CS302); leave MA201 unselected
    db.add(
        UserSelectedSubject(
            user_id=user_a.id,
            syllabus_version_id=sv.id,
            subject_id=subjects[0].id,
            priority_order=0,
        )
    )
    db.add(
        UserSelectedSubject(
            user_id=user_a.id,
            syllabus_version_id=sv.id,
            subject_id=subjects[1].id,
            priority_order=1,
        )
    )
    db.flush()

    # Rejects arbitrary unselected subject ID MA201
    bad = client.post(
        "/api/v1/learning-paths/generate",
        json={"syllabus_version_id": str(sv.id), "subject_ids": [str(subjects[2].id)]},
        headers=headers_a,
    )
    assert bad.status_code == 400
    assert bad.json()["error"]["code"] == "SUBJECT_NOT_SELECTED"

    # First valid generate creates 1 run + 2 independent subject items + 2 queued jobs
    r1 = client.post(
        "/api/v1/learning-paths/generate",
        json={"syllabus_version_id": str(sv.id), "preferred_language": "en"},
        headers=headers_a,
    )
    assert r1.status_code == 202, r1.text
    b1 = r1.json()
    assert b1["reused_existing_run"] is False
    assert b1["total_subjects"] == 2
    assert len(b1["items"]) == 2
    assert all(i["background_job_id"] is not None for i in b1["items"])

    # Repeated click is idempotent (reuses existing run without duplicate jobs)
    r2 = client.post(
        "/api/v1/learning-paths/generate",
        json={"syllabus_version_id": str(sv.id), "preferred_language": "en"},
        headers=headers_a,
    )
    assert r2.status_code == 202
    assert r2.json()["id"] == b1["id"]
    assert r2.json()["reused_existing_run"] is True

    # User B cannot view or retry User A's run
    assert (
        client.get(f"/api/v1/learning-paths/runs/{b1['id']}", headers=headers_b).status_code == 404
    )
    assert (
        client.post(
            f"/api/v1/learning-paths/runs/{b1['id']}/subjects/{subjects[0].id}/retry",
            headers=headers_b,
        ).status_code
        == 404
    )

    # Partial enqueue failure: simulate enqueue failure on second subject only
    real_enqueue = job_queue_service.enqueue_job
    call_n = {"n": 0}

    def _flaky_enqueue(session, **kw):
        call_n["n"] += 1
        if call_n["n"] == 2:
            raise RuntimeError("simulated queue failure")
        return real_enqueue(session, **kw)

    monkeypatch.setattr(job_queue_service, "enqueue_job", _flaky_enqueue)
    r3 = client.post(
        "/api/v1/learning-paths/generate",
        json={"syllabus_version_id": str(sv.id), "preferred_language": "hi"},
        headers=headers_a,
    )
    assert r3.status_code == 202
    b3 = r3.json()
    statuses = {i["status"] for i in b3["items"]}
    assert statuses == {"queued", "failed"}
    assert b3["failed_subjects"] == 1
    assert b3["status"] == "running"


def test_discovery_ranking_mapping_timestamps_verified_and_supplementary_pipeline(
    client: TestClient, db: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    user_en, headers_en = _make_user(db, lang="en")
    user_hi, headers_hi = _make_user(db, lang="hi")
    sv, subjects, topics_by_subj = _make_syllabus(db, owner=None, public=True)
    cs301 = subjects[0]
    t_bst, t_avl, t_nptel_gap, t_unfound = topics_by_subj[cs301.id]

    # Isolate fixture from any real live playlists persisted in staging DB.
    iso_tag = uuid.uuid4().hex[:6]
    cs301.code = f"PC{iso_tag[:4].upper()}"
    cs301.title = f"SynthStruct {iso_tag}"
    t_bst.title = f"Binary Search Trees {iso_tag}"
    t_bst.canonical_title = t_bst.title.lower()
    t_bst.keywords_json = [f"BST-{iso_tag}"]
    t_avl.title = f"AVL Trees and Rotations {iso_tag}"
    t_avl.canonical_title = t_avl.title.lower()
    t_avl.keywords_json = [f"AVL-{iso_tag}"]
    db.flush()

    # Avoid live outbound HTTP/YouTube calls
    monkeypatch.setattr(
        learning_path_service.youtube_client,
        "search_resources",
        lambda *_a, **_kw: [],
    )
    monkeypatch.setattr(
        learning_path_service.link_checker_service,
        "check_resources_batch",
        lambda *_a, **_kw: {"checked": 0, "available": 0, "unavailable": 0, "unverified": 0},
    )

    # English playlist: 1 video covers BOTH BST (verified via Tier-1 evidence!) & AVL (chapter ts!)
    pl_en, _, vids_en = _make_playlist_with_videos(
        db,
        title=f"SynthStruct {iso_tag} Complete Course English",
        language="en",
        videos=[
            (
                f"Binary Search Trees {iso_tag} and AVL Trees {iso_tag} Full Lecture",
                f"00:00 Binary Search Trees {iso_tag}\n12:30 AVL Trees and Rotations {iso_tag}",
            ),
            (
                f"Balanced Trees Binary Search Trees {iso_tag} Review",
                f"Extra walkthrough of Binary Search Trees {iso_tag}",
            ),
        ],
    )
    # Hindi playlist for user_hi isolation check
    pl_hi, _, _ = _make_playlist_with_videos(
        db,
        title=f"SynthStruct {iso_tag} Complete Course Hindi",
        language="hi",
        videos=[
            (
                f"Binary Search Trees {iso_tag} Hindi Lecture",
                f"Complete Binary Search Trees {iso_tag} and AVL Trees and Rotations {iso_tag}",
            )
        ],
    )

    # Curated NPTEL supplementary course covering t_nptel_gap (NOT inside primary playlist)
    nptel_res = Resource(
        resource_type="nptel_course",
        title="Quantum Topology Enigma NPTEL Course",
        description="Official lecture series covering Quantum Topology Enigma",
        author_or_instructor="IIT Faculty",
        url=f"https://nptel.ac.in/courses/{uuid.uuid4().hex[:8]}",
        canonical_url=f"https://nptel.ac.in/courses/{uuid.uuid4().hex[:8]}",
        external_provider="nptel",
        language="en",
        cost_type="free",
        legal_link_type="official_free",
        metadata_source="admin_seed",
        verification_status="verified",
    )
    db.add(nptel_res)
    db.flush()

    # Valid Tier-1 transcript coverage_evidence backing BST on vids_en[0]
    ev = CoverageEvidence(
        topic_id=t_bst.id,
        resource_id=pl_en.id,
        video_resource_id=vids_en[0].id,
        evidence_tier="tier1_transcript_verified",
        ai_coverage_status="fully_covered",
        coverage_reason_code="direct_transcript_explanation",
        ai_confidence_score=Decimal("0.920"),
        timestamp_start_sec=45,
        timestamp_end_sec=600,
        transcript_excerpt=(
            "A binary search tree maintains sorted order on left and right subtrees."
        ),
        explanation="Transcript directly explains BST insertion and ordering.",
        analysis_model="gemini-3.5-flash-lite",
        prompt_version="cov_v1",
        evidence_hash=uuid.uuid4().hex + uuid.uuid4().hex,
    )
    db.add(ev)
    db.flush()

    # Persist selections for both users independently
    db.add(
        UserSelectedSubject(
            user_id=user_en.id, syllabus_version_id=sv.id, subject_id=cs301.id, priority_order=0
        )
    )
    db.add(
        UserSelectedSubject(
            user_id=user_hi.id, syllabus_version_id=sv.id, subject_id=cs301.id, priority_order=0
        )
    )
    db.flush()

    # Generate for English user
    gen_en = client.post(
        "/api/v1/learning-paths/generate",
        json={"syllabus_version_id": str(sv.id), "preferred_language": "en"},
        headers=headers_en,
    ).json()
    job_en = db.get(BackgroundJob, uuid.UUID(gen_en["items"][0]["background_job_id"]))
    assert job_en is not None
    ok, _ = handlers.dispatch_job(db, job_en)
    assert ok is True
    job_queue_service.complete_job(db, job_id=job_en.id)

    # Stage F supplementary job must now be queued automatically for uncovered topics
    item_en = db.get(ResourceGenerationSubjectItem, uuid.UUID(gen_en["items"][0]["id"]))
    assert item_en is not None
    assert item_en.stage == "discovering_supplementary"
    supp_job = db.get(BackgroundJob, item_en.background_job_id)
    assert supp_job is not None and supp_job.job_type == "discover_supplementary_resources"
    ok2, _ = handlers.dispatch_job(db, supp_job)
    assert ok2 is True
    job_queue_service.complete_job(db, job_id=supp_job.id)

    # Verify English user's learning path API response
    lp_en = client.get(f"/api/v1/learning-paths/subjects/{cs301.id}?lang=en", headers=headers_en)
    assert lp_en.status_code == 200, lp_en.text
    body = lp_en.json()
    assert body["primary_playlist"]["playlist_resource_id"] == str(pl_en.id)
    assert body["primary_playlist"]["language_match"] is True
    assert "Score " in body["primary_playlist"]["selection_reason"]

    topics_map = {t["topic_id"]: t for t in body["units"][0]["topics"]}
    # BST: verified via Tier-1 evidence + multiple videos mapped + real timestamp &t=45s
    bst_out = topics_map[str(t_bst.id)]
    assert bst_out["overall_discovery_status"] == "verified"
    assert len(bst_out["primary_recommendations"]) == 2
    assert bst_out["primary_recommendations"][0]["timestamp_start_sec"] == 45
    assert "t=45s" in bst_out["primary_recommendations"][0]["clickable_url"]

    # AVL: chapter match -> timestamp 750s (12:30) BUT strictly candidate_found_unverified!
    avl_out = topics_map[str(t_avl.id)]
    assert avl_out["overall_discovery_status"] == "candidate_found_unverified"
    assert avl_out["primary_recommendations"][0]["timestamp_start_sec"] == 750
    assert "t=750s" in avl_out["primary_recommendations"][0]["clickable_url"]

    # Gap topic: supplementary NPTEL resource (excluding primary playlist)
    gap_out = topics_map[str(t_nptel_gap.id)]
    assert gap_out["overall_discovery_status"] == "candidate_found_unverified"
    assert gap_out["supplementary_recommendations"][0]["provider"] == "nptel"
    assert gap_out["supplementary_recommendations"][0]["resource_id"] == str(nptel_res.id)

    # Unfound topic: completed both stages with zero reliable matches -> no_reliable_resource_found
    unfound_out = topics_map[str(t_unfound.id)]
    assert unfound_out["overall_discovery_status"] == "no_reliable_resource_found"
    assert unfound_out["supplementary_recommendations"][0]["search_attempted_at"] is not None

    # Generate for Hindi user on same subject -> selects Hindi primary independently!
    gen_hi = client.post(
        "/api/v1/learning-paths/generate",
        json={"syllabus_version_id": str(sv.id), "preferred_language": "hi"},
        headers=headers_hi,
    ).json()
    job_hi = db.get(BackgroundJob, uuid.UUID(gen_hi["items"][0]["background_job_id"]))
    handlers.dispatch_job(db, job_hi)
    job_queue_service.complete_job(db, job_id=job_hi.id)
    lp_hi = client.get(
        f"/api/v1/learning-paths/subjects/{cs301.id}?lang=hi", headers=headers_hi
    ).json()
    assert lp_hi["primary_playlist"]["playlist_resource_id"] == str(pl_hi.id)

    # Both primary records coexist independently per partial unique index
    primaries = list(
        db.execute(
            select(SubjectPlaylistCandidate).where(
                SubjectPlaylistCandidate.subject_id == cs301.id,
                SubjectPlaylistCandidate.is_primary.is_(True),
            )
        )
        .scalars()
        .all()
    )
    assert len(primaries) == 2


def test_quota_exhaustion_keeps_not_searched_and_retry_is_isolated(
    client: TestClient, db: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    user, headers = _make_user(db)
    admin, admin_headers = _make_user(db, role="admin")
    sv, subjects, topics_by_subj = _make_syllabus(db, owner=user)
    cs301, cs302 = subjects[0], subjects[1]
    t_gap = topics_by_subj[cs301.id][2]

    db.add(
        UserSelectedSubject(
            user_id=user.id, syllabus_version_id=sv.id, subject_id=cs301.id, priority_order=0
        )
    )
    db.add(
        UserSelectedSubject(
            user_id=user.id, syllabus_version_id=sv.id, subject_id=cs302.id, priority_order=1
        )
    )
    db.flush()

    def _quota_boom(*_a, **_kw):
        raise AppError(
            code="PROVIDER_QUOTA_EXCEEDED",
            message="Daily YouTube pool exhausted.",
            status_code=429,
        )

    monkeypatch.setattr(learning_path_service.youtube_client, "search_resources", _quota_boom)
    monkeypatch.setattr(
        learning_path_service.playlist_service,
        "sync_playlist_from_youtube",
        _quota_boom,
    )
    monkeypatch.setattr(
        learning_path_service.link_checker_service,
        "check_resources_batch",
        lambda *_a, **_kw: {"checked": 0, "available": 0, "unavailable": 0, "unverified": 0},
    )
    # Use a unique subject title so pre-existing staging DB playlists don't mask quota failure
    cs301.title = f"IsolatedQuotaSubject-{uuid.uuid4().hex[:8]}"
    cs301.code = f"IQ{uuid.uuid4().hex[:4]}"
    db.flush()

    gen = client.post(
        "/api/v1/learning-paths/generate",
        json={"syllabus_version_id": str(sv.id), "preferred_language": "en"},
        headers=headers,
    ).json()
    run_id = gen["id"]
    item_map = {i["subject_id"]: i for i in gen["items"]}

    # Primary hits quota exhaustion on CS301 -> quota_limited, NO fake no_reliable_resource_found!
    j1 = db.get(BackgroundJob, uuid.UUID(item_map[str(cs301.id)]["background_job_id"]))
    handlers.dispatch_job(db, j1)
    job_queue_service.complete_job(db, job_id=j1.id)

    it1 = db.get(ResourceGenerationSubjectItem, uuid.UUID(item_map[str(cs301.id)]["id"]))
    assert it1.status == "quota_limited"
    assert it1.error_code == "PROVIDER_QUOTA_EXCEEDED"
    bad_recs = (
        db.execute(
            select(TopicResourceRecommendation).where(
                TopicResourceRecommendation.generation_run_id == uuid.UUID(run_id),
                TopicResourceRecommendation.discovery_status == "no_reliable_resource_found",
            )
        )
        .scalars()
        .all()
    )
    assert bad_recs == []

    # Supplementary directly interrupted by quota -> marks topic not_searched (NOT not_found!)
    learning_path_service.execute_discover_supplementary_resources(
        db,
        payload={
            "run_id": run_id,
            "item_id": str(it1.id),
            "user_id": str(user.id),
            "syllabus_version_id": str(sv.id),
            "subject_id": str(cs301.id),
            "preferred_language": "en",
            "primary_playlist_resource_id": None,
            "uncovered_topic_ids": [str(t_gap.id)],
        },
    )
    supp_row = db.execute(
        select(TopicResourceRecommendation).where(
            TopicResourceRecommendation.generation_run_id == uuid.UUID(run_id),
            TopicResourceRecommendation.topic_id == t_gap.id,
        )
    ).scalar_one()
    assert supp_row.discovery_status == "not_searched"
    assert supp_row.search_attempted_at is None

    # Retry CS301 works independently without disturbing CS302
    retry_res = client.post(
        f"/api/v1/learning-paths/runs/{run_id}/subjects/{cs301.id}/retry",
        headers=headers,
    )
    assert retry_res.status_code == 200
    assert any(
        i["subject_id"] == str(cs301.id) and i["status"] == "queued"
        for i in retry_res.json()["items"]
    )
    # Cannot retry still-queued CS302
    assert (
        client.post(
            f"/api/v1/learning-paths/runs/{run_id}/subjects/{cs302.id}/retry",
            headers=headers,
        ).status_code
        == 409
    )

    # Admin quota endpoint enforces RBAC
    assert client.get("/api/v1/admin/quota-usage", headers=headers).status_code == 403
    q_res = client.get("/api/v1/admin/quota-usage", headers=admin_headers)
    assert q_res.status_code == 200
    providers = {row["provider"] for row in q_res.json()}
    assert {"youtube_pool", "gemini_llm", "gemini_embed", "google_books"} <= providers
    assert admin.id is not None
    assert db.get(ResourceGenerationRun, uuid.UUID(run_id)) is not None


def test_learning_path_summary_counts_per_topic_and_keeps_unverified_distinct(
    db: Session, client: TestClient
) -> None:
    """Multiple unverified recs for one topic must count once as candidate_found_unverified."""
    from datetime import UTC, datetime

    user, headers = _make_user(db, lang="hi")
    sv, subjects, topics_by_subj = _make_syllabus(db, owner=user, public=False)
    cs301 = subjects[0]
    t_prim_multi, t_supp_only, t_not_found, t_not_searched = topics_by_subj[cs301.id]

    db.add(
        UserSelectedSubject(
            user_id=user.id,
            syllabus_version_id=sv.id,
            subject_id=cs301.id,
            priority_order=0,
        )
    )
    run = ResourceGenerationRun(
        user_id=user.id,
        syllabus_version_id=sv.id,
        preferred_language="hi",
        status="completed",
        total_subjects=1,
        completed_subjects=1,
    )
    db.add(run)
    db.flush()
    db.add(
        ResourceGenerationSubjectItem(
            run_id=run.id,
            subject_id=cs301.id,
            status="completed",
            stage="completed",
        )
    )
    db.flush()

    pl_res, _pl, vids = _make_playlist_with_videos(
        db,
        title="DSA Hindi Playlist",
        language="hi",
        videos=[
            ("Lecture 1 Intro", "Introduction to Data Structures"),
            ("Lecture 2 BST", "Binary Search Trees complete lecture"),
        ],
    )
    supp_tag = uuid.uuid4().hex[:8]
    supp_res = Resource(
        title="Supplementary AVL Video",
        url=f"https://www.youtube.com/watch?v=supp{supp_tag}",
        canonical_url=f"https://www.youtube.com/watch?v=supp{supp_tag}",
        resource_type="youtube_video",
        external_provider="youtube",
        external_id=f"supp{supp_tag}",
        language="hi",
        author_or_instructor="Helper Channel",
        cost_type="free",
        legal_link_type="official_free",
        metadata_source="youtube_api",
        availability_status="available",
    )
    db.add(supp_res)
    db.flush()

    # 2 primary unverified recs on ONE topic -> must still count as 1 topic!
    for idx, v in enumerate(vids):
        db.add(
            TopicResourceRecommendation(
                generation_run_id=run.id,
                user_id=user.id,
                syllabus_version_id=sv.id,
                subject_id=cs301.id,
                topic_id=t_prim_multi.id,
                preferred_language="hi",
                role="primary",
                discovery_status="candidate_found_unverified",
                resource_id=pl_res.id,
                video_resource_id=v.id,
                rank_order=idx,
                match_score=Decimal("0.650"),
                search_attempted_at=datetime.now(UTC),
            )
        )
    # 1 supplementary unverified rec on a second topic
    db.add(
        TopicResourceRecommendation(
            generation_run_id=run.id,
            user_id=user.id,
            syllabus_version_id=sv.id,
            subject_id=cs301.id,
            topic_id=t_supp_only.id,
            preferred_language="hi",
            role="supplementary",
            discovery_status="candidate_found_unverified",
            resource_id=supp_res.id,
            video_resource_id=supp_res.id,
            rank_order=0,
            match_score=Decimal("0.550"),
            search_attempted_at=datetime.now(UTC),
        )
    )
    # 1 confirmed no_reliable_resource_found on a third topic
    db.add(
        TopicResourceRecommendation(
            generation_run_id=run.id,
            user_id=user.id,
            syllabus_version_id=sv.id,
            subject_id=cs301.id,
            topic_id=t_not_found.id,
            preferred_language="hi",
            role="supplementary",
            discovery_status="no_reliable_resource_found",
            resource_id=None,
            video_resource_id=None,
            rank_order=0,
            search_attempted_at=datetime.now(UTC),
        )
    )
    # Fourth topic intentionally has zero rows -> not_searched
    db.flush()

    res = client.get(f"/api/v1/learning-paths/subjects/{cs301.id}", headers=headers)
    assert res.status_code == 200
    body = res.json()
    sc = body["summary_counts"]
    assert sc["total_topics"] == 4
    assert sc["verified"] == 0
    assert sc["candidate_found_unverified"] == 2
    assert sc["no_reliable_resource_found"] == 1
    assert sc["not_searched"] == 1
    assert sc["supplementary_count"] == 1

    # Topic-level statuses remain honest and distinct
    topic_statuses = {
        t["topic_id"]: t["overall_discovery_status"]
        for u in body["units"]
        for t in u["topics"]
    }
    assert topic_statuses[str(t_prim_multi.id)] == "candidate_found_unverified"
    assert topic_statuses[str(t_supp_only.id)] == "candidate_found_unverified"
    assert topic_statuses[str(t_not_found.id)] == "no_reliable_resource_found"
    assert topic_statuses[str(t_not_searched.id)] == "not_searched"

    # Real playlist video positions returned on primary recommendations
    prim_items = [
        r
        for u in body["units"]
        for t in u["topics"]
        if t["topic_id"] == str(t_prim_multi.id)
        for r in t["primary_recommendations"]
    ]
    assert {r["video_position"] for r in prim_items} == {1, 2}
    assert all(r["channel_title"] is not None for r in prim_items)
    assert body["summary_counts"]["verified"] == 0
    assert t_not_searched.id is not None
