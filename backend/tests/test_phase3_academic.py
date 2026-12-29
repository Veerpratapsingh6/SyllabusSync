"""Phase 3 integration, RBAC, hierarchy integrity, soft-archive, and versioning tests."""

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
from app.models.academic import SyllabusVersion
from app.models.user import User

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
def api_client(db: Session, monkeypatch: pytest.MonkeyPatch) -> Generator[TestClient, None, None]:
    rate_limiter.reset()
    monkeypatch.setattr(get_settings(), "rate_limit_enabled", False)
    app = create_app()

    def _override_db() -> Generator[Session, None, None]:
        yield db

    app.dependency_overrides[get_db] = _override_db
    with TestClient(app) as client:
        yield client
    app.dependency_overrides.clear()


def _make_user_headers(db: Session, role: str) -> tuple[User, dict[str, str]]:
    user = User(
        email=f"{role}-{uuid.uuid4().hex[:8]}@example.edu",
        password_hash=hash_password("StrongPass@2026!"),
        full_name=f"Test {role.title()}",
        role=role,
        is_active=True,
    )
    db.add(user)
    db.flush()
    token, _ = create_access_token(user_id=user.id, role=user.role, session_id=uuid.uuid4())
    return user, {"Authorization": f"Bearer {token}", "Origin": ALLOWED_ORIGIN}


def test_admin_endpoints_reject_non_admins(api_client: TestClient, db: Session) -> None:
    _, student_h = _make_user_headers(db, "student")
    _, contrib_h = _make_user_headers(db, "contributor")

    assert api_client.get("/api/v1/admin/stats").status_code == 401
    assert api_client.get("/api/v1/admin/stats", headers=student_h).status_code == 403
    assert api_client.get("/api/v1/admin/stats", headers=contrib_h).status_code == 403
    assert api_client.get("/api/v1/admin/activity-logs", headers=student_h).status_code == 403
    assert (
        api_client.post(
            "/api/v1/admin/universities",
            json={"name": "Nope", "slug": f"nope-{uuid.uuid4().hex[:6]}"},
            headers=student_h,
        ).status_code
        == 403
    )


def test_full_hierarchy_crud_versioning_soft_archive_and_audit(
    api_client: TestClient, db: Session
) -> None:
    _admin, admin_h = _make_user_headers(db, "admin")
    slug_a = f"alpha-univ-{uuid.uuid4().hex[:6]}"
    slug_b = f"beta-univ-{uuid.uuid4().hex[:6]}"

    # Create two universities dynamically
    ua = api_client.post(
        "/api/v1/admin/universities",
        json={
            "name": "Alpha Tech University",
            "short_name": "ATU",
            "slug": slug_a,
            "city": "Lucknow",
        },
        headers=admin_h,
    )
    ub = api_client.post(
        "/api/v1/admin/universities",
        json={"name": "Beta State University", "slug": slug_b},
        headers=admin_h,
    )
    assert ua.status_code == 201 and ub.status_code == 201
    ua_id, ub_id = ua.json()["id"], ub.json()["id"]

    # Programmes
    pa = api_client.post(
        "/api/v1/admin/programmes",
        json={"university_id": ua_id, "name": "B.Tech", "code": "BTECH", "duration_years": 4},
        headers=admin_h,
    ).json()
    pb = api_client.post(
        "/api/v1/admin/programmes",
        json={"university_id": ua_id, "name": "M.Tech", "code": "MTECH", "duration_years": 2},
        headers=admin_h,
    ).json()
    p_other = api_client.post(
        "/api/v1/admin/programmes",
        json={"university_id": ub_id, "name": "BCA", "code": "BCA"},
        headers=admin_h,
    ).json()

    # Cross-university department rejected
    bad_dept = api_client.post(
        "/api/v1/admin/departments",
        json={"university_id": ua_id, "programme_id": p_other["id"], "name": "Bad", "code": "BAD"},
        headers=admin_h,
    )
    assert bad_dept.status_code == 400
    assert bad_dept.json()["error"]["code"] == "HIERARCHY_PROGRAMME_MISMATCH"

    # Valid scoped + shared departments
    d_pa = api_client.post(
        "/api/v1/admin/departments",
        json={"university_id": ua_id, "programme_id": pa["id"], "name": "CSE", "code": "CSE"},
        headers=admin_h,
    ).json()
    d_pb = api_client.post(
        "/api/v1/admin/departments",
        json={"university_id": ua_id, "programme_id": pb["id"], "name": "AI", "code": "AI"},
        headers=admin_h,
    ).json()
    d_shared = api_client.post(
        "/api/v1/admin/departments",
        json={"university_id": ua_id, "programme_id": None, "name": "Applied Sci", "code": "AS"},
        headers=admin_h,
    ).json()

    # Cross-programme department on academic regulation rejected
    bad_reg = api_client.post(
        "/api/v1/admin/academic-regulations",
        json={
            "university_id": ua_id,
            "programme_id": pa["id"],
            "department_id": d_pb["id"],
            "name": "Invalid Reg",
            "effective_from_year": 2025,
        },
        headers=admin_h,
    )
    assert bad_reg.status_code == 400
    assert bad_reg.json()["error"]["code"] == "HIERARCHY_DEPARTMENT_PROGRAMME_MISMATCH"

    # Shared department allowed on regulation
    shared_reg = api_client.post(
        "/api/v1/admin/academic-regulations",
        json={
            "university_id": ua_id,
            "programme_id": pa["id"],
            "department_id": d_shared["id"],
            "name": "Shared Reg",
            "effective_from_year": 2024,
        },
        headers=admin_h,
    )
    assert shared_reg.status_code == 201

    reg = api_client.post(
        "/api/v1/admin/academic-regulations",
        json={
            "university_id": ua_id,
            "programme_id": pa["id"],
            "department_id": d_pa["id"],
            "name": "R-2025",
            "effective_from_year": 2025,
        },
        headers=admin_h,
    ).json()

    # Create syllabus v1 -> semester -> subject -> unit -> topic -> subtopic
    sv1 = api_client.post(
        "/api/v1/admin/syllabus-versions",
        json={
            "academic_regulation_id": reg["id"],
            "visibility": "public_official",
            "version_label": "v1.0",
            "effective_year": 2025,
        },
        headers=admin_h,
    ).json()
    assert sv1["approval_status"] == "draft"

    sem = api_client.post(
        "/api/v1/admin/semesters",
        json={"syllabus_version_id": sv1["id"], "semester_number": 3, "label": "Semester 3"},
        headers=admin_h,
    ).json()
    subj = api_client.post(
        "/api/v1/admin/subjects",
        json={"semester_id": sem["id"], "code": "CS301", "title": "DBMS", "credits": 4},
        headers=admin_h,
    ).json()
    unit = api_client.post(
        "/api/v1/admin/units",
        json={"subject_id": subj["id"], "unit_number": 1, "title": "Relational Model"},
        headers=admin_h,
    ).json()
    topic = api_client.post(
        "/api/v1/admin/topics",
        json={"unit_id": unit["id"], "title": "Normalization", "difficulty_level": "intermediate"},
        headers=admin_h,
    ).json()
    api_client.post(
        "/api/v1/admin/subtopics",
        json={"topic_id": topic["id"], "title": "BCNF"},
        headers=admin_h,
    )

    # Draft version hidden from public until approved
    assert api_client.get(f"/api/v1/syllabus-versions/{sv1['id']}").status_code == 404

    # Approve v1
    approved_v1 = api_client.post(
        f"/api/v1/admin/syllabus-versions/{sv1['id']}/approve",
        json={"supersede_previous": False},
        headers=admin_h,
    )
    assert approved_v1.status_code == 200
    assert approved_v1.json()["approval_status"] == "approved"

    # Public drill-down works
    pub_subj = api_client.get(f"/api/v1/subjects/{subj['id']}")
    assert pub_subj.status_code == 200
    assert len(pub_subj.json()["units"][0]["topics"][0]["subtopics"]) == 1

    pub_topic = api_client.get(f"/api/v1/topics/{topic['id']}")
    assert pub_topic.status_code == 200
    assert "coverage_summary" in pub_topic.json()
    assert "student_progress" in pub_topic.json()

    # Clone v1 -> v2 with structure preserved; v1 remains untouched
    sv2 = api_client.post(
        f"/api/v1/admin/syllabus-versions/{sv1['id']}/new-revision",
        json={"version_label": "v2.0", "clone_structure": True},
        headers=admin_h,
    )
    assert sv2.status_code == 201
    sv2_data = sv2.json()
    assert sv2_data["previous_version_id"] == sv1["id"]

    sv2_tree = api_client.get(f"/api/v1/syllabus-versions/{sv2_data['id']}", headers=admin_h).json()
    assert len(sv2_tree["semesters"]) == 1
    assert sv2_tree["semesters"][0]["subjects"][0]["code"] == "CS301"

    # Approve v2 superseding v1
    api_client.post(
        f"/api/v1/admin/syllabus-versions/{sv2_data['id']}/approve",
        json={"supersede_previous": True},
        headers=admin_h,
    )
    old_sv1 = db.get(SyllabusVersion, uuid.UUID(sv1["id"]))
    assert old_sv1 is not None and old_sv1.approval_status == "superseded"

    # Reassigning referenced department blocked by DB trigger / service
    bad_reassign = api_client.patch(
        f"/api/v1/admin/departments/{d_pa['id']}",
        json={"programme_id": pb["id"]},
        headers=admin_h,
    )
    assert bad_reassign.status_code in (400, 409)

    # Soft-archive & restore university
    arch = api_client.post(f"/api/v1/admin/universities/{ub_id}/archive", headers=admin_h)
    assert arch.status_code == 200 and arch.json()["is_archived"] is True
    assert api_client.get(f"/api/v1/universities/{ub_id}").status_code == 404

    rest = api_client.post(f"/api/v1/admin/universities/{ub_id}/restore", headers=admin_h)
    assert rest.status_code == 200 and rest.json()["is_archived"] is False

    # Audit logs & live stats populated
    stats = api_client.get("/api/v1/admin/stats", headers=admin_h).json()
    assert stats["universities"] >= 2
    assert stats["subjects"] >= 2  # v1 + cloned v2
    logs = api_client.get("/api/v1/admin/activity-logs", headers=admin_h).json()
    actions = {entry["action"] for entry in logs["items"]}
    assert "university.create" in actions
    assert "syllabus_version.new_revision" in actions
    assert "syllabus_version.approve" in actions
    assert "university.archive" in actions
    assert "university.restore" in actions


def test_private_syllabus_version_idor_protection(api_client: TestClient, db: Session) -> None:
    user_a, headers_a = _make_user_headers(db, "student")
    _user_b, headers_b = _make_user_headers(db, "student")
    _admin, admin_h = _make_user_headers(db, "admin")

    priv = SyllabusVersion(
        owner_user_id=user_a.id,
        visibility="private_user",
        version_label="private-pdf-v1",
        approval_status="draft",
    )
    db.add(priv)
    db.flush()

    url = f"/api/v1/syllabus-versions/{priv.id}"
    assert api_client.get(url).status_code == 404
    assert api_client.get(url, headers=headers_b).status_code == 404
    assert api_client.get(url, headers=headers_a).status_code == 200
    assert api_client.get(url, headers=admin_h).status_code == 200
