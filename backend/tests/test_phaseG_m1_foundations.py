"""Phase G Milestone 1 tests: migration 0017 schemas, G2 study aids, G3 practice engine."""

import uuid
from collections.abc import Generator
from datetime import date, timedelta
from decimal import Decimal

import pytest
from google.genai._transformers import t_schema
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.exceptions import AppError
from app.core.security import hash_password
from app.database import engine
from app.models.academic import Semester, Subject, SyllabusVersion, Topic, Unit
from app.models.learning_practice import PracticeAttempt, PracticeQuestion
from app.models.planner import StudyPlan, StudyPlanTask, UserProgress
from app.models.resource import Resource, ResourceTopic
from app.models.user import User
from app.schemas.smart_learning import (
    AIPracticeQuestionItem,
    AIPracticeQuestionsOutput,
    AIStudyAidOutput,
    AIStudyAidSection,
)
from app.services import transcript_service
from app.services.ai import learning_assistant_service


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


def _make_user(db: Session, role: str = "student") -> User:
    user = User(
        email=f"pg-m1-{role}-{uuid.uuid4().hex[:8]}@example.edu",
        full_name=f"Private Name {uuid.uuid4().hex[:4]}",
        password_hash=hash_password("Str0ng!Pass#2026"),
        role=role,
        is_active=True,
    )
    db.add(user)
    db.flush()
    return user


def _make_private_topic(db: Session, owner: User) -> tuple[SyllabusVersion, Subject, Topic]:
    sv = SyllabusVersion(
        academic_regulation_id=None,
        owner_user_id=owner.id,
        visibility="private_user",
        version_label=f"PG-{uuid.uuid4().hex[:6]}",
        approval_status="draft",
    )
    db.add(sv)
    db.flush()
    sem = Semester(syllabus_version_id=sv.id, semester_number=3, label="Sem 3", display_order=3)
    db.add(sem)
    db.flush()
    subj = Subject(
        semester_id=sem.id,
        code=f"PG{uuid.uuid4().hex[:4].upper()}",
        title="Computer Networks",
        credits=Decimal("4.0"),
    )
    db.add(subj)
    db.flush()
    unit = Unit(subject_id=subj.id, unit_number=1, title="Transport Layer")
    db.add(unit)
    db.flush()
    topic = Topic(
        unit_id=unit.id,
        title="TCP Congestion Control",
        canonical_title="tcp congestion control",
        description="Slow start, congestion avoidance, fast retransmit, fast recovery.",
        keywords_json=["tcp", "slow start", "aimd"],
    )
    db.add(topic)
    db.flush()
    return sv, subj, topic


def test_genai_schema_compatibility_for_phase_g_outputs() -> None:
    """Confirm Google GenAI Schema conversion accepts both Phase G output schemas."""
    for schema_cls in (AIStudyAidOutput, AIPracticeQuestionsOutput):
        converted = t_schema(None, schema_cls)
        assert converted is not None
        raw = schema_cls.model_json_schema()
        assert "exclusiveMinimum" not in str(raw)
        assert "exclusiveMaximum" not in str(raw)


def test_g2_study_aids_grounding_caching_pii_guard_and_idor(
    db: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    owner = _make_user(db, "student")
    stranger = _make_user(db, "student")
    admin = _make_user(db, "admin")
    _sv, _subj, topic = _make_private_topic(db, owner)

    # 1) Syllabus-only grounding when no compliant transcript exists
    llm_calls = 0
    seen_prompts: list[str] = []

    def _mock_aid(_db, *, system_prompt, user_prompt, output_schema, **_kw):
        nonlocal llm_calls
        llm_calls += 1
        seen_prompts.append(f"{system_prompt}\n{user_prompt}")
        assert output_schema is AIStudyAidOutput
        return (
            AIStudyAidOutput(
                title="TCP Congestion Control Explained",
                overview="TCP prevents network collapse by adjusting the congestion window.",
                sections=[
                    AIStudyAidSection(
                        heading="Slow Start",
                        body="Window starts small and doubles each RTT until ssthresh.",
                    )
                ],
                key_takeaways=["AIMD balances fairness and efficiency."],
                worked_example="RTT1: cwnd=1, RTT2: cwnd=2, RTT3: cwnd=4.",
            ),
            {"model": "test-gemini-g"},
        )

    monkeypatch.setattr(
        learning_assistant_service.base_llm_client, "generate_structured_json", _mock_aid
    )

    aid1 = learning_assistant_service.generate_topic_study_aid(
        db,
        topic_id=topic.id,
        user=owner,
        aid_type="explain",
        difficulty="beginner",
        language="en",
    )
    assert aid1["grounding_mode"] == "syllabus_only"
    assert aid1["cached_from_db"] is False
    assert llm_calls == 1
    # Zero PII leaked into prompt
    assert owner.email not in seen_prompts[0]
    assert owner.full_name not in seen_prompts[0]
    assert str(owner.id) not in seen_prompts[0]

    # 2) Re-requesting without force reuses DB row (0 extra LLM calls!)
    aid2 = learning_assistant_service.generate_topic_study_aid(
        db,
        topic_id=topic.id,
        user=owner,
        aid_type="explain",
        difficulty="beginner",
        language="en",
    )
    assert aid2["id"] == aid1["id"]
    assert aid2["cached_from_db"] is True
    assert llm_calls == 1

    # 3) Stranger blocked from reading or generating private topic study aids
    with pytest.raises(AppError) as ei:
        learning_assistant_service.get_topic_study_aids(db, topic_id=topic.id, user=stranger)
    assert ei.value.status_code == 403

    # 4) Transcript-grounded mode when compliant transcript exists
    res = Resource(
        resource_type="youtube_video",
        title="TCP Congestion Lecture",
        url=f"https://www.youtube.com/watch?v={uuid.uuid4().hex[:11]}",
        canonical_url=f"https://www.youtube.com/watch?v={uuid.uuid4().hex[:11]}",
        external_provider="youtube",
        language="en",
        cost_type="free",
        legal_link_type="official_free",
        metadata_source="youtube_api",
    )
    db.add(res)
    db.flush()
    db.add(
        ResourceTopic(
            resource_id=res.id,
            topic_id=topic.id,
            relevance_score=Decimal("0.9"),
            mapping_origin="ai_discovery",
        )
    )
    transcript_service.submit_transcript(
        db,
        resource_id=res.id,
        actor=admin,
        source_type="creator_oauth_caption",
        fmt="plain",
        language="en",
        content="Slow start increases cwnd exponentially until reaching ssthresh.",
    )
    aid_tx = learning_assistant_service.generate_topic_study_aid(
        db,
        topic_id=topic.id,
        user=owner,
        aid_type="notes",
        difficulty="exam_ready",
        language="en",
    )
    assert aid_tx["grounding_mode"] == "transcript_grounded"
    assert len(aid_tx["grounding_sources_json"]) == 1

    # 5) Provider unavailable raises honest AppError (never fabricates content)
    def _down(*_a, **_kw):
        raise AppError(code="GEMINI_NOT_CONFIGURED", message="Key missing.", status_code=503)

    monkeypatch.setattr(
        learning_assistant_service.base_llm_client, "generate_structured_json", _down
    )
    with pytest.raises(AppError) as ei:
        learning_assistant_service.generate_topic_study_aid(
            db,
            topic_id=topic.id,
            user=owner,
            aid_type="summary",
            difficulty="beginner",
            language="en",
        )
    assert ei.value.code == "GEMINI_NOT_CONFIGURED"


def test_g3_practice_dedup_hidden_answers_grading_and_progress_isolation(
    db: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    owner = _make_user(db, "student")
    stranger = _make_user(db, "student")
    sv, subj, topic = _make_private_topic(db, owner)

    # Pre-existing progress & planner task MUST remain completely untouched!
    prog = UserProgress(
        user_id=owner.id,
        syllabus_version_id=sv.id,
        topic_id=topic.id,
        status="in_progress",
        completion_percent=50,
        personal_notes="Still studying fast recovery.",
    )
    db.add(prog)
    plan = StudyPlan(
        user_id=owner.id,
        syllabus_version_id=sv.id,
        subject_id=subj.id,
        title="Networks Plan",
        daily_study_hours=Decimal("2.00"),
        start_date=date.today(),
        target_completion_date=date.today() + timedelta(days=7),
        preferred_language="en",
    )
    db.add(plan)
    db.flush()
    task = StudyPlanTask(
        study_plan_id=plan.id,
        topic_id=topic.id,
        week_number=1,
        scheduled_date=date.today(),
        estimated_minutes=60,
        task_type="learn",
        is_completed=False,
        task_status="in_progress",
    )
    db.add(task)
    db.flush()

    def _mock_mcqs(*_a, **_kw):
        return (
            AIPracticeQuestionsOutput(
                questions=[
                    AIPracticeQuestionItem(
                        stem="During TCP slow start, how does cwnd grow per RTT?",
                        options=["Linearly", "Exponentially", "Stays constant", "Halves"],
                        correct_option_index=1,
                        explanation="Slow start doubles cwnd each RTT until ssthresh.",
                    ),
                    # Duplicate stem (different punctuation/casing) -> MUST be filtered!
                    AIPracticeQuestionItem(
                        stem="during tcp slow start how does cwnd grow per rtt",
                        options=["Linearly", "Exponentially", "Stays constant", "Halves"],
                        correct_option_index=1,
                        explanation="Duplicate should be skipped.",
                    ),
                    # Distinct valid question
                    AIPracticeQuestionItem(
                        stem="Which event triggers TCP congestion avoidance?",
                        options=[
                            "cwnd reaches ssthresh",
                            "SYN received",
                            "FIN received",
                            "ARP timeout",
                        ],
                        correct_option_index=0,
                        explanation="Once cwnd >= ssthresh, TCP enters additive increase.",
                    ),
                ]
            ),
            {"model": "test-gemini-g"},
        )

    monkeypatch.setattr(
        learning_assistant_service.base_llm_client, "generate_structured_json", _mock_mcqs
    )

    generated = learning_assistant_service.generate_practice_questions(
        db, topic_id=topic.id, user=owner, count=3, difficulty="intermediate", language="en"
    )
    assert len(generated) == 2  # Duplicate stem filtered!

    # Pre-submission list MUST NEVER include correct_option_index or explanation!
    listed = learning_assistant_service.list_practice_questions(db, topic_id=topic.id, user=owner)
    assert len(listed) == 2
    for q in listed:
        assert "correct_option_index" not in q
        assert "explanation" not in q

    # Cross-user access denied
    with pytest.raises(AppError) as ei:
        learning_assistant_service.list_practice_questions(db, topic_id=topic.id, user=stranger)
    assert ei.value.status_code == 403

    # Duplicate question answer rejected
    with pytest.raises(AppError) as ei:
        learning_assistant_service.submit_practice_attempt(
            db,
            topic_id=topic.id,
            user=owner,
            answers=[
                {"question_id": listed[0]["id"], "selected_option_index": 0},
                {"question_id": listed[0]["id"], "selected_option_index": 1},
            ],
        )
    assert ei.value.code == "DUPLICATE_QUESTION_ANSWER"

    # Submit 1 right, 1 wrong -> server grades & reveals explanations post-submission
    q_by_kw = {("slow start" in q["stem"].lower()): q for q in listed}
    res = learning_assistant_service.submit_practice_attempt(
        db,
        topic_id=topic.id,
        user=owner,
        answers=[
            {"question_id": q_by_kw[True]["id"], "selected_option_index": 1},  # right
            {"question_id": q_by_kw[False]["id"], "selected_option_index": 2},  # wrong
        ],
    )
    assert res["score"] == 1
    assert res["total_questions"] == 2
    assert res["accuracy_percent"] == 50.0
    assert res["progress_modified"] is False
    for graded in res["answers"]:
        assert "correct_option_index" in graded
        assert "explanation" in graded and len(graded["explanation"]) > 5

    # Quiz attempt NEVER modifies UserProgress or StudyPlanTask!
    db.refresh(prog)
    db.refresh(task)
    assert prog.status == "in_progress"
    assert prog.completion_percent == 50
    assert prog.personal_notes == "Still studying fast recovery."
    assert task.is_completed is False
    assert task.task_status == "in_progress"

    # Check DB CHECK constraint rejects score > total_questions
    with pytest.raises(IntegrityError), db.begin_nested():
        db.add(
            PracticeAttempt(
                user_id=owner.id,
                topic_id=topic.id,
                score=3,
                total_questions=2,
                answers_json=[],
            )
        )
        db.flush()

    # Check DB unique index rejects duplicate PracticeQuestion stem_hash
    existing_q = db.query(PracticeQuestion).filter_by(topic_id=topic.id).first()
    assert existing_q is not None
    with pytest.raises(IntegrityError), db.begin_nested():
        db.add(
            PracticeQuestion(
                topic_id=topic.id,
                owner_user_id=owner.id,
                difficulty="intermediate",
                language="en",
                stem="Duplicate direct insert",
                stem_hash=existing_q.stem_hash,
                options_json=["A", "B", "C", "D"],
                correct_option_index=0,
                explanation="Should fail unique index.",
                grounding_mode="syllabus_only",
                model_name="test",
            )
        )
        db.flush()
