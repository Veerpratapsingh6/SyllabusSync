"""Phase F tests: playlist comparison scoring, primary switching, and legal books engine."""

import uuid
from collections.abc import Generator
from datetime import date, timedelta
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.core.exceptions import AppError
from app.core.rate_limit import rate_limiter
from app.core.security import create_access_token, hash_password
from app.database import engine, get_db
from app.main import create_app
from app.models.academic import Semester, Subject, SyllabusVersion, Topic, Unit
from app.models.coverage import CoverageEvidence
from app.models.learning_path import SubjectPlaylistCandidate
from app.models.planner import StudyPlan, StudyPlanTask, UserProgress
from app.models.resource import Playlist, Resource
from app.models.user import User
from app.services.ai import book_recommendation_service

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
        email=f"pf-{role}-{uuid.uuid4().hex[:8]}@example.edu",
        full_name=f"PhaseF {role.title()}",
        password_hash=hash_password("Str0ng!Pass#2026"),
        role=role,
        is_active=True,
    )
    db.add(user)
    db.flush()
    token, _ = create_access_token(user_id=user.id, role=user.role, session_id=uuid.uuid4())
    return user, {"Authorization": f"Bearer {token}", "Origin": ALLOWED_ORIGIN}


def _make_private_subject(db: Session, owner: User) -> tuple[SyllabusVersion, Subject, list[Topic]]:
    sv = SyllabusVersion(
        academic_regulation_id=None,
        owner_user_id=owner.id,
        visibility="private_user",
        version_label=f"PF-{uuid.uuid4().hex[:6]}",
        approval_status="draft",
    )
    db.add(sv)
    db.flush()
    sem = Semester(syllabus_version_id=sv.id, semester_number=5, label="Sem 5", display_order=5)
    db.add(sem)
    db.flush()
    subj = Subject(
        semester_id=sem.id,
        code=f"PF{uuid.uuid4().hex[:4].upper()}",
        title=f"Operating Systems {uuid.uuid4().hex[:4]}",
        credits=Decimal("4.0"),
    )
    db.add(subj)
    db.flush()
    u1 = Unit(subject_id=subj.id, unit_number=1, title="Processes")
    u2 = Unit(subject_id=subj.id, unit_number=2, title="Memory")
    db.add_all([u1, u2])
    db.flush()
    t1 = Topic(unit_id=u1.id, title="CPU Scheduling", canonical_title="cpu scheduling")
    t2 = Topic(unit_id=u1.id, title="Deadlocks", canonical_title="deadlocks")
    t3 = Topic(unit_id=u2.id, title="Paging", canonical_title="paging")
    db.add_all([t1, t2, t3])
    db.flush()
    return sv, subj, [t1, t2, t3]


def _make_playlist(
    db: Session, *, title: str, lang: str = "en", video_count: int = 10, duration: int | None = 3600
) -> Resource:
    tag = uuid.uuid4().hex[:8]
    res = Resource(
        resource_type="youtube_playlist",
        title=title,
        url=f"https://www.youtube.com/playlist?list=PL{tag}",
        canonical_url=f"https://www.youtube.com/playlist?list=PL{tag}",
        external_provider="youtube",
        external_id=f"PL{tag}",
        language=lang,
        cost_type="free",
        duration_seconds=duration,
        legal_link_type="official_free",
        metadata_source="youtube_api",
    )
    db.add(res)
    db.flush()
    db.add(
        Playlist(
            resource_id=res.id,
            channel_title="Verified Educator",
            video_count=video_count,
            total_duration_seconds=duration,
            sync_status="synced" if video_count > 0 else "pending",
        )
    )
    db.flush()
    return res


def test_playlist_comparison_scoring_unit_breakdown_and_primary_switch(
    client: TestClient, db: Session
) -> None:
    owner, owner_h = _make_user(db, "student")
    stranger, stranger_h = _make_user(db, "student")
    admin, _ = _make_user(db, "admin")
    sv, subj, topics = _make_private_subject(db, owner)
    t1, t2, t3 = topics

    pl_verified = _make_playlist(db, title="Verified OS Playlist", lang="hi", video_count=20)
    pl_weak = _make_playlist(
        db, title="Unverified OS Playlist", lang="en", video_count=0, duration=None
    )

    # Human-verified Tier-1 evidence on t1 and t2 for pl_verified (pl_weak has NO evidence!)
    from datetime import UTC, datetime

    ev1 = CoverageEvidence(
        topic_id=t1.id,
        resource_id=pl_verified.id,
        evidence_tier="tier1_transcript_verified",
        ai_coverage_status="fully_covered",
        coverage_reason_code="FULL_MATCH",
        ai_confidence_score=Decimal("0.920"),
        explanation="Verified transcript explains CPU scheduling.",
        analysis_model="test-v1",
        prompt_version="v1",
        evidence_hash=uuid.uuid4().hex * 2,
        human_verification_status="confirmed",
        human_verified_by=admin.id,
        human_verified_at=datetime.now(UTC),
    )
    ev2 = CoverageEvidence(
        topic_id=t2.id,
        resource_id=pl_verified.id,
        evidence_tier="tier1_transcript_verified",
        ai_coverage_status="partially_covered",
        coverage_reason_code="PARTIAL_MATCH",
        ai_confidence_score=Decimal("0.750"),
        explanation="Verified transcript introduces deadlocks.",
        analysis_model="test-v1",
        prompt_version="v1",
        evidence_hash=uuid.uuid4().hex * 2,
    )
    db.add_all([ev1, ev2])
    db.flush()

    # Existing student progress & planner task MUST remain intact across switches
    prog = UserProgress(
        user_id=owner.id,
        syllabus_version_id=sv.id,
        topic_id=t1.id,
        status="completed",
        completion_percent=100,
        personal_notes="Completed scheduling notes.",
    )
    db.add(prog)
    plan = StudyPlan(
        user_id=owner.id,
        syllabus_version_id=sv.id,
        subject_id=subj.id,
        title="OS Sprint",
        daily_study_hours=Decimal("2.00"),
        start_date=date.today(),
        target_completion_date=date.today() + timedelta(days=10),
        preferred_language="hi",
    )
    db.add(plan)
    db.flush()
    task = StudyPlanTask(
        study_plan_id=plan.id,
        topic_id=t1.id,
        week_number=1,
        scheduled_date=date.today(),
        estimated_minutes=60,
        task_type="learn",
        is_completed=True,
        task_status="completed",
    )
    db.add(task)
    db.flush()

    # Existing candidates: pl_weak starts as primary, pl_verified as rank 2
    db.add_all(
        [
            SubjectPlaylistCandidate(
                user_id=owner.id,
                syllabus_version_id=sv.id,
                subject_id=subj.id,
                preferred_language="hi",
                playlist_resource_id=pl_weak.id,
                is_primary=True,
                rank_position=1,
                total_topics=3,
                coverage_score=Decimal("10.00"),
            ),
            SubjectPlaylistCandidate(
                user_id=owner.id,
                syllabus_version_id=sv.id,
                subject_id=subj.id,
                preferred_language="hi",
                playlist_resource_id=pl_verified.id,
                is_primary=False,
                rank_position=2,
                total_topics=3,
                coverage_score=Decimal("80.00"),
            ),
        ]
    )
    db.flush()

    # Compare both playlists (preferred_language='hi')
    cmp_resp = client.post(
        "/api/v1/playlists/compare",
        json={
            "subject_id": str(subj.id),
            "playlist_resource_ids": [str(pl_weak.id), str(pl_verified.id)],
            "preferred_language": "hi",
        },
        headers=owner_h,
    )
    assert cmp_resp.status_code == 200, cmp_resp.text
    cdata = cmp_resp.json()
    assert len(cdata["playlists"]) == 2
    # Verified playlist ranks #1 above unverified playlist!
    top, bottom = cdata["playlists"][0], cdata["playlists"][1]
    assert top["playlist_resource_id"] == str(pl_verified.id)
    assert top["comparison_score"] > bottom["comparison_score"]
    assert top["language_match"] is True
    assert bottom["language_match"] is False
    assert "View counts are excluded" in top["score_explanation"]
    assert top["suppress_coverage_percentage"] is False  # only 1/3 unknown (33.3%)
    assert bottom["suppress_coverage_percentage"] is True  # 3/3 unknown (100%)
    assert len(top["unit_coverage"]) == 2

    # Unconfirmed primary playlist switch MUST be rejected (no silent switch!)
    unconf = client.post(
        f"/api/v1/learning-paths/subjects/{subj.id}/primary-playlist",
        json={
            "playlist_resource_id": str(pl_verified.id),
            "preferred_language": "hi",
            "confirmed": False,
        },
        headers=owner_h,
    )
    assert unconf.status_code == 400
    assert unconf.json()["error"]["code"] == "CONFIRMATION_REQUIRED"

    # Cross-user primary switch MUST be rejected
    idor = client.post(
        f"/api/v1/learning-paths/subjects/{subj.id}/primary-playlist",
        json={
            "playlist_resource_id": str(pl_verified.id),
            "preferred_language": "hi",
            "confirmed": True,
        },
        headers=stranger_h,
    )
    assert idor.status_code in {403, 404}

    # Explicit confirmed switch promotes pl_verified & preserves alternatives + evidence + progress
    sw = client.post(
        f"/api/v1/learning-paths/subjects/{subj.id}/primary-playlist",
        json={
            "playlist_resource_id": str(pl_verified.id),
            "preferred_language": "hi",
            "confirmed": True,
        },
        headers=owner_h,
    )
    assert sw.status_code == 200, sw.text
    sdata = sw.json()
    assert sdata["primary_playlist"]["playlist_resource_id"] == str(pl_verified.id)
    assert len(sdata["alternative_playlists"]) == 1
    assert sdata["alternative_playlists"][0]["playlist_resource_id"] == str(pl_weak.id)

    # Exactly ONE active primary exists in DB for scope
    primaries = list(
        db.execute(
            select(SubjectPlaylistCandidate).where(
                SubjectPlaylistCandidate.user_id == owner.id,
                SubjectPlaylistCandidate.subject_id == subj.id,
                SubjectPlaylistCandidate.preferred_language == "hi",
                SubjectPlaylistCandidate.is_primary.is_(True),
            )
        )
        .scalars()
        .all()
    )
    assert len(primaries) == 1
    assert primaries[0].playlist_resource_id == pl_verified.id

    # Progress, planner task, and historical evidence remain 100% preserved
    db.refresh(prog)
    db.refresh(task)
    db.refresh(ev1)
    assert prog.status == "completed" and prog.personal_notes == "Completed scheduling notes."
    assert task.is_completed is True
    assert ev1.human_verification_status == "confirmed"


def test_book_recommendations_dedup_safety_persistence_and_security(
    client: TestClient, db: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    owner, owner_h = _make_user(db, "student")
    stranger, stranger_h = _make_user(db, "student")
    _sv, subj, _topics = _make_private_subject(db, owner)

    # Private syllabus books: unauth -> 401, stranger -> 403
    assert client.get(f"/api/v1/subjects/{subj.id}/books").status_code == 401
    assert client.get(f"/api/v1/subjects/{subj.id}/books", headers=stranger_h).status_code == 403
    assert (
        client.post(f"/api/v1/subjects/{subj.id}/books/refresh", headers=stranger_h).status_code
        == 403
    )

    # Mock Google Books (duplicate ISBN-13 + piracy link + legitimate book)
    gb_calls = 0

    def _mock_gb(_db, *, query: str, max_results: int = 10):
        nonlocal gb_calls
        gb_calls += 1
        return [
            {
                "external_provider": "google_books",
                "external_id": "gb-os-1",
                "title": "Operating System Concepts",
                "author_or_instructor": "Silberschatz, Galvin, Gagne",
                "publisher": "Wiley",
                "publication_year": 2018,
                "description": "Classic textbook on operating systems.",
                "isbn_10": "1119456339",
                "isbn_13": "9781119456339",
                "url": "https://books.google.com/books?id=gb-os-1",
                "preview_url": "https://books.google.com/books?id=gb-os-1&printsec=frontcover",
                "info_url": "https://books.google.com/books?id=gb-os-1",
                "thumbnail_url": None,
                "language": "en",
                "cost_type": "preview_only",
                "legal_link_type": "google_preview",
                "edition": None,
                "is_chapter_mapping_verified": False,
                "metadata_source": "google_books_api",
            },
            {
                "external_provider": "google_books",
                "external_id": "pirated-1",
                "title": "Free Pirated PDF",
                "author_or_instructor": "Unknown",
                "url": "https://libgen.is/book/12345",
                "language": "en",
                "cost_type": "free",
                "legal_link_type": "unverified",
                "edition": None,
                "is_chapter_mapping_verified": False,
                "metadata_source": "google_books_api",
            },
        ]

    # Open Library returns duplicate ISBN-13 + a distinct partial-metadata book
    def _mock_ol(_db, *, query: str, max_results: int = 10):
        return [
            {
                "external_provider": "open_library",
                "external_id": "/works/OL1W",
                "title": "Operating System Concepts",
                "author_or_instructor": "Abraham Silberschatz",
                "publisher": None,
                "publication_year": 2018,
                "description": None,
                "isbn_10": None,
                "isbn_13": "9781119456339",
                "url": "https://openlibrary.org/works/OL1W",
                "preview_url": None,
                "info_url": "https://openlibrary.org/works/OL1W",
                "thumbnail_url": None,
                "language": "en",
                "cost_type": "library_only",
                "legal_link_type": "library_catalog",
                "edition": None,
                "is_chapter_mapping_verified": False,
                "metadata_source": "open_library_api",
            },
            {
                "external_provider": "open_library",
                "external_id": "/works/OL2W",
                "title": "Modern Operating Systems",
                "author_or_instructor": "Andrew S. Tanenbaum",
                "publisher": None,
                "publication_year": None,
                "description": None,
                "isbn_10": None,
                "isbn_13": None,
                "url": "https://openlibrary.org/works/OL2W",
                "preview_url": None,
                "info_url": "https://openlibrary.org/works/OL2W",
                "thumbnail_url": None,
                "language": "en",
                "cost_type": "library_only",
                "legal_link_type": "library_catalog",
                "edition": None,
                "is_chapter_mapping_verified": False,
                "metadata_source": "open_library_api",
            },
        ]

    monkeypatch.setattr(book_recommendation_service.google_books_client, "search_books", _mock_gb)
    monkeypatch.setattr(book_recommendation_service.open_library_client, "search_books", _mock_ol)

    # Explicit refresh discovers, filters piracy URL, deduplicates ISBN-13, and persists
    ref = client.post(
        f"/api/v1/subjects/{subj.id}/books/refresh?max_results=6",
        headers=owner_h,
    )
    assert ref.status_code == 200, ref.text
    assert gb_calls == 1
    books = ref.json()["recommended_books"]
    assert len(books) == 2
    assert all("libgen" not in b["url"] for b in books)

    silb = next(b for b in books if "Silberschatz" in (b["author_or_instructor"] or ""))
    assert silb["metadata_completeness"] == "complete"
    assert silb["relevance_scope"] == "subject_relevant"
    assert silb["is_chapter_mapping_verified"] is False
    assert silb["edition"] is None  # Never fabricated!

    tanen = next(b for b in books if "Modern Operating Systems" in b["title"])
    assert tanen["metadata_completeness"] == "minimal"

    # Normal GET MUST NOT call external providers again (0 quota!)
    get_again = client.get(f"/api/v1/subjects/{subj.id}/books", headers=owner_h)
    assert get_again.status_code == 200
    assert gb_calls == 1
    assert len(get_again.json()["recommended_books"]) == 2

    # Provider error / quota exhaustion surfaces honest notice without crashing
    def _gb_quota(_db, *, query: str, max_results: int = 10):
        raise AppError(
            code="AI_QUOTA_EXCEEDED",
            message="Google Books daily quota reached.",
            status_code=429,
        )

    def _ol_down(_db, *, query: str, max_results: int = 10):
        raise AppError(
            code="OPEN_LIBRARY_ERROR",
            message="Open Library unavailable.",
            status_code=502,
        )

    monkeypatch.setattr(book_recommendation_service.google_books_client, "search_books", _gb_quota)
    monkeypatch.setattr(book_recommendation_service.open_library_client, "search_books", _ol_down)
    err_ref = client.post(
        f"/api/v1/subjects/{subj.id}/books/refresh?max_results=6",
        headers=owner_h,
    )
    assert err_ref.status_code == 200
    assert len(err_ref.json()["notices"]) == 2
    assert "quota" in err_ref.json()["notices"][0].lower()
    # Previously saved recommendations remain preserved!
    assert len(err_ref.json()["recommended_books"]) == 2
