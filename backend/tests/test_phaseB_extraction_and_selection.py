"""Phase B tests: chunked large-PDF extraction, smart merging, and multi-subject selection."""

import io
import uuid
from collections.abc import Generator
from pathlib import Path

import pymupdf
import pytest
from fastapi.testclient import TestClient
from PIL import Image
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
from app.models.learning_path import UserSelectedSubject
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
from app.services.ai import syllabus_extraction_service
from app.services.ai.syllabus_extraction_service import (
    build_page_chunks,
    extract_structured_syllabus,
    extract_text_from_pdf,
    merge_extracted_chunks,
)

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


def _make_user(db: Session, role: str = "student") -> tuple[User, dict[str, str]]:
    user = User(
        email=f"pb-{uuid.uuid4().hex[:8]}@example.edu",
        password_hash=hash_password("StrongPass@2026!"),
        full_name="PhaseB User",
        role=role,
        is_active=True,
    )
    db.add(user)
    db.flush()
    token, _ = create_access_token(user_id=user.id, role=user.role, session_id=uuid.uuid4())
    return user, {"Authorization": f"Bearer {token}", "Origin": ALLOWED_ORIGIN}


def _create_syllabus_with_subjects(
    db: Session,
    *,
    owner: User | None,
    visibility: str = "private_user",
    approval_status: str = "draft",
) -> tuple[SyllabusVersion, list[Subject]]:
    reg_id = None
    if visibility == "public_official":
        univ = University(
            name=f"Test Univ {uuid.uuid4().hex[:6]}",
            slug=f"test-univ-{uuid.uuid4().hex[:6]}",
            country="India",
        )
        db.add(univ)
        db.flush()
        prog = Programme(
            university_id=univ.id,
            name="B.Tech",
            code="BTECH",
            degree_level="undergraduate",
            duration_years=4.0,
        )
        db.add(prog)
        db.flush()
        reg = AcademicRegulation(
            university_id=univ.id,
            programme_id=prog.id,
            name=f"Reg-{uuid.uuid4().hex[:6]}",
            effective_from_year=2024,
        )
        db.add(reg)
        db.flush()
        reg_id = reg.id

    sv = SyllabusVersion(
        academic_regulation_id=reg_id,
        owner_user_id=owner.id if owner else None,
        visibility=visibility,
        version_label=f"PhaseB-{uuid.uuid4().hex[:6]}",
        effective_year=2026,
        approval_status=approval_status,
    )
    db.add(sv)
    db.flush()

    sem = Semester(
        syllabus_version_id=sv.id,
        semester_number=3,
        label="Semester 3",
        display_order=3,
    )
    db.add(sem)
    db.flush()

    specs = [
        ("CS301", "Data Structures", 4.0, ["Arrays", "Trees"]),
        ("CS302", "Operating Systems", 4.0, ["Processes", "Paging", "Deadlocks"]),
        ("CS303", "Discrete Mathematics", 3.0, ["Logic"]),
    ]
    subjects: list[Subject] = []
    for code, title, credits, topic_titles in specs:
        subj = Subject(
            semester_id=sem.id,
            code=code,
            title=title,
            credits=credits,
            subject_type="core",
        )
        db.add(subj)
        db.flush()
        unit = Unit(subject_id=subj.id, unit_number=1, title=f"Unit 1 of {code}")
        db.add(unit)
        db.flush()
        for idx, t_title in enumerate(topic_titles):
            db.add(
                Topic(
                    unit_id=unit.id,
                    title=t_title,
                    canonical_title=t_title.lower(),
                    display_order=idx,
                )
            )
        subjects.append(subj)
    db.flush()
    return sv, subjects


def test_no_deprecated_fitz_imports_in_app_or_phase4_tests() -> None:
    app_root = Path(__file__).resolve().parent.parent / "app"
    hits: list[str] = []
    for py_file in app_root.rglob("*.py"):
        if "import fitz" in py_file.read_text(encoding="utf-8"):
            hits.append(str(py_file))
    phase4_test = Path(__file__).resolve().parent / "test_phase4_syllabus.py"
    if "import fitz" in phase4_test.read_text(encoding="utf-8"):
        hits.append(str(phase4_test))
    assert hits == [], f"Deprecated fitz imports found: {hits}"


def test_large_50_page_chunking_eliminates_120k_truncation(
    db: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Build a 50-page marked document totaling > 150,000 characters
    pages = []
    for p in range(1, 51):
        body = f"Page {p} UNIQUE_MARKER_{p:02d} " + ("Syllabus topic details. " * 130)
        pages.append(f"[PAGE {p}]\n{body}")
    full_text = "\n\n".join(pages)
    assert len(full_text) > 150_000

    chunks = build_page_chunks(full_text, target_chars=18_000)
    assert len(chunks) > 5
    combined = "\n".join(c.text for c in chunks)
    for p in range(1, 51):
        assert f"UNIQUE_MARKER_{p:02d}" in combined
        assert f"[PAGE {p}]" in combined

    seen_prompts: list[str] = []

    def _fake_llm(_db, *, system_prompt, user_prompt, output_schema, prompt_version):
        _ = (system_prompt, output_schema, prompt_version)
        seen_prompts.append(user_prompt)
        idx = len(seen_prompts)
        payload = ExtractedSyllabusPayload(
            detected_language="en",
            semesters=[
                ExtractedSemester(
                    semester_number=3,
                    label="Semester 3",
                    subjects=[
                        ExtractedSubject(
                            code=f"CS{300 + idx}",
                            title=f"Subject {idx}",
                            units=[
                                ExtractedUnit(
                                    unit_number=1,
                                    title="Core Concepts",
                                    topics=[ExtractedTopic(title=f"Topic {idx}")],
                                )
                            ],
                        )
                    ],
                )
            ],
        )
        return payload, {"cached": False, "model": "gemini-test", "prompt_tokens": 100}

    monkeypatch.setattr(syllabus_extraction_service, "generate_structured_json", _fake_llm)
    merged, usage = extract_structured_syllabus(db, raw_text=full_text, chunk_target_chars=18_000)

    assert len(seen_prompts) == len(chunks)
    assert usage["truncated"] is False
    assert usage["chunks_total"] == len(chunks)
    assert usage["chunks_succeeded"] == len(chunks)
    assert usage["chunks_failed"] == 0
    assert usage["pages_covered"] == list(range(1, 51))
    assert len(merged.semesters[0].subjects) == len(chunks)
    # Continuation context hint passed to chunks after chunk 1
    assert "PREVIOUS_CHUNK_CONTEXT:" in seen_prompts[1]


def test_oversized_single_page_splits_without_dropping_content() -> None:
    lines = [f"Line {i:03d}: " + ("Topic content " * 20) for i in range(1, 150)]
    raw_text = "[PAGE 7]\n" + "\n".join(lines)
    chunks = build_page_chunks(raw_text, target_chars=5_000)
    assert len(chunks) >= 5
    joined = "\n".join(c.text for c in chunks)
    assert "Line 001:" in joined
    assert "Line 149:" in joined
    assert "[PAGE 7 (part 1/" in chunks[0].text


def test_pdf_handles_empty_page_ocr_failure_and_malformed_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Build PDF with 1 digital page, 1 blank page, 1 image-only page whose OCR raises
    img = Image.new("RGB", (400, 120), color="white")
    buf = io.BytesIO()
    img.save(buf, format="PNG")

    pdf_path = tmp_path / "mixed.pdf"
    doc = pymupdf.open()
    p1 = doc.new_page()
    p1.insert_text((50, 80), "CS301 Algorithms Unit 1 Asymptotic Analysis and Recurrence Trees")
    doc.new_page()  # blank page 2
    p3 = doc.new_page()
    p3.insert_image(p3.rect, stream=buf.getvalue())
    doc.save(str(pdf_path))
    doc.close()

    def _boom_ocr(*_args, **_kwargs):
        raise RuntimeError("simulated tesseract failure")

    monkeypatch.setattr(syllabus_extraction_service.pytesseract, "image_to_string", _boom_ocr)
    res = extract_text_from_pdf(pdf_path)
    assert res.page_count == 3
    assert "Asymptotic Analysis" in res.full_text
    assert 2 in res.empty_pages
    assert 3 in res.ocr_failed_pages
    assert any("OCR failed on page 3" in w for w in res.warnings)

    bad_path = tmp_path / "corrupt.pdf"
    bad_path.write_bytes(b"%PDF-1.4 totally broken bytes")
    with pytest.raises(AppError) as exc:
        extract_text_from_pdf(bad_path)
    assert exc.value.code == "CORRUPTED_PDF"


def test_merge_deduplicates_continuations_but_keeps_similar_distinct_subjects() -> None:
    chunk1 = ExtractedSyllabusPayload(
        detected_language="en",
        semesters=[
            ExtractedSemester(
                semester_number=3,
                label="Semester 3",
                subjects=[
                    ExtractedSubject(
                        code="CS301",
                        title="Data Structures & Algorithms",
                        credits=4.0,
                        units=[
                            ExtractedUnit(
                                unit_number=1,
                                title="Foundations",
                                topics=[
                                    ExtractedTopic(
                                        title="Binary Trees",
                                        source_page_number=2,
                                        keywords=["BST"],
                                        subtopics=[ExtractedSubtopic(title="Traversals")],
                                        confidence=0.9,
                                    )
                                ],
                            )
                        ],
                        textbooks=[
                            ExtractedTextbook(
                                raw_citation_text="CLRS Introduction to Algorithms",
                                extracted_title="Introduction to Algorithms",
                            )
                        ],
                    ),
                    ExtractedSubject(code="MA201", title="Engineering Mathematics I", credits=4.0),
                    ExtractedSubject(code="CS401", title="Computer Networks", credits=4.0),
                ],
            )
        ],
    )
    chunk2 = ExtractedSyllabusPayload(
        detected_language="hi",
        semesters=[
            ExtractedSemester(
                semester_number=3,
                label="Semester 3",
                subjects=[
                    # Same real code + compatible title -> MERGE
                    ExtractedSubject(
                        code="CS-301",
                        title="Data Structures and Algorithms",
                        credits=0.0,
                        units=[
                            ExtractedUnit(
                                unit_number=1,
                                title="Foundations",
                                topics=[
                                    ExtractedTopic(
                                        title="Binary Trees",
                                        source_page_number=4,
                                        keywords=["BST", "AVL"],
                                        subtopics=[
                                            ExtractedSubtopic(title="Traversals"),
                                            ExtractedSubtopic(title="Rotations"),
                                        ],
                                        confidence=0.65,
                                    ),
                                    ExtractedTopic(title="Heaps", source_page_number=4),
                                ],
                            ),
                            ExtractedUnit(unit_number=2, title="Graphs"),
                        ],
                        textbooks=[
                            ExtractedTextbook(
                                raw_citation_text="Cormen et al., Introduction to Algorithms",
                                extracted_title="Introduction to Algorithms",
                            )
                        ],
                    ),
                    # Different real code + VERY similar title -> MUST NOT MERGE
                    ExtractedSubject(code="MA202", title="Engineering Mathematics II", credits=4.0),
                    # Same code + completely incompatible title -> MUST NOT MERGE (code typo guard)
                    ExtractedSubject(code="CS401", title="Organic Chemistry", credits=3.0),
                ],
            )
        ],
    )

    merged = merge_extracted_chunks([chunk1, chunk2])
    assert merged.detected_language == "mixed"
    subjs = merged.semesters[0].subjects
    # Expected 5 subjects: CS301 (merged), MA201, CS401 (Networks), MA202, CS401 (Chemistry)
    assert len(subjs) == 5
    cs301 = subjs[0]
    assert cs301.credits == 4.0
    assert len(cs301.units) == 2
    assert len(cs301.units[0].topics) == 2
    bt = cs301.units[0].topics[0]
    assert bt.source_page_number == 2
    assert bt.confidence == 0.65
    assert [st.title for st in bt.subtopics] == ["Traversals", "Rotations"]
    assert bt.keywords == ["BST", "AVL"]
    assert len(cs301.textbooks) == 1
    assert any(s.code == "MA201" for s in subjs)
    assert any(s.code == "MA202" for s in subjs)
    assert {s.title for s in subjs if s.code == "CS401"} == {
        "Computer Networks",
        "Organic Chemistry",
    }


def test_partial_chunk_failure_preserves_succeeded_chunks_and_warns(
    db: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    raw = (
        "[PAGE 1]\n" + ("A" * 800) + "\n\n"
        "[PAGE 2]\n" + ("B" * 800) + "\n\n"
        "[PAGE 3]\n" + ("C" * 800)
    )
    calls = {"n": 0}

    def _flaky_llm(_db, *, system_prompt, user_prompt, output_schema, prompt_version):
        _ = (system_prompt, user_prompt, output_schema, prompt_version)
        calls["n"] += 1
        if calls["n"] == 2:
            raise AppError(
                code="AI_EXTRACTION_FAILED",
                message="Temporary model failure",
                status_code=502,
            )
        return (
            ExtractedSyllabusPayload(
                detected_language="en",
                semesters=[
                    ExtractedSemester(
                        semester_number=3,
                        label="Semester 3",
                        subjects=[
                            ExtractedSubject(code=f"CS10{calls['n']}", title=f"Subj {calls['n']}")
                        ],
                    )
                ],
            ),
            {"cached": False, "model": "gemini-test"},
        )

    monkeypatch.setattr(syllabus_extraction_service, "generate_structured_json", _flaky_llm)
    merged, usage = extract_structured_syllabus(db, raw_text=raw, chunk_target_chars=900)
    assert usage["partial_extraction"] is True
    assert usage["chunks_succeeded"] == 2
    assert usage["chunks_failed"] == 1
    assert usage["failed_chunks"][0]["page_start"] == 2
    assert len(merged.semesters[0].subjects) == 2
    assert any("pages 2-2" in n.lower() for n in merged.notes)


def test_selected_subjects_crud_isolation_preservation_and_validation(
    client: TestClient, db: Session
) -> None:
    user_a, headers_a = _make_user(db)
    user_b, headers_b = _make_user(db)

    sv_a, subjs_a = _create_syllabus_with_subjects(db, owner=user_a)
    sv_other, subjs_other = _create_syllabus_with_subjects(db, owner=user_b)
    sv_pub, subjs_pub = _create_syllabus_with_subjects(
        db, owner=None, visibility="public_official", approval_status="approved"
    )

    # Unauthenticated blocked
    assert client.get(f"/api/v1/syllabus-versions/{sv_a.id}/selected-subjects").status_code == 401
    assert (
        client.put(
            f"/api/v1/syllabus-versions/{sv_a.id}/selected-subjects",
            json={"subject_ids": []},
            headers={"Origin": ALLOWED_ORIGIN},
        ).status_code
        == 401
    )

    # IDOR: User B cannot read or write User A's private syllabus version selections
    assert (
        client.get(
            f"/api/v1/syllabus-versions/{sv_a.id}/selected-subjects", headers=headers_b
        ).status_code
        == 404
    )
    assert (
        client.put(
            f"/api/v1/syllabus-versions/{sv_a.id}/selected-subjects",
            json={"subject_ids": [str(subjs_a[0].id)]},
            headers=headers_b,
        ).status_code
        == 404
    )

    # Cross-version subject injection blocked
    bad_put = client.put(
        f"/api/v1/syllabus-versions/{sv_a.id}/selected-subjects",
        json={"subject_ids": [str(subjs_a[0].id), str(subjs_other[0].id)]},
        headers=headers_a,
    )
    assert bad_put.status_code == 400
    assert bad_put.json()["error"]["code"] == "INVALID_SUBJECT_SELECTION"

    # Invalid preferred_language rejected
    bad_lang = client.put(
        f"/api/v1/syllabus-versions/{sv_a.id}/selected-subjects",
        json={"subject_ids": [str(subjs_a[0].id)], "preferred_language": "fr"},
        headers=headers_a,
    )
    assert bad_lang.status_code == 422

    # Multi-subject selection with duplicate input deduplicated preserving priority_order
    put_res = client.put(
        f"/api/v1/syllabus-versions/{sv_a.id}/selected-subjects",
        json={
            "subject_ids": [str(subjs_a[1].id), str(subjs_a[0].id), str(subjs_a[1].id)],
            "preferred_language": "both",
        },
        headers=headers_a,
    )
    assert put_res.status_code == 200, put_res.text
    body = put_res.json()
    assert body["preferred_language"] == "both"
    assert body["total_available_subjects"] == 3
    assert body["selected_count"] == 2
    assert body["selected_subject_ids"] == [str(subjs_a[1].id), str(subjs_a[0].id)]
    assert body["selected_subjects"][0]["priority_order"] == 0
    assert body["selected_subjects"][0]["topic_count"] == 3
    assert body["selected_subjects"][1]["priority_order"] == 1
    assert body["selected_subjects"][1]["topic_count"] == 2

    # Unselected subject CS303 remains preserved in subjects table
    assert db.get(Subject, subjs_a[2].id) is not None

    # Deselect all works without deleting subjects
    clear_res = client.put(
        f"/api/v1/syllabus-versions/{sv_a.id}/selected-subjects",
        json={"subject_ids": [], "preferred_language": "hi"},
        headers=headers_a,
    )
    assert clear_res.status_code == 200
    assert clear_res.json()["selected_count"] == 0
    assert clear_res.json()["total_available_subjects"] == 3
    assert clear_res.json()["preferred_language"] == "hi"
    assert db.get(Subject, subjs_a[2].id) is not None

    # Select all works
    all_res = client.put(
        f"/api/v1/syllabus-versions/{sv_a.id}/selected-subjects",
        json={"subject_ids": [str(s.id) for s in subjs_a]},
        headers=headers_a,
    )
    assert all_res.status_code == 200
    assert all_res.json()["selected_count"] == 3

    # Shared public syllabus version: User A and User B selections remain completely isolated
    assert (
        client.put(
            f"/api/v1/syllabus-versions/{sv_pub.id}/selected-subjects",
            json={"subject_ids": [str(subjs_pub[0].id)], "preferred_language": "en"},
            headers=headers_a,
        ).status_code
        == 200
    )
    assert (
        client.put(
            f"/api/v1/syllabus-versions/{sv_pub.id}/selected-subjects",
            json={"subject_ids": [str(subjs_pub[2].id)], "preferred_language": "hi"},
            headers=headers_b,
        ).status_code
        == 200
    )
    get_a = client.get(
        f"/api/v1/syllabus-versions/{sv_pub.id}/selected-subjects", headers=headers_a
    ).json()
    get_b = client.get(
        f"/api/v1/syllabus-versions/{sv_pub.id}/selected-subjects", headers=headers_b
    ).json()
    assert get_a["selected_subject_ids"] == [str(subjs_pub[0].id)]
    assert get_b["selected_subject_ids"] == [str(subjs_pub[2].id)]
    assert get_a["preferred_language"] == "en"
    assert get_b["preferred_language"] == "hi"

    persisted_a = list(
        db.execute(
            select(UserSelectedSubject).where(
                UserSelectedSubject.user_id == user_a.id,
                UserSelectedSubject.syllabus_version_id == sv_pub.id,
            )
        )
        .scalars()
        .all()
    )
    assert len(persisted_a) == 1
    assert sv_other.id is not None


def test_local_dev_upload_fallback_reuses_initiated_record(
    client: TestClient,
    db: Session,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """U4 regression: initiate -> local_dev directUpload produces strictly 1 SyllabusUpload row."""
    from app.models.syllabus_upload import SyllabusUpload

    settings = get_settings()
    monkeypatch.setattr(settings, "local_storage_dir", str(tmp_path / "local_uploads"))
    monkeypatch.setattr(settings, "s3_endpoint", "")
    monkeypatch.setattr(settings, "s3_bucket", "")

    user_a, headers_a = _make_user(db)
    _user_b, headers_b = _make_user(db)

    doc = pymupdf.open()
    page = doc.new_page()
    page.insert_text((50, 80), "CS301 Data Structures Unit 1 Arrays and Linked Lists")
    pdf_bytes = doc.tobytes()
    doc.close()

    before_count = db.query(SyllabusUpload).filter_by(user_id=user_a.id).count()
    assert before_count == 0

    init_res = client.post(
        "/api/v1/syllabi/uploads/initiate",
        json={
            "original_filename": "u4_local_dev.pdf",
            "declared_mime_type": "application/pdf",
            "file_size_bytes": len(pdf_bytes),
        },
        headers=headers_a,
    )
    assert init_res.status_code == 201, init_res.text
    init_body = init_res.json()
    assert init_body["storage_mode"] == "local_dev"
    init_id = init_body["upload_id"]

    # User B cannot hijack User A's awaiting_upload row
    idor_res = client.post(
        "/api/v1/syllabi/uploads",
        data={"upload_id": init_id},
        files={"file": ("u4_local_dev.pdf", pdf_bytes, "application/pdf")},
        headers=headers_b,
    )
    assert idor_res.status_code == 404

    # User A finishes local_dev direct upload reusing init_id
    up_res = client.post(
        "/api/v1/syllabi/uploads",
        data={"upload_id": init_id},
        files={"file": ("u4_local_dev.pdf", pdf_bytes, "application/pdf")},
        headers=headers_a,
    )
    assert up_res.status_code == 201, up_res.text
    assert up_res.json()["upload_id"] == init_id
    assert up_res.json()["status"] == "queued"

    rows = db.query(SyllabusUpload).filter_by(user_id=user_a.id).all()
    assert len(rows) == 1
    assert str(rows[0].id) == init_id
    assert rows[0].status == "queued"

    # Reusing already-queued upload_id is rejected
    dup_res = client.post(
        "/api/v1/syllabi/uploads",
        data={"upload_id": init_id},
        files={"file": ("u4_local_dev.pdf", pdf_bytes, "application/pdf")},
        headers=headers_a,
    )
    assert dup_res.status_code == 409
