"""Phase 4 tests: pdf_security, PyMuPDF + Tesseract OCR, queue, validation, and API workflow."""

import io
import shutil
import tempfile
import uuid
from collections.abc import Generator
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pymupdf
import pytest
from fastapi.testclient import TestClient
from PIL import Image, ImageDraw, ImageFont
from sqlalchemy.orm import Session

from app.config import get_settings
from app.core.exceptions import AppError
from app.core.pdf_security import sanitize_pdf_filename, validate_declared_upload, verify_pdf_file
from app.core.security import create_access_token, hash_password
from app.database import engine, get_db
from app.main import create_app
from app.models.academic import Semester, Subject, Topic
from app.models.ops import BackgroundJob
from app.models.syllabus_upload import SyllabusExtractionRun, SyllabusUpload
from app.models.user import User
from app.schemas.ai_outputs import (
    ExtractedSemester,
    ExtractedSubject,
    ExtractedSubtopic,
    ExtractedSyllabusPayload,
    ExtractedTextbook,
    ExtractedTopic,
    ExtractedUnit,
)
from app.services import job_queue_service, syllabus_workflow_service
from app.services.ai.syllabus_extraction_service import (
    detect_language,
    extract_text_from_pdf,
    scrub_obvious_pii,
)
from app.services.ai.syllabus_validation_service import validate_extracted_syllabus

ALLOWED_ORIGIN = "http://localhost:5173"


def _make_digital_pdf(text: str, *, width: float = 595, height: float = 842) -> bytes:
    doc = pymupdf.open()
    page = doc.new_page(width=width, height=height)
    page.insert_text((50, 80), text, fontsize=12)
    data = doc.tobytes()
    doc.close()
    return data


def _make_scanned_pdf(text: str) -> bytes:
    """Create a real image-only PDF with zero digital text layer to exercise Tesseract OCR."""
    img = Image.new("RGB", (1200, 300), color="white")
    draw = ImageDraw.Draw(img)
    try:
        font = ImageFont.truetype("arial.ttf", 40)
    except OSError:
        font = ImageFont.load_default()
    draw.text((40, 100), text, fill="black", font=font)
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    doc = pymupdf.open()
    page = doc.new_page(width=600, height=200)
    page.insert_image(page.rect, stream=buf.getvalue())
    data = doc.tobytes()
    doc.close()
    return data


@pytest.fixture
def temp_storage(monkeypatch: pytest.MonkeyPatch) -> Generator[Path, None, None]:
    tmp_dir = Path(tempfile.mkdtemp(prefix="ss_test_storage_"))
    settings = get_settings()
    monkeypatch.setattr(settings, "local_storage_dir", str(tmp_dir))
    monkeypatch.setattr(settings, "s3_endpoint", "")
    monkeypatch.setattr(settings, "s3_bucket", "")
    try:
        yield tmp_dir
    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)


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
def client(
    db: Session, temp_storage: Path, monkeypatch: pytest.MonkeyPatch
) -> Generator[TestClient, None, None]:
    _ = temp_storage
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
        email=f"u-{uuid.uuid4().hex[:8]}@example.edu",
        password_hash=hash_password("StrongPass@2026!"),
        full_name="Phase4 User",
        role=role,
        is_active=True,
    )
    db.add(user)
    db.flush()
    token, _ = create_access_token(user_id=user.id, role=user.role, session_id=uuid.uuid4())
    return user, {"Authorization": f"Bearer {token}", "Origin": ALLOWED_ORIGIN}


def test_pdf_security_validations(tmp_path: Path) -> None:
    assert sanitize_pdf_filename("../../evil\\syllabus\x00.exe") == "syllabus.exe.pdf"

    with pytest.raises(AppError) as exc:
        validate_declared_upload(
            filename="notes.txt", declared_mime="text/plain", file_size_bytes=100
        )
    assert exc.value.code == "INVALID_FILE_TYPE"

    with pytest.raises(AppError) as exc:
        validate_declared_upload(
            filename="huge.pdf", declared_mime="application/pdf", file_size_bytes=20_000_000
        )
    assert exc.value.code == "INVALID_FILE_SIZE"

    # Fake signature rejected
    fake_pdf = tmp_path / "fake.pdf"
    fake_pdf.write_bytes(b"NOT A PDF CONTENT")
    with pytest.raises(AppError) as exc:
        verify_pdf_file(fake_pdf)
    assert exc.value.code == "INVALID_PDF_SIGNATURE"

    # Malicious /JavaScript PDF rejected
    js_pdf = tmp_path / "evil.pdf"
    js_pdf.write_bytes(b"%PDF-1.4\n1 0 obj << /JavaScript (alert(1)) >> endobj\n%%EOF")
    with pytest.raises(AppError) as exc:
        verify_pdf_file(js_pdf)
    assert exc.value.code == "UNSAFE_PDF_CONTENT"

    # Huge page dimension (decompression-bomb geometry) rejected
    bomb_pdf = tmp_path / "bomb.pdf"
    bomb_pdf.write_bytes(_make_digital_pdf("Hi", width=10000, height=10000))
    with pytest.raises(AppError) as exc:
        verify_pdf_file(bomb_pdf)
    assert exc.value.code == "PDF_PAGE_TOO_LARGE"

    # Valid PDF passes
    valid_pdf = tmp_path / "valid.pdf"
    valid_pdf.write_bytes(_make_digital_pdf("Unit 1: Database Systems and Normalization"))
    meta = verify_pdf_file(valid_pdf)
    assert meta.page_count == 1
    assert meta.verified_mime_type == "application/pdf"
    assert len(meta.sha256_hash) == 64


def test_pymupdf_and_real_tesseract_ocr_extraction(tmp_path: Path) -> None:
    digital = tmp_path / "digital.pdf"
    digital.write_bytes(
        _make_digital_pdf(
            "CS301 Database Management Systems Unit 1 Relational Model and Normalization BCNF"
        )
    )
    res_digital = extract_text_from_pdf(digital)
    assert res_digital.used_ocr is False
    assert res_digital.detected_language == "en"
    assert "Normalization" in res_digital.full_text

    scanned = tmp_path / "scanned.pdf"
    scanned.write_bytes(_make_scanned_pdf("CS301 DBMS Normalization"))
    res_ocr = extract_text_from_pdf(scanned)
    assert res_ocr.used_ocr is True
    assert res_ocr.ocr_engine_used and "eng+hin" in res_ocr.ocr_engine_used
    assert "DBMS" in res_ocr.full_text.upper()

    assert detect_language("डेटाबेस प्रबंधन प्रणाली नॉर्मलाइजेशन") == "hi"
    assert detect_language("CS301 डेटाबेस नॉर्मलाइजेशन DBMS") == "mixed"
    scrubbed = scrub_obvious_pii("Contact john@univ.edu or +91 9876543210 for syllabus.")
    assert "john@univ.edu" not in scrubbed
    assert "9876543210" not in scrubbed


def test_syllabus_validation_flags_duplicates_gaps_and_low_confidence() -> None:
    payload = ExtractedSyllabusPayload(
        detected_language="en",
        semesters=[
            ExtractedSemester(
                semester_number=3,
                label="Semester 3",
                subjects=[
                    ExtractedSubject(
                        code="CS301",
                        title="DBMS",
                        credits=4.0,
                        units=[
                            ExtractedUnit(
                                unit_number=1,
                                title="Relational Model",
                                topics=[
                                    ExtractedTopic(title="Relational Algebra", confidence=0.9),
                                    ExtractedTopic(
                                        title="Relational Algebra", confidence=0.45
                                    ),
                                ],
                            ),
                            ExtractedUnit(unit_number=3, title="Transactions"),
                        ],
                    )
                ],
            )
        ],
    )
    report = validate_extracted_syllabus(payload)
    assert any(w["code"] == "UNIT_NUMBERING_GAP" for w in report.validation_issues)
    assert any(d["kind"] == "duplicate_or_similar_topic" for d in report.duplicate_warnings)
    assert len(report.low_confidence_items) == 1
    assert report.summary["topics"] == 2


def test_durable_job_queue_dedup_retry_stale_recovery_and_cancel(db: Session) -> None:
    user, _ = _make_user(db)
    j1, created1 = job_queue_service.enqueue_job(
        db,
        job_type="verify_and_extract_syllabus",
        payload={"upload_id": "up-123"},
        requested_by_user_id=user.id,
        priority=10_000,
        max_attempts=2,
        dedup_key="upload_id",
        dedup_value="up-123",
    )
    j2, created2 = job_queue_service.enqueue_job(
        db,
        job_type="verify_and_extract_syllabus",
        payload={"upload_id": "up-123"},
        requested_by_user_id=user.id,
        priority=10_000,
        dedup_key="upload_id",
        dedup_value="up-123",
    )
    assert created1 is True
    assert created2 is False
    assert j1.id == j2.id

    claimed = job_queue_service.claim_next_job(db, worker_id="test-worker-1")
    assert claimed is not None and claimed.id == j1.id
    assert claimed.status == "running"
    assert claimed.attempts == 1

    # Running job cannot be cancelled
    with pytest.raises(AppError) as exc:
        job_queue_service.cancel_job(db, job=claimed)
    assert exc.value.code == "JOB_NOT_CANCELLABLE"

    # Simulate stale crashed lock recovery
    claimed.locked_at = datetime.now(UTC) - timedelta(hours=1)
    db.commit()
    assert job_queue_service.recover_stale_locks(db) == 1
    db.refresh(claimed)
    assert claimed.status == "queued"

    # Cancel queued job works
    cancelled = job_queue_service.cancel_job(db, job=claimed)
    assert cancelled.status == "cancelled"


def test_full_upload_extract_edit_confirm_and_idor(
    client: TestClient,
    db: Session,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    user_a, headers_a = _make_user(db)
    _user_b, headers_b = _make_user(db)

    fake_extracted = ExtractedSyllabusPayload(
        detected_language="en",
        semesters=[
            ExtractedSemester(
                semester_number=3,
                label="Semester 3",
                subjects=[
                    ExtractedSubject(
                        code="CS301",
                        title="Database Management Systems",
                        credits=4.0,
                        units=[
                            ExtractedUnit(
                                unit_number=1,
                                title="Relational Concepts",
                                topics=[
                                    ExtractedTopic(
                                        title="Normalization",
                                        subtopics=[ExtractedSubtopic(title="BCNF")],
                                        confidence=0.88,
                                    )
                                ],
                            )
                        ],
                        textbooks=[
                            ExtractedTextbook(
                                raw_citation_text="Silberschatz, Database System Concepts",
                                extracted_title="Database System Concepts",
                                extracted_author="Silberschatz",
                                confidence=0.82,
                            )
                        ],
                    )
                ],
            )
        ],
    )

    monkeypatch.setattr(
        syllabus_workflow_service,
        "extract_structured_syllabus",
        lambda _db, raw_text: (
            fake_extracted,
            {"cached": False, "model": "gemini-2.5-flash", "prompt_version": "v1"},
        ),
    )

    pdf_bytes = _make_digital_pdf(
        "Semester 3 CS301 Database Management Systems Unit 1 Relational Concepts Normalization BCNF"
    )
    up_res = client.post(
        "/api/v1/syllabi/uploads",
        files={"file": ("dbms_syllabus.pdf", pdf_bytes, "application/pdf")},
        headers=headers_a,
    )
    assert up_res.status_code == 201, up_res.text
    upload_id = up_res.json()["upload_id"]
    job_id = up_res.json()["job_id"]

    # User B cannot access User A's upload or job
    assert client.get(f"/api/v1/syllabi/uploads/{upload_id}", headers=headers_b).status_code == 404
    assert client.get(f"/api/v1/jobs/{job_id}", headers=headers_b).status_code == 404

    # Worker executes extraction job cleanly
    job = db.get(BackgroundJob, uuid.UUID(job_id))
    assert job is not None
    syllabus_workflow_service.execute_extraction_job(db, job=job)
    job_queue_service.complete_job(db, job_id=job.id)

    detail = client.get(f"/api/v1/syllabi/uploads/{upload_id}", headers=headers_a)
    assert detail.status_code == 200
    body = detail.json()
    assert body["status"] == "needs_review"
    assert body["detected_language"] == "en"
    assert len(body["runs"]) == 1

    # Save human draft edit; verify raw AI JSON remains preserved untouched
    edited = fake_extracted.model_copy(deep=True)
    edited.semesters[0].subjects[0].units[0].topics.append(
        ExtractedTopic(title="Transaction Management", confidence=1.0)
    )
    patch_res = client.patch(
        f"/api/v1/syllabi/uploads/{upload_id}/draft",
        json={"payload": edited.model_dump(mode="json")},
        headers=headers_a,
    )
    assert patch_res.status_code == 200

    run_row = db.get(SyllabusExtractionRun, uuid.UUID(body["latest_run_id"]))
    assert run_row is not None
    assert len(run_row.raw_json_output["semesters"][0]["subjects"][0]["units"][0]["topics"]) == 1
    assert (
        len(run_row.validated_json_output["semesters"][0]["subjects"][0]["units"][0]["topics"])
        == 2
    )

    # Confirm promotes transactionally into syllabus_versions
    conf = client.post(
        f"/api/v1/syllabi/uploads/{upload_id}/confirm",
        json={
            "version_label": "My DBMS Syllabus v1",
            "effective_year": 2026,
            "visibility": "private_user",
        },
        headers=headers_a,
    )
    assert conf.status_code == 200, conf.text
    sv_id = uuid.UUID(conf.json()["syllabus_version_id"])
    assert conf.json()["counts"]["topics"] == 2
    assert conf.json()["counts"]["textbooks"] == 1

    # Verify DB records created with human verification kept separate
    sem = db.query(Semester).filter_by(syllabus_version_id=sv_id).one()
    subj = db.query(Subject).filter_by(semester_id=sem.id).one()
    assert subj.code == "CS301"
    topics = db.query(Topic).all()
    assert all(t.is_verified_structure is False for t in topics)

    # Re-confirm and delete confirmed upload blocked
    assert (
        client.post(
            f"/api/v1/syllabi/uploads/{upload_id}/confirm",
            json={"version_label": "Dup", "visibility": "private_user"},
            headers=headers_a,
        ).status_code
        == 409
    )
    assert (
        client.delete(f"/api/v1/syllabi/uploads/{upload_id}", headers=headers_a).status_code == 409
    )
    assert db.get(SyllabusUpload, uuid.UUID(upload_id)) is not None
    assert user_a.id is not None
