"""Phase 9 tests: reviews, reports, submissions, self-approval block, notifications, and admin."""

import uuid
from collections.abc import Generator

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
from app.models.admin import AdminActivityLog
from app.models.community import Notification
from app.models.resource import Resource, ResourceTopic
from app.models.user import User, UserSession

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
        full_name=f"Phase9 {role.title()}",
        password_hash=hash_password("Str0ng!Pass#2026"),
        role=role,
        is_active=True,
    )
    db.add(user)
    db.flush()
    token, _ = create_access_token(user_id=user.id, role=user.role, session_id=uuid.uuid4())
    return user, {"Authorization": f"Bearer {token}", "Origin": ALLOWED_ORIGIN}


def _make_resource(db: Session, title: str = "DBMS Lecture") -> Resource:
    uid = uuid.uuid4().hex[:8]
    r = Resource(
        resource_type="youtube_video",
        title=title,
        url=f"https://www.youtube.com/watch?v={uid}",
        canonical_url=f"https://www.youtube.com/watch?v={uid}",
        external_provider="youtube",
        external_id=uid,
        language="en",
        cost_type="free",
        legal_link_type="official_free",
        metadata_source="youtube_api",
    )
    db.add(r)
    db.flush()
    return r


def _make_topic(db: Session) -> Topic:
    suf = uuid.uuid4().hex[:6]
    univ = University(name=f"Univ {suf}", slug=f"u-{suf}")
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
        academic_regulation_id=reg.id,
        version_label="v1",
        visibility="public_official",
        approval_status="approved",
    )
    db.add(sv)
    db.flush()
    sem = Semester(syllabus_version_id=sv.id, semester_number=3, label="Sem 3")
    db.add(sem)
    db.flush()
    subj = Subject(semester_id=sem.id, code=f"CS{suf}", title="DBMS", credits=4)
    db.add(subj)
    db.flush()
    unit = Unit(subject_id=subj.id, unit_number=1, title="Unit 1")
    db.add(unit)
    db.flush()
    t = Topic(unit_id=unit.id, title="Normalization", canonical_title="normalization")
    db.add(t)
    db.flush()
    return t


def test_reviews_ratings_sanitization_duplicate_and_moderation(
    client: TestClient, db: Session
) -> None:
    s1, h1 = _make_user(db, "student")
    _s2, h2 = _make_user(db, "student")
    _admin, admin_h = _make_user(db, "admin")
    res = _make_resource(db)

    # Create review strips HTML tags
    rv = client.post(
        f"/api/v1/resources/{res.id}/reviews",
        json={"rating": 5, "review_text": "<b>Great</b> lecture! <script>x</script>"},
        headers=h1,
    )
    assert rv.status_code == 201, rv.text
    rv_id = rv.json()["id"]
    assert "<b>" not in rv.json()["review_text"]
    assert "<script>" not in rv.json()["review_text"]

    # Duplicate review blocked
    dup = client.post(
        f"/api/v1/resources/{res.id}/reviews",
        json={"rating": 3},
        headers=h1,
    )
    assert dup.status_code == 409

    # IDOR: s2 cannot edit or delete s1's review
    assert (
        client.patch(f"/api/v1/reviews/{rv_id}", json={"rating": 1}, headers=h2).status_code == 404
    )
    assert client.delete(f"/api/v1/reviews/{rv_id}", headers=h2).status_code == 404

    # Public summary reflects published review
    pub_before = client.get(f"/api/v1/resources/{res.id}/reviews").json()
    assert pub_before["review_count"] == 1
    assert pub_before["average_rating"] == 5.0

    # Admin hides review -> excluded from public summary, audited, notifies s1
    mod = client.patch(
        f"/api/v1/admin/reviews/{rv_id}/moderate",
        json={"moderation_status": "hidden", "note": "Contains spam link."},
        headers=admin_h,
    )
    assert mod.status_code == 200
    assert mod.json()["moderation_status"] == "hidden"

    pub_after = client.get(f"/api/v1/resources/{res.id}/reviews").json()
    assert pub_after["review_count"] == 0
    assert pub_after["average_rating"] is None

    # Audit log recorded
    log = (
        db.query(AdminActivityLog)
        .filter_by(action="review.moderate", entity_id=uuid.UUID(rv_id))
        .first()
    )
    assert log is not None

    # Notification delivered ONLY to s1 (not s2)
    s1_notifs = client.get("/api/v1/notifications", headers=h1).json()
    assert s1_notifs["unread_count"] == 1
    notif_id = s1_notifs["items"][0]["id"]
    assert client.get("/api/v1/notifications", headers=h2).json()["unread_count"] == 0
    assert (
        client.patch(f"/api/v1/notifications/{notif_id}/read", headers=h2).status_code == 404
    )
    assert client.patch(f"/api/v1/notifications/{notif_id}/read", headers=h1).status_code == 200
    assert client.get("/api/v1/notifications", headers=h1).json()["unread_count"] == 0


def test_reports_duplicate_guard_piracy_block_and_admin_resolution(
    client: TestClient, db: Session
) -> None:
    _s1, h1 = _make_user(db, "student")
    _admin, admin_h = _make_user(db, "admin")
    res = _make_resource(db)

    # Piracy evidence URL blocked
    bad_ev = client.post(
        f"/api/v1/resources/{res.id}/reports",
        json={
            "report_type": "copyright_violation",
            "description": "Mirror copy hosted externally.",
            "evidence_url": "https://libgen.is/book/123",
        },
        headers=h1,
    )
    assert bad_ev.status_code == 400

    rp = client.post(
        f"/api/v1/resources/{res.id}/reports",
        json={
            "report_type": "broken_link",
            "description": "Video link returns 404 error when opened.",
        },
        headers=h1,
    )
    assert rp.status_code == 201, rp.text
    rp_id = rp.json()["id"]

    # Duplicate open report blocked
    dup = client.post(
        f"/api/v1/resources/{res.id}/reports",
        json={
            "report_type": "broken_link",
            "description": "Still returning 404 error when opened.",
        },
        headers=h1,
    )
    assert dup.status_code == 409

    # Student blocked from admin reports queue
    assert client.get("/api/v1/admin/reports", headers=h1).status_code == 403

    # Admin resolves report -> audit log + notification
    resolved = client.patch(
        f"/api/v1/admin/reports/{rp_id}",
        json={"status": "resolved", "resolution_note": "Confirmed and replaced link."},
        headers=admin_h,
    )
    assert resolved.status_code == 200
    assert resolved.json()["status"] == "resolved"
    assert resolved.json()["resolved_at"] is not None
    assert (
        db.query(AdminActivityLog)
        .filter_by(action="report.resolve", entity_id=uuid.UUID(rp_id))
        .first()
        is not None
    )
    assert client.get("/api/v1/notifications", headers=h1).json()["unread_count"] == 1


def test_contributor_submissions_self_approval_block_and_atomic_publish(
    client: TestClient, db: Session
) -> None:
    _c1, c1_h = _make_user(db, "contributor")
    _c2, c2_h = _make_user(db, "contributor")
    _s1, s1_h = _make_user(db, "student")
    admin, admin_h = _make_user(db, "admin")
    topic = _make_topic(db)

    # Piracy URL rejected
    piracy = client.post(
        "/api/v1/submissions",
        json={
            "submission_type": "new_resource",
            "payload_json": {"title": "Bad Book", "url": "https://z-lib.org/book/1"},
        },
        headers=c1_h,
    )
    assert piracy.status_code == 400

    # Contributor 1 submits a valid free NPTEL course linked to topic
    url = f"https://nptel.ac.in/courses/{uuid.uuid4().hex[:8]}"
    sub = client.post(
        "/api/v1/submissions",
        json={
            "submission_type": "new_resource",
            "target_topic_id": str(topic.id),
            "payload_json": {
                "title": "NPTEL DBMS Lecture",
                "url": url,
                "resource_type": "nptel_course",
                "external_provider": "nptel",
                "language": "en",
                "cost_type": "free",
            },
        },
        headers=c1_h,
    )
    assert sub.status_code == 201, sub.text
    sub_id = sub.json()["id"]

    # Duplicate URL flagged
    dup_sub = client.post(
        "/api/v1/submissions",
        json={
            "submission_type": "new_resource",
            "payload_json": {"title": "Duplicate NPTEL DBMS", "url": url},
        },
        headers=c2_h,
    )
    assert dup_sub.status_code == 201
    assert dup_sub.json()["duplicate_of_submission_id"] == sub_id

    # STRICT: contributor CANNOT self-approve!
    self_app = client.post(
        f"/api/v1/submissions/{sub_id}/review",
        json={"status": "approved"},
        headers=c1_h,
    )
    assert self_app.status_code == 403
    assert self_app.json()["error"]["code"] == "SELF_REVIEW_FORBIDDEN"

    # Student CANNOT review submissions
    assert (
        client.post(
            f"/api/v1/submissions/{sub_id}/review", json={"status": "approved"}, headers=s1_h
        ).status_code
        == 403
    )

    # Admin requests needs_changes -> owner edits & resubmits -> back to pending
    nc = client.patch(
        f"/api/v1/admin/submissions/{sub_id}/review",
        json={"status": "needs_changes", "review_note": "Add short description."},
        headers=admin_h,
    )
    assert nc.status_code == 200
    assert nc.json()["status"] == "needs_changes"

    resub = client.patch(
        f"/api/v1/submissions/{sub_id}",
        json={
            "payload_json": {
                "title": "NPTEL DBMS Lecture",
                "url": url,
                "resource_type": "nptel_course",
                "external_provider": "nptel",
                "language": "en",
                "cost_type": "free",
                "description": "Covers relational theory & normalization.",
            }
        },
        headers=c1_h,
    )
    assert resub.status_code == 200
    assert resub.json()["status"] == "pending"

    # Non-owner contributor CAN peer-triage ('under_review')
    triaged = client.post(
        f"/api/v1/submissions/{sub_id}/review",
        json={"status": "under_review", "review_note": "Checked link, looks valid."},
        headers=c2_h,
    )
    assert triaged.status_code == 200
    assert triaged.json()["status"] == "under_review"

    # STRICT: non-admin contributor CANNOT approve or reject (blocks collusion!)
    peer_app = client.post(
        f"/api/v1/submissions/{sub_id}/review",
        json={"status": "approved", "review_note": "Peer approve attempt."},
        headers=c2_h,
    )
    assert peer_app.status_code == 403
    assert peer_app.json()["error"]["code"] == "ADMIN_APPROVAL_REQUIRED"

    peer_rej = client.post(
        f"/api/v1/submissions/{sub_id}/review",
        json={"status": "rejected"},
        headers=c2_h,
    )
    assert peer_rej.status_code == 403
    assert peer_rej.json()["error"]["code"] == "ADMIN_APPROVAL_REQUIRED"

    # Admin approves -> atomically creates verified Resource + ResourceTopic + audit log!
    approved = client.patch(
        f"/api/v1/admin/submissions/{sub_id}/review",
        json={"status": "approved", "review_note": "Verified official NPTEL link."},
        headers=admin_h,
    )
    assert approved.status_code == 200, approved.text
    created_rid = uuid.UUID(approved.json()["target_resource_id"])
    created_res = db.get(Resource, created_rid)
    assert created_res is not None
    assert created_res.verification_status == "verified"
    assert created_res.metadata_source == "contributor_submission"
    assert (
        db.query(ResourceTopic)
        .filter_by(resource_id=created_rid, topic_id=topic.id)
        .first()
        is not None
    )

    # Terminal state guard: approved submission CANNOT transition to rejected
    bad_flip = client.patch(
        f"/api/v1/admin/submissions/{sub_id}/review",
        json={"status": "rejected"},
        headers=admin_h,
    )
    assert bad_flip.status_code == 409
    assert bad_flip.json()["error"]["code"] == "INVALID_STATE_TRANSITION"

    # Admin self-demotion forbidden & role update audited
    self_demote = client.patch(
        f"/api/v1/admin/users/{admin.id}/role",
        json={"role": "student"},
        headers=admin_h,
    )
    assert self_demote.status_code == 400

    # Append-only audit log trigger still blocks UPDATE/DELETE
    sample_log = db.query(AdminActivityLog).first()
    assert sample_log is not None
    with pytest.raises(Exception), db.begin_nested():  # noqa: B017
        sample_log.action = "tampered"
        db.flush()


def test_audit_state_machines_no_dup_notifs_origin_and_session_revocation(
    client: TestClient, db: Session
) -> None:
    s1, h1 = _make_user(db, "student")
    admin, admin_h = _make_user(db, "admin")
    res = _make_resource(db)

    # Origin validation blocks cross-site mutations
    evil_origin = {**h1, "Origin": "https://evil.example.com"}
    assert (
        client.post(
            f"/api/v1/resources/{res.id}/reviews",
            json={"rating": 4},
            headers=evil_origin,
        ).status_code
        == 403
    )

    # Review removed -> cannot be resurrected to published
    rv = client.post(
        f"/api/v1/resources/{res.id}/reviews",
        json={"rating": 4, "review_text": "Initial feedback"},
        headers=h1,
    )
    assert rv.status_code == 201
    rv_id = rv.json()["id"]
    assert (
        client.patch(
            f"/api/v1/admin/reviews/{rv_id}/moderate",
            json={"moderation_status": "hidden"},
            headers=admin_h,
        ).status_code
        == 200
    )
    # No-op hidden -> hidden does NOT send duplicate notification
    n_count_before = db.query(Notification).filter_by(user_id=s1.id).count()
    assert (
        client.patch(
            f"/api/v1/admin/reviews/{rv_id}/moderate",
            json={"moderation_status": "hidden"},
            headers=admin_h,
        ).status_code
        == 200
    )
    assert db.query(Notification).filter_by(user_id=s1.id).count() == n_count_before

    assert (
        client.patch(
            f"/api/v1/admin/reviews/{rv_id}/moderate",
            json={"moderation_status": "removed"},
            headers=admin_h,
        ).status_code
        == 200
    )
    assert (
        client.patch(
            f"/api/v1/admin/reviews/{rv_id}/moderate",
            json={"moderation_status": "published"},
            headers=admin_h,
        ).status_code
        == 409
    )

    # Report resolved -> cannot revert to open
    rp = client.post(
        f"/api/v1/resources/{res.id}/reports",
        json={"report_type": "wrong_language", "description": "Listed EN but spoken in HI."},
        headers=h1,
    )
    assert rp.status_code == 201
    rp_id = rp.json()["id"]
    assert (
        client.patch(
            f"/api/v1/admin/reports/{rp_id}",
            json={"status": "resolved", "resolution_note": "Updated language metadata."},
            headers=admin_h,
        ).status_code
        == 200
    )
    assert (
        client.patch(
            f"/api/v1/admin/reports/{rp_id}",
            json={"status": "open"},
            headers=admin_h,
        ).status_code
        == 409
    )

    # Admin deactivation revokes active UserSession rows and blocks immediate API access
    sess = UserSession(
        user_id=s1.id,
        refresh_token_hash=f"hash-{uuid.uuid4().hex}",
        csrf_secret=f"csrf-{uuid.uuid4().hex}",
        token_family_id=uuid.uuid4(),
        expires_at=s1.created_at,
    )
    db.add(sess)
    db.flush()

    deact = client.patch(
        f"/api/v1/admin/users/{s1.id}/role",
        json={"role": "student", "is_active": False},
        headers=admin_h,
    )
    assert deact.status_code == 200
    assert deact.json()["is_active"] is False
    db.refresh(sess)
    assert sess.revoked_at is not None
    assert client.get("/api/v1/notifications", headers=h1).status_code == 401

    # Admin self-deactivation and self-role-change are both forbidden
    self_deact = client.patch(
        f"/api/v1/admin/users/{admin.id}/role",
        json={"role": "admin", "is_active": False},
        headers=admin_h,
    )
    assert self_deact.status_code == 400
    assert self_deact.json()["error"]["code"] == "SELF_DEACTIVATION_FORBIDDEN"

    self_demote = client.patch(
        f"/api/v1/admin/users/{admin.id}/role",
        json={"role": "student"},
        headers=admin_h,
    )
    assert self_demote.status_code == 400
    assert self_demote.json()["error"]["code"] == "SELF_ROLE_CHANGE_FORBIDDEN"

    # Admin filtering by is_active returns deactivated user and hides active users
    inactive_res = client.get("/api/v1/admin/users?is_active=false", headers=admin_h)
    assert inactive_res.status_code == 200
    inactive_ids = {u["id"] for u in inactive_res.json()["items"]}
    assert str(s1.id) in inactive_ids
    assert str(admin.id) not in inactive_ids

    # Invalid role input rejected cleanly
    bad_role = client.patch(
        f"/api/v1/admin/users/{s1.id}/role",
        json={"role": "superadmin"},
        headers=admin_h,
    )
    assert bad_role.status_code == 422

    # Admin can promote another user to admin, reactivate them, then demote & deactivate them
    promote = client.patch(
        f"/api/v1/admin/users/{s1.id}/role",
        json={"role": "admin", "is_active": True},
        headers=admin_h,
    )
    assert promote.status_code == 200
    assert promote.json()["role"] == "admin"
    assert promote.json()["is_active"] is True
    assert client.get("/api/v1/admin/users", headers=h1).status_code == 200

    # Admin can demote another admin -> immediately loses admin access
    demote_other = client.patch(
        f"/api/v1/admin/users/{s1.id}/role",
        json={"role": "student"},
        headers=admin_h,
    )
    assert demote_other.status_code == 200
    assert demote_other.json()["role"] == "student"
    assert client.get("/api/v1/admin/users", headers=h1).status_code == 403

    # Admin can deactivate another admin account and revoke their sessions
    admin2, admin2_h = _make_user(db, role="admin")
    sess2 = UserSession(
        user_id=admin2.id,
        refresh_token_hash=f"hash-{uuid.uuid4().hex}",
        csrf_secret=f"csrf-{uuid.uuid4().hex}",
        token_family_id=uuid.uuid4(),
        expires_at=admin2.created_at,
    )
    db.add(sess2)
    db.flush()

    deact_admin2 = client.patch(
        f"/api/v1/admin/users/{admin2.id}/role",
        json={"role": "admin", "is_active": False},
        headers=admin_h,
    )
    assert deact_admin2.status_code == 200
    assert deact_admin2.json()["is_active"] is False
    db.refresh(sess2)
    assert sess2.revoked_at is not None
    assert client.get("/api/v1/admin/users", headers=admin2_h).status_code == 401

    # Reactivating restores access
    react_admin2 = client.patch(
        f"/api/v1/admin/users/{admin2.id}/role",
        json={"role": "admin", "is_active": True},
        headers=admin_h,
    )
    assert react_admin2.status_code == 200
    assert react_admin2.json()["is_active"] is True
    assert client.get("/api/v1/admin/users", headers=admin2_h).status_code == 200
