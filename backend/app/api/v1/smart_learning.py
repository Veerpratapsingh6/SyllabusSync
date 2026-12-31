"""Phase G Smart Learning API routes: workspace, study aids, practice, revision, analytics."""

import uuid

from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy.orm import Session

from app.database import get_db
from app.dependencies import (
    check_auth_rate_limit,
    get_current_user,
    get_optional_current_user,
    verify_origin_allowed,
)
from app.models.user import User
from app.schemas.planner import StudyPlanDetailOut
from app.schemas.smart_learning import (
    LearningAnalyticsOut,
    NextRecommendationOut,
    PracticeAttemptOut,
    PracticeAttemptSubmitRequest,
    PracticeGenerateRequest,
    PracticeQuestionOut,
    RevisionScheduleRequest,
    RevisionSuggestionOut,
    StudyAidGenerateRequest,
    TopicStudyAidOut,
    TopicWorkspaceOut,
)
from app.services import smart_learning_service
from app.services.ai import learning_assistant_service

router = APIRouter(tags=["smart-learning"])


# ---------- G1: Unified Topic Workspace ----------
@router.get("/topics/{topic_id}/workspace", response_model=TopicWorkspaceOut)
def get_topic_workspace(
    topic_id: uuid.UUID,
    user: User | None = Depends(get_optional_current_user),  # noqa: B008
    db: Session = Depends(get_db),  # noqa: B008
) -> TopicWorkspaceOut:
    data = smart_learning_service.get_topic_workspace(db, topic_id=topic_id, user=user)
    return TopicWorkspaceOut(**data)


# ---------- G2: AI Learning Assistant ----------
@router.get("/topics/{topic_id}/study-aids", response_model=list[TopicStudyAidOut])
def list_topic_study_aids(
    topic_id: uuid.UUID,
    user: User | None = Depends(get_optional_current_user),  # noqa: B008
    db: Session = Depends(get_db),  # noqa: B008
) -> list[TopicStudyAidOut]:
    rows = learning_assistant_service.get_topic_study_aids(db, topic_id=topic_id, user=user)
    return [TopicStudyAidOut(**r) for r in rows]


@router.post("/topics/{topic_id}/study-aids/generate", response_model=TopicStudyAidOut)
def generate_topic_study_aid(
    topic_id: uuid.UUID,
    payload: StudyAidGenerateRequest,
    request: Request,
    user: User = Depends(get_current_user),  # noqa: B008
    db: Session = Depends(get_db),  # noqa: B008
) -> TopicStudyAidOut:
    check_auth_rate_limit(request, bucket="ai_study_aid")
    verify_origin_allowed(request)
    data = learning_assistant_service.generate_topic_study_aid(
        db,
        topic_id=topic_id,
        user=user,
        aid_type=payload.aid_type,
        difficulty=payload.difficulty,
        language=payload.language,
        force=payload.force,
    )
    return TopicStudyAidOut(**data)


# ---------- G3: Practice & Assessment ----------
@router.get("/topics/{topic_id}/practice/questions", response_model=list[PracticeQuestionOut])
def list_practice_questions(
    topic_id: uuid.UUID,
    user: User | None = Depends(get_optional_current_user),  # noqa: B008
    db: Session = Depends(get_db),  # noqa: B008
) -> list[PracticeQuestionOut]:
    rows = learning_assistant_service.list_practice_questions(db, topic_id=topic_id, user=user)
    return [PracticeQuestionOut(**r) for r in rows]


@router.post(
    "/topics/{topic_id}/practice/generate",
    response_model=list[PracticeQuestionOut],
    status_code=201,
)
def generate_practice_questions(
    topic_id: uuid.UUID,
    payload: PracticeGenerateRequest,
    request: Request,
    user: User = Depends(get_current_user),  # noqa: B008
    db: Session = Depends(get_db),  # noqa: B008
) -> list[PracticeQuestionOut]:
    check_auth_rate_limit(request, bucket="practice_generate")
    verify_origin_allowed(request)
    rows = learning_assistant_service.generate_practice_questions(
        db,
        topic_id=topic_id,
        user=user,
        count=payload.count,
        difficulty=payload.difficulty,
        language=payload.language,
    )
    return [PracticeQuestionOut(**r) for r in rows]


@router.post(
    "/topics/{topic_id}/practice/attempts",
    response_model=PracticeAttemptOut,
    status_code=201,
)
def submit_practice_attempt(
    topic_id: uuid.UUID,
    payload: PracticeAttemptSubmitRequest,
    request: Request,
    user: User = Depends(get_current_user),  # noqa: B008
    db: Session = Depends(get_db),  # noqa: B008
) -> PracticeAttemptOut:
    check_auth_rate_limit(request, bucket="practice_attempt")
    verify_origin_allowed(request)
    data = learning_assistant_service.submit_practice_attempt(
        db,
        topic_id=topic_id,
        user=user,
        answers=[a.model_dump() for a in payload.answers],
    )
    return PracticeAttemptOut(**data)


@router.get("/topics/{topic_id}/practice/attempts", response_model=list[PracticeAttemptOut])
def list_practice_attempts(
    topic_id: uuid.UUID,
    user: User = Depends(get_current_user),  # noqa: B008
    db: Session = Depends(get_db),  # noqa: B008
) -> list[PracticeAttemptOut]:
    rows = learning_assistant_service.list_practice_attempts(db, topic_id=topic_id, user=user)
    return [PracticeAttemptOut(**r) for r in rows]


# ---------- G4: Smart Revision ----------
@router.get("/learning/revision-suggestions", response_model=list[RevisionSuggestionOut])
def get_revision_suggestions(
    subject_id: uuid.UUID | None = None,
    limit: int = Query(default=15, ge=1, le=50),
    user: User = Depends(get_current_user),  # noqa: B008
    db: Session = Depends(get_db),  # noqa: B008
) -> list[RevisionSuggestionOut]:
    rows = smart_learning_service.get_revision_suggestions(
        db, user=user, subject_id=subject_id, limit=limit
    )
    return [RevisionSuggestionOut(**r) for r in rows]


@router.post("/learning/revision-suggestions/schedule", response_model=StudyPlanDetailOut)
def schedule_revision_task(
    payload: RevisionScheduleRequest,
    request: Request,
    user: User = Depends(get_current_user),  # noqa: B008
    db: Session = Depends(get_db),  # noqa: B008
) -> StudyPlanDetailOut:
    verify_origin_allowed(request)
    data = smart_learning_service.schedule_revision_task(
        db,
        user=user,
        study_plan_id=payload.study_plan_id,
        topic_id=payload.topic_id,
        scheduled_date=payload.scheduled_date,
        estimated_minutes=payload.estimated_minutes,
        notes=payload.notes,
        confirmed=payload.confirmed,
    )
    return StudyPlanDetailOut(**data)


# ---------- G5: Learning Analytics ----------
@router.get("/learning/analytics", response_model=LearningAnalyticsOut)
def get_learning_analytics(
    tz: str = Query(default="UTC", max_length=64),
    user: User = Depends(get_current_user),  # noqa: B008
    db: Session = Depends(get_db),  # noqa: B008
) -> LearningAnalyticsOut:
    data = smart_learning_service.get_learning_analytics(db, user=user, tz_name=tz)
    return LearningAnalyticsOut(**data)


# ---------- G6: Next Best Action ----------
@router.get("/learning/next-recommendations", response_model=list[NextRecommendationOut])
def get_next_recommendations(
    limit: int = Query(default=8, ge=1, le=20),
    user: User = Depends(get_current_user),  # noqa: B008
    db: Session = Depends(get_db),  # noqa: B008
) -> list[NextRecommendationOut]:
    rows = smart_learning_service.get_next_recommendations(db, user=user, limit=limit)
    return [NextRecommendationOut(**r) for r in rows]
