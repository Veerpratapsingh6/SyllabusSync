"""Public and student read endpoints for the multi-university academic hierarchy."""

import uuid

from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy.orm import Session

from app.core.exceptions import AppError
from app.database import get_db
from app.dependencies import get_current_user, get_optional_current_user, verify_origin_allowed
from app.models.academic import University
from app.models.user import User
from app.schemas.academic import (
    AcademicRegulationOut,
    DepartmentOut,
    PaginatedResponse,
    ProgrammeOut,
    SelectedSubjectsResponse,
    SelectedSubjectsUpdateRequest,
    SemesterOut,
    SubjectDetailOut,
    SubjectOut,
    SyllabusVersionOut,
    SyllabusVersionTreeOut,
    TopicDetailOut,
    UnitDetailOut,
    UniversityOut,
)
from app.services import academic_service, subject_selection_service

router = APIRouter(tags=["academic"])


@router.get("/universities", response_model=PaginatedResponse[UniversityOut])
def list_universities(
    q: str | None = Query(default=None, max_length=120),
    country: str | None = Query(default=None, max_length=100),
    state: str | None = Query(default=None, max_length=100),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    db: Session = Depends(get_db),  # noqa: B008
) -> PaginatedResponse[UniversityOut]:
    items, total = academic_service.list_universities(
        db,
        q=q,
        country=country,
        state=state,
        include_archived=False,
        page=page,
        page_size=page_size,
    )
    return PaginatedResponse(
        items=[UniversityOut.model_validate(i) for i in items],
        total=total,
        page=page,
        page_size=page_size,
        has_next=(page * page_size) < total,
    )


@router.get("/universities/{university_id}", response_model=UniversityOut)
def get_university(
    university_id: uuid.UUID,
    db: Session = Depends(get_db),  # noqa: B008
) -> UniversityOut:
    row = db.get(University, university_id)
    if row is None or row.is_archived:
        raise AppError(code="NOT_FOUND", message="University not found.", status_code=404)
    return UniversityOut.model_validate(row)


@router.get("/universities/{university_id}/programmes", response_model=list[ProgrammeOut])
def list_university_programmes(
    university_id: uuid.UUID,
    db: Session = Depends(get_db),  # noqa: B008
) -> list[ProgrammeOut]:
    items = academic_service.list_programmes(db, university_id=university_id)
    return [ProgrammeOut.model_validate(i) for i in items]


@router.get("/programmes/{programme_id}/departments", response_model=list[DepartmentOut])
def list_programme_departments(
    programme_id: uuid.UUID,
    university_id: uuid.UUID | None = None,
    db: Session = Depends(get_db),  # noqa: B008
) -> list[DepartmentOut]:
    items = academic_service.list_departments(
        db, university_id=university_id, programme_id=programme_id, include_shared=True
    )
    return [DepartmentOut.model_validate(i) for i in items]


@router.get("/academic-regulations", response_model=list[AcademicRegulationOut])
def list_regulations(
    university_id: uuid.UUID | None = None,
    programme_id: uuid.UUID | None = None,
    department_id: uuid.UUID | None = None,
    db: Session = Depends(get_db),  # noqa: B008
) -> list[AcademicRegulationOut]:
    items = academic_service.list_academic_regulations(
        db,
        university_id=university_id,
        programme_id=programme_id,
        department_id=department_id,
    )
    return [AcademicRegulationOut.model_validate(i) for i in items]


@router.get("/syllabus-versions", response_model=list[SyllabusVersionOut])
def list_syllabus_versions(
    academic_regulation_id: uuid.UUID | None = None,
    user: User | None = Depends(get_optional_current_user),  # noqa: B008
    db: Session = Depends(get_db),  # noqa: B008
) -> list[SyllabusVersionOut]:
    items = academic_service.list_syllabus_versions(
        db, user=user, academic_regulation_id=academic_regulation_id
    )
    return [SyllabusVersionOut.model_validate(i) for i in items]


@router.get("/syllabus-versions/{version_id}", response_model=SyllabusVersionTreeOut)
def get_syllabus_version(
    version_id: uuid.UUID,
    user: User | None = Depends(get_optional_current_user),  # noqa: B008
    db: Session = Depends(get_db),  # noqa: B008
) -> SyllabusVersionTreeOut:
    tree = academic_service.get_syllabus_version_tree(db, version_id=version_id, user=user)
    return SyllabusVersionTreeOut(**tree)


@router.get(
    "/syllabus-versions/{version_id}/selected-subjects",
    response_model=SelectedSubjectsResponse,
)
def get_selected_subjects(
    version_id: uuid.UUID,
    user: User = Depends(get_current_user),  # noqa: B008
    db: Session = Depends(get_db),  # noqa: B008
) -> SelectedSubjectsResponse:
    data = subject_selection_service.get_selected_subjects(db, user=user, version_id=version_id)
    return SelectedSubjectsResponse(**data)


@router.put(
    "/syllabus-versions/{version_id}/selected-subjects",
    response_model=SelectedSubjectsResponse,
)
def update_selected_subjects(
    version_id: uuid.UUID,
    payload: SelectedSubjectsUpdateRequest,
    request: Request,
    user: User = Depends(get_current_user),  # noqa: B008
    db: Session = Depends(get_db),  # noqa: B008
) -> SelectedSubjectsResponse:
    verify_origin_allowed(request)
    data = subject_selection_service.replace_selected_subjects(
        db,
        user=user,
        version_id=version_id,
        subject_ids=payload.subject_ids,
        preferred_language=payload.preferred_language,
    )
    return SelectedSubjectsResponse(**data)


@router.get("/syllabus-versions/{version_id}/semesters", response_model=list[SemesterOut])
def list_version_semesters(
    version_id: uuid.UUID,
    user: User | None = Depends(get_optional_current_user),  # noqa: B008
    db: Session = Depends(get_db),  # noqa: B008
) -> list[SemesterOut]:
    items = academic_service.list_semesters(db, version_id=version_id, user=user)
    return [SemesterOut.model_validate(i) for i in items]


@router.get("/semesters/{semester_id}/subjects", response_model=list[SubjectOut])
def list_semester_subjects(
    semester_id: uuid.UUID,
    user: User | None = Depends(get_optional_current_user),  # noqa: B008
    db: Session = Depends(get_db),  # noqa: B008
) -> list[SubjectOut]:
    items = academic_service.list_subjects(db, semester_id=semester_id, user=user)
    return [SubjectOut.model_validate(i) for i in items]


@router.get("/subjects/{subject_id}", response_model=SubjectDetailOut)
def get_subject(
    subject_id: uuid.UUID,
    user: User | None = Depends(get_optional_current_user),  # noqa: B008
    db: Session = Depends(get_db),  # noqa: B008
) -> SubjectDetailOut:
    data = academic_service.get_subject_detail(db, subject_id=subject_id, user=user)
    return SubjectDetailOut(**data)


@router.get("/units/{unit_id}", response_model=UnitDetailOut)
def get_unit(
    unit_id: uuid.UUID,
    user: User | None = Depends(get_optional_current_user),  # noqa: B008
    db: Session = Depends(get_db),  # noqa: B008
) -> UnitDetailOut:
    data = academic_service.get_unit_detail(db, unit_id=unit_id, user=user)
    return UnitDetailOut(**data)


@router.get("/topics/{topic_id}", response_model=TopicDetailOut)
def get_topic(
    topic_id: uuid.UUID,
    user: User | None = Depends(get_optional_current_user),  # noqa: B008
    db: Session = Depends(get_db),  # noqa: B008
) -> TopicDetailOut:
    data = academic_service.get_topic_detail(db, topic_id=topic_id, user=user)
    return TopicDetailOut(**data)
