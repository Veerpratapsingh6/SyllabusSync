"""Phase 5 tests: URL/CSV safety, YouTube quotas, NPTEL import, discovery, books, bookmarks."""

import uuid
from collections.abc import Generator

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.config import get_settings
from app.core.csv_safety import sanitize_csv_cell, strip_csv_formula_prefix
from app.core.exceptions import AppError
from app.core.rate_limit import rate_limiter
from app.core.security import create_access_token, hash_password
from app.core.url_validator import canonicalize_url, validate_safe_external_url
from app.database import engine, get_db
from app.integrations import google_books_client, open_library_client, youtube_client
from app.main import create_app
from app.models.academic import (
    Semester,
    Subject,
    SyllabusTextbook,
    SyllabusVersion,
    Topic,
    Unit,
)
from app.models.ops import ApiQuotaUsage
from app.models.resource import Playlist, Resource
from app.models.user import User
from app.services import quota_service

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
        password_hash=hash_password("StrongPass@2026!"),
        full_name=f"Phase5 {role.title()}",
        role=role,
        is_active=True,
    )
    db.add(user)
    db.flush()
    token, _ = create_access_token(user_id=user.id, role=user.role, session_id=uuid.uuid4())
    return user, {"Authorization": f"Bearer {token}", "Origin": ALLOWED_ORIGIN}


def test_url_validator_and_csv_safety() -> None:
    assert (
        canonicalize_url("https://youtu.be/dQw4w9WgXcQ?si=abc123")
        == "https://www.youtube.com/watch?v=dQw4w9WgXcQ"
    )
    assert (
        canonicalize_url("https://www.youtube.com/playlist?list=PL12345678&utm_source=x")
        == "https://www.youtube.com/playlist?list=PL12345678"
    )
    assert (
        canonicalize_url("https://nptel.ac.in/courses/106105175?utm_medium=share")
        == "https://nptel.ac.in/courses/106105175"
    )

    for bad_url in (
        "javascript:alert(1)",
        "http://127.0.0.1:8000/admin",
        "http://localhost/secret",
        "http://169.254.169.254/latest/meta-data",
        "https://libgen.is/book/123",
        "https://annas-archive.org/md5/abc",
    ):
        with pytest.raises(AppError):
            validate_safe_external_url(bad_url)

    assert strip_csv_formula_prefix("=cmd|' /C calc'!A0") == "cmd|' /C calc'!A0"
    assert sanitize_csv_cell("+SUM(A1:A2)") == "'+SUM(A1:A2)"


def test_youtube_quota_buckets_and_iso_duration(db: Session) -> None:
    assert youtube_client.parse_iso8601_duration("PT1H2M30S") == 3750
    assert youtube_client.parse_iso8601_duration("PT45M") == 2700

    # Isolate today's rows inside the rolled-back test transaction
    # so live quota rows in PostgreSQL never break deterministic assertions.
    today = quota_service.today_pt()
    db.query(ApiQuotaUsage).filter(
        ApiQuotaUsage.provider.in_(("youtube_search", "youtube_general")),
        ApiQuotaUsage.usage_date == today,
    ).delete(synchronize_session=False)
    db.flush()

    # Separate buckets tracked independently
    r_search = quota_service.consume_quota(
        db, provider="youtube_search", units=1, hard_limit=2
    )
    r_general = quota_service.consume_quota(
        db, provider="youtube_general", units=50, hard_limit=100
    )
    assert r_search.units_used == 1
    assert r_general.units_used == 50

    quota_service.consume_quota(db, provider="youtube_search", units=1, hard_limit=2)
    with pytest.raises(AppError) as exc:
        quota_service.consume_quota(db, provider="youtube_search", units=1, hard_limit=2)
    assert exc.value.code == "PROVIDER_QUOTA_EXCEEDED"


def test_nptel_csv_import_rbac_dedup_and_safety(client: TestClient, db: Session) -> None:
    _, student_h = _make_user(db, "student")
    _, admin_h = _make_user(db, "admin")

    csv_data = (
        b"provider,course_id,title,instructor,url,language,difficulty_level,duration_hours\n"
        b"nptel,106105175,=Database Management System,Prof. Partha Pratim Das,"
        b"https://nptel.ac.in/courses/106105175,en,intermediate,24\n"
        b"swayam,swayam-os-1,Operating Systems Hindi,Prof. Example,"
        b"https://onlinecourses.nptel.ac.in/noc24_cs01/preview,hi,beginner,18\n"
        b"badprov,x,Invalid Provider,Anon,https://example.edu/course,en,beginner,10\n"
        b"nptel,bad-url,Piracy Blocked,Anon,https://libgen.is/book/999,en,beginner,1\n"
    )

    # Student rejected
    denied = client.post(
        "/api/v1/admin/catalog/import-nptel",
        files={"file": ("nptel.csv", csv_data, "text/csv")},
        headers=student_h,
    )
    assert denied.status_code == 403

    # Admin import inserts 2 valid, skips 2 invalid, strips '=' formula prefix
    res1 = client.post(
        "/api/v1/admin/catalog/import-nptel",
        files={"file": ("nptel.csv", csv_data, "text/csv")},
        headers=admin_h,
    )
    assert res1.status_code == 200, res1.text
    body1 = res1.json()
    assert body1["inserted"] == 2
    assert body1["skipped"] == 2
    assert len(body1["errors"]) == 2

    imported = db.query(Resource).filter_by(external_id="106105175").one()
    assert imported.title == "Database Management System"
    assert imported.cost_type == "free"
    assert imported.duration_seconds == 24 * 3600

    # Re-importing updates idempotently instead of creating duplicates
    res2 = client.post(
        "/api/v1/admin/catalog/import-nptel",
        files={"file": ("nptel.csv", csv_data, "text/csv")},
        headers=admin_h,
    )
    assert res2.status_code == 200
    assert res2.json()["inserted"] == 0
    assert res2.json()["updated"] == 2

    # Filtering works
    filt = client.get("/api/v1/resources?language=hi&cost_type=free&resource_type=swayam_course")
    assert filt.status_code == 200
    assert filt.json()["total"] >= 1


def test_discovery_topic_mapping_and_bookmarks_idor(
    client: TestClient, db: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    user_a, headers_a = _make_user(db, "student")
    _user_b, headers_b = _make_user(db, "student")

    sv = SyllabusVersion(
        owner_user_id=user_a.id,
        visibility="private_user",
        version_label="v1",
        approval_status="draft",
    )
    db.add(sv)
    db.flush()
    sem = Semester(syllabus_version_id=sv.id, semester_number=3, label="Sem 3")
    db.add(sem)
    db.flush()
    subj = Subject(semester_id=sem.id, code="CS301", title="DBMS")
    db.add(subj)
    db.flush()
    unit = Unit(subject_id=subj.id, unit_number=1, title="Relational")
    db.add(unit)
    db.flush()
    topic = Topic(
        unit_id=unit.id,
        title=f"Normalization {uuid.uuid4().hex[:6]}",
        canonical_title="normalization",
    )
    db.add(topic)
    db.flush()

    def _mock_search(_db, *, query, resource_kind, language, max_results):
        if resource_kind == "playlist":
            return [
                {
                    "id": {"playlistId": "PLtestplaylist123"},
                    "snippet": {
                        "title": "DBMS Full Playlist",
                        "description": "Normalization and transactions",
                        "channelTitle": "CS Channel",
                        "channelId": "UC123",
                    },
                }
            ]
        return [{"id": {"videoId": "vidtest12345"}, "snippet": {"title": "Normalization"}}]

    def _mock_videos(_db, *, video_ids):
        return [
            {
                "id": "vidtest12345",
                "snippet": {
                    "title": "DBMS Normalization Explained",
                    "description": "1NF, 2NF, 3NF, BCNF",
                    "channelTitle": "CS Channel",
                },
                "contentDetails": {"duration": "PT25M10S", "caption": "true"},
            }
        ]

    monkeypatch.setattr(youtube_client, "search_resources", _mock_search)
    monkeypatch.setattr(youtube_client, "fetch_videos_metadata", _mock_videos)

    disc = client.post(
        "/api/v1/resources/discover",
        json={"topic_id": str(topic.id), "language": "en", "include_playlists": True},
        headers=headers_a,
    )
    assert disc.status_code == 200, disc.text
    d_body = disc.json()
    assert d_body["discovered_count"] == 2
    assert d_body["linked_count"] == 2
    assert "nptel_catalog" in d_body["official_search_links"]
    assert (
        db.query(Playlist)
        .join(Resource, Resource.id == Playlist.resource_id)
        .filter(Resource.external_id == "PLtestplaylist123")
        .count()
        == 1
    )

    topic_res = client.get(f"/api/v1/topics/{topic.id}/resources")
    assert topic_res.status_code == 200
    assert len(topic_res.json()) == 2

    res_id = d_body["resources"][0]["id"]
    bm = client.post(
        "/api/v1/bookmarks",
        json={"resource_id": res_id, "topic_id": str(topic.id), "note": "Revise before exam"},
        headers=headers_a,
    )
    assert bm.status_code == 201
    bm_id = bm.json()["id"]

    # Duplicate bookmark rejected
    dup = client.post(
        "/api/v1/bookmarks",
        json={"resource_id": res_id, "topic_id": str(topic.id)},
        headers=headers_a,
    )
    assert dup.status_code == 409

    # User B cannot delete User A's bookmark
    assert client.delete(f"/api/v1/bookmarks/{bm_id}", headers=headers_b).status_code == 404
    assert client.delete(f"/api/v1/bookmarks/{bm_id}", headers=headers_a).status_code == 204


def test_standard_book_finder_fallback_and_rbac(
    client: TestClient, db: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    user, student_h = _make_user(db, "student")
    _, contrib_h = _make_user(db, "contributor")

    sv = SyllabusVersion(
        owner_user_id=user.id,
        visibility="private_user",
        version_label="v1",
        approval_status="draft",
    )
    db.add(sv)
    db.flush()
    sem = Semester(syllabus_version_id=sv.id, semester_number=3, label="Sem 3")
    db.add(sem)
    db.flush()
    subj = Subject(semester_id=sem.id, code="CS301", title="Database Systems")
    db.add(subj)
    db.flush()
    tb = SyllabusTextbook(
        subject_id=subj.id,
        raw_citation_text="Korth, Silberschatz, Database System Concepts",
        extracted_title="Database System Concepts",
        extracted_author="Silberschatz",
        is_chapter_mapping_verified=False,
    )
    db.add(tb)
    db.flush()

    # Private syllabus books require owner/admin authentication (IDOR protection)
    assert client.get(f"/api/v1/subjects/{subj.id}/books").status_code == 401
    books_res = client.get(f"/api/v1/subjects/{subj.id}/books", headers=student_h)
    assert books_res.status_code == 200
    assert books_res.json()["syllabus_textbooks"][0]["is_chapter_mapping_verified"] is False

    # Simulate unconfigured Google Books falling back cleanly to Open Library
    def _no_gbooks(_db, *, query, max_results):
        raise AppError(
            code="GOOGLE_BOOKS_NOT_CONFIGURED",
            message="GOOGLE_BOOKS_API_KEY missing; falling back.",
            status_code=503,
        )

    def _mock_ol(_db, *, query, max_results):
        return [
            {
                "external_provider": "open_library",
                "external_id": "/works/OL123W",
                "title": "Database System Concepts",
                "author_or_instructor": "Abraham Silberschatz",
                "publisher": "McGraw-Hill",
                "publication_year": 2019,
                "description": None,
                "isbn_10": "0078022150",
                "isbn_13": "9780078022159",
                "url": "https://openlibrary.org/works/OL123W",
                "preview_url": None,
                "info_url": "https://openlibrary.org/works/OL123W",
                "thumbnail_url": None,
                "language": "en",
                "cost_type": "library_only",
                "legal_link_type": "library_catalog",
                "edition": None,
                "is_chapter_mapping_verified": False,
                "metadata_source": "open_library_api",
            }
        ]

    monkeypatch.setattr(google_books_client, "search_books", _no_gbooks)
    monkeypatch.setattr(open_library_client, "search_books", _mock_ol)

    search = client.get("/api/v1/books/search?q=Database+System+Concepts", headers=student_h)
    assert search.status_code == 200
    assert search.json()["items"][0]["external_provider"] == "open_library"
    assert len(search.json()["notices"]) == 1

    book_row = Resource(
        resource_type="textbook",
        title="Database System Concepts",
        url="https://openlibrary.org/works/OL123W",
        canonical_url="https://openlibrary.org/works/OL123W",
        external_provider="open_library",
        external_id="/works/OL123W",
        cost_type="library_only",
        legal_link_type="library_catalog",
        metadata_source="open_library_api",
    )
    db.add(book_row)
    db.flush()

    assert (
        client.post(f"/api/v1/books/{book_row.id}/enrich", headers=student_h).status_code == 403
    )
    enrich = client.post(f"/api/v1/books/{book_row.id}/enrich", headers=contrib_h)
    assert enrich.status_code == 200
    assert enrich.json()["publisher"] == "McGraw-Hill"
