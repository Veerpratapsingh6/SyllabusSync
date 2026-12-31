"""Student dashboard, independent progress, and personalised study planner API (/api/v1)."""

import uuid
from datetime import date

from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy.orm import Session

from app.database import get_db
from app.dependencies import check_auth_rate_limit, get_current_user, verify_origin_allowed
from app.models.user import User
from app.schemas.planner import (
    DashboardSummaryOut,
    ProgressOut,
    ProgressUpsertRequest,
    StudyPlanDetailOut,
    StudyPlanGenerateRequest,
    StudyPlanSummaryOut,
    StudyPlanTaskCreateRequest,
    StudyPlanTaskOut,
    StudyPlanTaskUpdateRequest,
    StudyPlanUpdateRequest,
)
from app.services import dashboard_service, study_planner_service

router = APIRouter(tags=["planner"])


# ---------- Student Dashboard (Page 4) ----------
@router.get("/dashboard", response_model=DashboardSummaryOut)
def get_dashboard(
    user: User = Depends(get_current_user),  # noqa: B008
    db: Session = Depends(get_db),  # noqa: B008
) -> DashboardSummaryOut:
    data = dashboard_service.get_student_dashboard(db, user=user)
    return DashboardSummaryOut(**data)


# ---------- Independent Student Progress ----------
@router.get("/progress", response_model=list[ProgressOut])
def list_progress(
    syllabus_version_id: uuid.UUID | None = None,
    subject_id: uuid.UUID | None = None,
    user: User = Depends(get_current_user),  # noqa: B008
    db: Session = Depends(get_db),  # noqa: B008
) -> list[ProgressOut]:
    rows = dashboard_service.list_user_progress(
        db,
        user=user,
        syllabus_version_id=syllabus_version_id,
        subject_id=subject_id,
    )
    return [ProgressOut.model_validate(r) for r in rows]


@router.put("/progress", response_model=ProgressOut)
def upsert_progress(
    payload: ProgressUpsertRequest,
    request: Request,
    user: User = Depends(get_current_user),  # noqa: B008
    db: Session = Depends(get_db),  # noqa: B008
) -> ProgressOut:
    verify_origin_allowed(request)
    row = dashboard_service.upsert_user_progress(
        db,
        user=user,
        syllabus_version_id=payload.syllabus_version_id,
        topic_id=payload.topic_id,
        subtopic_id=payload.subtopic_id,
        status=payload.status,
        completion_percent=payload.completion_percent,
        confidence_self_rating=payload.confidence_self_rating,
        personal_notes=payload.personal_notes,
    )
    return ProgressOut.model_validate(row)


# ---------- Personalised Study Plans (Pages 14 & 15) ----------
@router.get("/study-plans", response_model=list[StudyPlanSummaryOut])
def list_study_plans(
    user: User = Depends(get_current_user),  # noqa: B008
    db: Session = Depends(get_db),  # noqa: B008
) -> list[StudyPlanSummaryOut]:
    items = study_planner_service.list_study_plans(db, user=user)
    return [StudyPlanSummaryOut(**i) for i in items]


@router.post("/study-plans/generate", response_model=StudyPlanDetailOut, status_code=201)
def generate_study_plan(
    payload: StudyPlanGenerateRequest,
    request: Request,
    user: User = Depends(get_current_user),  # noqa: B008
    db: Session = Depends(get_db),  # noqa: B008
) -> StudyPlanDetailOut:
    check_auth_rate_limit(request, bucket="study_plan_generate")
    verify_origin_allowed(request)
    data = study_planner_service.generate_study_plan(
        db,
        user=user,
        syllabus_version_id=payload.syllabus_version_id,
        subject_id=payload.subject_id,
        subject_ids=payload.subject_ids,
        title=payload.title,
        daily_study_hours=payload.daily_study_hours,
        hours_mode=payload.hours_mode,
        weekly_study_hours=payload.weekly_study_hours,
        study_days_of_week=payload.study_days_of_week,
        start_date=payload.start_date,
        target_completion_date=payload.target_completion_date,
        preferred_language=payload.preferred_language,
        difficulty_preference=payload.difficulty_preference,
        priority_subject_ids=payload.priority_subject_ids,
        include_revision_and_buffer=payload.include_revision_and_buffer,
        exclude_completed_topics=payload.exclude_completed_topics,
        use_ai_tips=payload.use_ai_tips,
    )
    return StudyPlanDetailOut(**data)


@router.get("/study-plans/{plan_id}", response_model=StudyPlanDetailOut)
def get_study_plan(
    plan_id: uuid.UUID,
    user: User = Depends(get_current_user),  # noqa: B008
    db: Session = Depends(get_db),  # noqa: B008
) -> StudyPlanDetailOut:
    data = study_planner_service.get_study_plan_detail(db, user=user, plan_id=plan_id)
    return StudyPlanDetailOut(**data)


@router.patch("/study-plans/{plan_id}", response_model=StudyPlanDetailOut)
def update_study_plan(
    plan_id: uuid.UUID,
    payload: StudyPlanUpdateRequest,
    request: Request,
    user: User = Depends(get_current_user),  # noqa: B008
    db: Session = Depends(get_db),  # noqa: B008
) -> StudyPlanDetailOut:
    verify_origin_allowed(request)
    data = study_planner_service.update_study_plan(
        db, user=user, plan_id=plan_id, updates=payload.model_dump(exclude_unset=True)
    )
    return StudyPlanDetailOut(**data)


@router.delete("/study-plans/{plan_id}", status_code=204)
def delete_study_plan(
    plan_id: uuid.UUID,
    request: Request,
    user: User = Depends(get_current_user),  # noqa: B008
    db: Session = Depends(get_db),  # noqa: B008
) -> None:
    verify_origin_allowed(request)
    study_planner_service.delete_study_plan(db, user=user, plan_id=plan_id)


@router.get("/study-plans/{plan_id}/tasks", response_model=list[StudyPlanTaskOut])
def list_plan_tasks(
    plan_id: uuid.UUID,
    view: str = Query(default="all", pattern="^(all|daily|weekly|overdue)$"),
    target_date: date | None = None,
    user: User = Depends(get_current_user),  # noqa: B008
    db: Session = Depends(get_db),  # noqa: B008
) -> list[StudyPlanTaskOut]:
    rows = study_planner_service.list_plan_tasks_filtered(
        db, user=user, plan_id=plan_id, view=view, target_date=target_date
    )
    return [StudyPlanTaskOut(**r) for r in rows]


@router.post("/study-plans/{plan_id}/tasks", response_model=StudyPlanDetailOut, status_code=201)
def create_plan_task(
    plan_id: uuid.UUID,
    payload: StudyPlanTaskCreateRequest,
    request: Request,
    user: User = Depends(get_current_user),  # noqa: B008
    db: Session = Depends(get_db),  # noqa: B008
) -> StudyPlanDetailOut:
    verify_origin_allowed(request)
    data = study_planner_service.create_task(
        db,
        user=user,
        plan_id=plan_id,
        topic_id=payload.topic_id,
        subtopic_id=payload.subtopic_id,
        recommended_resource_id=payload.recommended_resource_id,
        task_type=payload.task_type,
        scheduled_date=payload.scheduled_date,
        week_number=payload.week_number,
        estimated_minutes=payload.estimated_minutes,
        notes=payload.notes,
    )
    return StudyPlanDetailOut(**data)


@router.patch("/study-plans/{plan_id}/tasks/{task_id}", response_model=StudyPlanDetailOut)
def update_plan_task(
    plan_id: uuid.UUID,
    task_id: uuid.UUID,
    payload: StudyPlanTaskUpdateRequest,
    request: Request,
    user: User = Depends(get_current_user),  # noqa: B008
    db: Session = Depends(get_db),  # noqa: B008
) -> StudyPlanDetailOut:
    verify_origin_allowed(request)
    data = study_planner_service.update_task(
        db,
        user=user,
        plan_id=plan_id,
        task_id=task_id,
        updates=payload.model_dump(exclude_unset=True),
    )
    return StudyPlanDetailOut(**data)


@router.delete("/study-plans/{plan_id}/tasks/{task_id}", status_code=204)
def delete_plan_task(
    plan_id: uuid.UUID,
    task_id: uuid.UUID,
    request: Request,
    user: User = Depends(get_current_user),  # noqa: B008
    db: Session = Depends(get_db),  # noqa: B008
) -> None:
    verify_origin_allowed(request)
    study_planner_service.delete_task(db, user=user, plan_id=plan_id, task_id=task_id)
