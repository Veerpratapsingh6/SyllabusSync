"""Backend-enforced Admin Core endpoints (/api/v1/admin/*)."""

import uuid
from datetime import UTC, datetime

from fastapi import APIRouter, Depends, File, Query, Request, UploadFile
from sqlalchemy import desc, func, select, update
from sqlalchemy.orm import Session

from app.config import get_settings
from app.core.exceptions import AppError
from app.database import get_db
from app.dependencies import get_client_ip, require_roles, verify_origin_allowed
from app.integrations import nptel_swayam_catalog
from app.models.academic import (
    AcademicRegulation,
    Department,
    Programme,
    Semester,
    Subject,
    Subtopic,
    SyllabusVersion,
    Topic,
    Unit,
    University,
)
from app.models.user import User, UserSession
from app.schemas.academic import (
    AcademicRegulationCreate,
    AcademicRegulationOut,
    AcademicRegulationUpdate,
    AdminActivityLogOut,
    AdminStatsOut,
    DepartmentCreate,
    DepartmentOut,
    DepartmentUpdate,
    PaginatedResponse,
    ProgrammeCreate,
    ProgrammeOut,
    ProgrammeUpdate,
    SemesterCreate,
    SemesterOut,
    SemesterUpdate,
    SubjectCreate,
    SubjectOut,
    SubjectUpdate,
    SubtopicCreate,
    SubtopicOut,
    SubtopicUpdate,
    SyllabusVersionApproveRequest,
    SyllabusVersionCreate,
    SyllabusVersionOut,
    SyllabusVersionRevisionCreate,
    SyllabusVersionUpdate,
    TopicCreate,
    TopicOut,
    TopicUpdate,
    UnitCreate,
    UnitOut,
    UnitUpdate,
    UniversityCreate,
    UniversityOut,
    UniversityUpdate,
)
from app.schemas.community import (
    AdminUserOut,
    AdminUserRoleUpdateRequest,
    ReportOut,
    ReportResolveRequest,
    ReviewModerationRequest,
    ReviewOut,
    SubmissionOut,
    SubmissionReviewRequest,
)
from app.schemas.learning_path import QuotaSnapshotItemOut
from app.schemas.resource import NptelImportReportOut
from app.services import academic_service, community_service, quota_service
from app.services.audit_log_service import record_admin_action

router = APIRouter(prefix="/admin", tags=["admin"])
_require_admin = require_roles("admin")


@router.get("/stats", response_model=AdminStatsOut)
def get_stats(
    _admin: User = Depends(_require_admin),  # noqa: B008
    db: Session = Depends(get_db),  # noqa: B008
) -> AdminStatsOut:
    return AdminStatsOut(**academic_service.get_admin_stats(db))


@router.get("/quota-usage", response_model=list[QuotaSnapshotItemOut])
def get_quota_usage(
    _admin: User = Depends(_require_admin),  # noqa: B008
    db: Session = Depends(get_db),  # noqa: B008
) -> list[QuotaSnapshotItemOut]:
    settings = get_settings()
    providers = [
        ("youtube_pool", settings.youtube_daily_quota_limit),
        ("gemini_llm", settings.gemini_daily_request_limit),
        ("gemini_embed", settings.gemini_embed_daily_limit),
        ("google_books", 1000),
    ]
    return [
        QuotaSnapshotItemOut(
            **quota_service.get_quota_snapshot(db, provider=prov, hard_limit=limit)
        )
        for prov, limit in providers
    ]


@router.get("/activity-logs", response_model=PaginatedResponse[AdminActivityLogOut])
def list_activity_logs(
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=25, ge=1, le=100),
    _admin: User = Depends(_require_admin),  # noqa: B008
    db: Session = Depends(get_db),  # noqa: B008
) -> PaginatedResponse[AdminActivityLogOut]:
    items, total = academic_service.list_admin_activity_logs(db, page=page, page_size=page_size)
    return PaginatedResponse(
        items=[AdminActivityLogOut.model_validate(i) for i in items],
        total=total,
        page=page,
        page_size=page_size,
        has_next=(page * page_size) < total,
    )


# ---------- Universities ----------
@router.get("/universities", response_model=PaginatedResponse[UniversityOut])
def admin_list_universities(
    q: str | None = None,
    include_archived: bool = True,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=50, ge=1, le=100),
    _admin: User = Depends(_require_admin),  # noqa: B008
    db: Session = Depends(get_db),  # noqa: B008
) -> PaginatedResponse[UniversityOut]:
    items, total = academic_service.list_universities(
        db, q=q, include_archived=include_archived, page=page, page_size=page_size
    )
    return PaginatedResponse(
        items=[UniversityOut.model_validate(i) for i in items],
        total=total,
        page=page,
        page_size=page_size,
        has_next=(page * page_size) < total,
    )


@router.post("/universities", response_model=UniversityOut, status_code=201)
def create_university(
    payload: UniversityCreate,
    request: Request,
    admin: User = Depends(_require_admin),  # noqa: B008
    db: Session = Depends(get_db),  # noqa: B008
) -> UniversityOut:
    verify_origin_allowed(request)
    row = academic_service.admin_create_university(
        db,
        actor=admin,
        data=payload.model_dump(),
        ip=get_client_ip(request),
        ua=request.headers.get("user-agent"),
    )
    return UniversityOut.model_validate(row)


@router.patch("/universities/{university_id}", response_model=UniversityOut)
def update_university(
    university_id: uuid.UUID,
    payload: UniversityUpdate,
    request: Request,
    admin: User = Depends(_require_admin),  # noqa: B008
    db: Session = Depends(get_db),  # noqa: B008
) -> UniversityOut:
    verify_origin_allowed(request)
    row = academic_service.admin_update_university(
        db,
        actor=admin,
        univ_id=university_id,
        data=payload.model_dump(exclude_unset=True),
        ip=get_client_ip(request),
        ua=request.headers.get("user-agent"),
    )
    return UniversityOut.model_validate(row)


@router.post("/universities/{university_id}/archive", response_model=UniversityOut)
def archive_university(
    university_id: uuid.UUID,
    request: Request,
    admin: User = Depends(_require_admin),  # noqa: B008
    db: Session = Depends(get_db),  # noqa: B008
) -> UniversityOut:
    verify_origin_allowed(request)
    row = academic_service.admin_archive_entity(
        db,
        actor=admin,
        model=University,
        entity_type="university",
        entity_id=university_id,
        archive=True,
        ip=get_client_ip(request),
        ua=request.headers.get("user-agent"),
    )
    return UniversityOut.model_validate(row)


@router.post("/universities/{university_id}/restore", response_model=UniversityOut)
def restore_university(
    university_id: uuid.UUID,
    request: Request,
    admin: User = Depends(_require_admin),  # noqa: B008
    db: Session = Depends(get_db),  # noqa: B008
) -> UniversityOut:
    verify_origin_allowed(request)
    row = academic_service.admin_archive_entity(
        db,
        actor=admin,
        model=University,
        entity_type="university",
        entity_id=university_id,
        archive=False,
        ip=get_client_ip(request),
        ua=request.headers.get("user-agent"),
    )
    return UniversityOut.model_validate(row)


# ---------- Programmes ----------
@router.get("/programmes", response_model=list[ProgrammeOut])
def admin_list_programmes(
    university_id: uuid.UUID | None = None,
    include_archived: bool = True,
    _admin: User = Depends(_require_admin),  # noqa: B008
    db: Session = Depends(get_db),  # noqa: B008
) -> list[ProgrammeOut]:
    items = academic_service.list_programmes(
        db, university_id=university_id, include_archived=include_archived
    )
    return [ProgrammeOut.model_validate(i) for i in items]


@router.post("/programmes", response_model=ProgrammeOut, status_code=201)
def create_programme(
    payload: ProgrammeCreate,
    request: Request,
    admin: User = Depends(_require_admin),  # noqa: B008
    db: Session = Depends(get_db),  # noqa: B008
) -> ProgrammeOut:
    verify_origin_allowed(request)
    row = academic_service.admin_create_programme(
        db,
        actor=admin,
        data=payload.model_dump(),
        ip=get_client_ip(request),
        ua=request.headers.get("user-agent"),
    )
    return ProgrammeOut.model_validate(row)


@router.patch("/programmes/{programme_id}", response_model=ProgrammeOut)
def update_programme(
    programme_id: uuid.UUID,
    payload: ProgrammeUpdate,
    request: Request,
    admin: User = Depends(_require_admin),  # noqa: B008
    db: Session = Depends(get_db),  # noqa: B008
) -> ProgrammeOut:
    verify_origin_allowed(request)
    row = academic_service.admin_update_programme(
        db,
        actor=admin,
        programme_id=programme_id,
        data=payload.model_dump(exclude_unset=True),
        ip=get_client_ip(request),
        ua=request.headers.get("user-agent"),
    )
    return ProgrammeOut.model_validate(row)


@router.post("/programmes/{programme_id}/archive", response_model=ProgrammeOut)
def archive_programme(
    programme_id: uuid.UUID,
    request: Request,
    admin: User = Depends(_require_admin),  # noqa: B008
    db: Session = Depends(get_db),  # noqa: B008
) -> ProgrammeOut:
    verify_origin_allowed(request)
    row = academic_service.admin_archive_entity(
        db,
        actor=admin,
        model=Programme,
        entity_type="programme",
        entity_id=programme_id,
        archive=True,
        ip=get_client_ip(request),
        ua=request.headers.get("user-agent"),
    )
    return ProgrammeOut.model_validate(row)


# ---------- Departments ----------
@router.get("/departments", response_model=list[DepartmentOut])
def admin_list_departments(
    university_id: uuid.UUID | None = None,
    programme_id: uuid.UUID | None = None,
    include_archived: bool = True,
    _admin: User = Depends(_require_admin),  # noqa: B008
    db: Session = Depends(get_db),  # noqa: B008
) -> list[DepartmentOut]:
    items = academic_service.list_departments(
        db,
        university_id=university_id,
        programme_id=programme_id,
        include_archived=include_archived,
    )
    return [DepartmentOut.model_validate(i) for i in items]


@router.post("/departments", response_model=DepartmentOut, status_code=201)
def create_department(
    payload: DepartmentCreate,
    request: Request,
    admin: User = Depends(_require_admin),  # noqa: B008
    db: Session = Depends(get_db),  # noqa: B008
) -> DepartmentOut:
    verify_origin_allowed(request)
    row = academic_service.admin_create_department(
        db,
        actor=admin,
        data=payload.model_dump(),
        ip=get_client_ip(request),
        ua=request.headers.get("user-agent"),
    )
    return DepartmentOut.model_validate(row)


@router.patch("/departments/{department_id}", response_model=DepartmentOut)
def update_department(
    department_id: uuid.UUID,
    payload: DepartmentUpdate,
    request: Request,
    admin: User = Depends(_require_admin),  # noqa: B008
    db: Session = Depends(get_db),  # noqa: B008
) -> DepartmentOut:
    verify_origin_allowed(request)
    row = academic_service.admin_update_department(
        db,
        actor=admin,
        department_id=department_id,
        data=payload.model_dump(exclude_unset=True),
        ip=get_client_ip(request),
        ua=request.headers.get("user-agent"),
    )
    return DepartmentOut.model_validate(row)


@router.post("/departments/{department_id}/archive", response_model=DepartmentOut)
def archive_department(
    department_id: uuid.UUID,
    request: Request,
    admin: User = Depends(_require_admin),  # noqa: B008
    db: Session = Depends(get_db),  # noqa: B008
) -> DepartmentOut:
    verify_origin_allowed(request)
    row = academic_service.admin_archive_entity(
        db,
        actor=admin,
        model=Department,
        entity_type="department",
        entity_id=department_id,
        archive=True,
        ip=get_client_ip(request),
        ua=request.headers.get("user-agent"),
    )
    return DepartmentOut.model_validate(row)


# ---------- Academic Regulations ----------
@router.get("/academic-regulations", response_model=list[AcademicRegulationOut])
def admin_list_regulations(
    university_id: uuid.UUID | None = None,
    programme_id: uuid.UUID | None = None,
    include_archived: bool = True,
    _admin: User = Depends(_require_admin),  # noqa: B008
    db: Session = Depends(get_db),  # noqa: B008
) -> list[AcademicRegulationOut]:
    items = academic_service.list_academic_regulations(
        db,
        university_id=university_id,
        programme_id=programme_id,
        include_archived=include_archived,
    )
    return [AcademicRegulationOut.model_validate(i) for i in items]


@router.post("/academic-regulations", response_model=AcademicRegulationOut, status_code=201)
def create_regulation(
    payload: AcademicRegulationCreate,
    request: Request,
    admin: User = Depends(_require_admin),  # noqa: B008
    db: Session = Depends(get_db),  # noqa: B008
) -> AcademicRegulationOut:
    verify_origin_allowed(request)
    row = academic_service.admin_create_regulation(
        db,
        actor=admin,
        data=payload.model_dump(),
        ip=get_client_ip(request),
        ua=request.headers.get("user-agent"),
    )
    return AcademicRegulationOut.model_validate(row)


@router.patch("/academic-regulations/{regulation_id}", response_model=AcademicRegulationOut)
def update_regulation(
    regulation_id: uuid.UUID,
    payload: AcademicRegulationUpdate,
    request: Request,
    admin: User = Depends(_require_admin),  # noqa: B008
    db: Session = Depends(get_db),  # noqa: B008
) -> AcademicRegulationOut:
    verify_origin_allowed(request)
    row = academic_service.admin_update_regulation(
        db,
        actor=admin,
        regulation_id=regulation_id,
        data=payload.model_dump(exclude_unset=True),
        ip=get_client_ip(request),
        ua=request.headers.get("user-agent"),
    )
    return AcademicRegulationOut.model_validate(row)


@router.post("/academic-regulations/{regulation_id}/archive", response_model=AcademicRegulationOut)
def archive_regulation(
    regulation_id: uuid.UUID,
    request: Request,
    admin: User = Depends(_require_admin),  # noqa: B008
    db: Session = Depends(get_db),  # noqa: B008
) -> AcademicRegulationOut:
    verify_origin_allowed(request)
    row = academic_service.admin_archive_entity(
        db,
        actor=admin,
        model=AcademicRegulation,
        entity_type="academic_regulation",
        entity_id=regulation_id,
        archive=True,
        ip=get_client_ip(request),
        ua=request.headers.get("user-agent"),
    )
    return AcademicRegulationOut.model_validate(row)


# ---------- Syllabus Versions ----------
@router.get("/syllabus-versions", response_model=list[SyllabusVersionOut])
def admin_list_syllabus_versions(
    academic_regulation_id: uuid.UUID | None = None,
    include_archived: bool = True,
    admin: User = Depends(_require_admin),  # noqa: B008
    db: Session = Depends(get_db),  # noqa: B008
) -> list[SyllabusVersionOut]:
    items = academic_service.list_syllabus_versions(
        db,
        user=admin,
        academic_regulation_id=academic_regulation_id,
        include_archived=include_archived,
    )
    return [SyllabusVersionOut.model_validate(i) for i in items]


@router.post("/syllabus-versions", response_model=SyllabusVersionOut, status_code=201)
def create_syllabus_version(
    payload: SyllabusVersionCreate,
    request: Request,
    admin: User = Depends(_require_admin),  # noqa: B008
    db: Session = Depends(get_db),  # noqa: B008
) -> SyllabusVersionOut:
    verify_origin_allowed(request)
    row = academic_service.admin_create_syllabus_version(
        db,
        actor=admin,
        data=payload.model_dump(),
        ip=get_client_ip(request),
        ua=request.headers.get("user-agent"),
    )
    return SyllabusVersionOut.model_validate(row)


@router.patch("/syllabus-versions/{version_id}", response_model=SyllabusVersionOut)
def update_syllabus_version(
    version_id: uuid.UUID,
    payload: SyllabusVersionUpdate,
    request: Request,
    admin: User = Depends(_require_admin),  # noqa: B008
    db: Session = Depends(get_db),  # noqa: B008
) -> SyllabusVersionOut:
    verify_origin_allowed(request)
    row = academic_service.admin_update_simple(
        db,
        actor=admin,
        model=SyllabusVersion,
        entity_type="syllabus_version",
        entity_id=version_id,
        data=payload.model_dump(exclude_unset=True),
        ip=get_client_ip(request),
        ua=request.headers.get("user-agent"),
    )
    return SyllabusVersionOut.model_validate(row)


@router.post("/syllabus-versions/{version_id}/approve", response_model=SyllabusVersionOut)
def approve_syllabus_version(
    version_id: uuid.UUID,
    payload: SyllabusVersionApproveRequest,
    request: Request,
    admin: User = Depends(_require_admin),  # noqa: B008
    db: Session = Depends(get_db),  # noqa: B008
) -> SyllabusVersionOut:
    verify_origin_allowed(request)
    row = academic_service.admin_approve_syllabus_version(
        db,
        actor=admin,
        version_id=version_id,
        supersede_previous=payload.supersede_previous,
        ip=get_client_ip(request),
        ua=request.headers.get("user-agent"),
    )
    return SyllabusVersionOut.model_validate(row)


@router.post("/syllabus-versions/{version_id}/reject", response_model=SyllabusVersionOut)
def reject_syllabus_version(
    version_id: uuid.UUID,
    request: Request,
    admin: User = Depends(_require_admin),  # noqa: B008
    db: Session = Depends(get_db),  # noqa: B008
) -> SyllabusVersionOut:
    verify_origin_allowed(request)
    row = academic_service.admin_reject_syllabus_version(
        db,
        actor=admin,
        version_id=version_id,
        ip=get_client_ip(request),
        ua=request.headers.get("user-agent"),
    )
    return SyllabusVersionOut.model_validate(row)


@router.post(
    "/syllabus-versions/{version_id}/new-revision",
    response_model=SyllabusVersionOut,
    status_code=201,
)
def new_syllabus_revision(
    version_id: uuid.UUID,
    payload: SyllabusVersionRevisionCreate,
    request: Request,
    admin: User = Depends(_require_admin),  # noqa: B008
    db: Session = Depends(get_db),  # noqa: B008
) -> SyllabusVersionOut:
    verify_origin_allowed(request)
    row = academic_service.admin_clone_syllabus_revision(
        db,
        actor=admin,
        source_version_id=version_id,
        version_label=payload.version_label,
        effective_year=payload.effective_year,
        clone_structure=payload.clone_structure,
        ip=get_client_ip(request),
        ua=request.headers.get("user-agent"),
    )
    return SyllabusVersionOut.model_validate(row)


@router.post("/syllabus-versions/{version_id}/archive", response_model=SyllabusVersionOut)
def archive_syllabus_version(
    version_id: uuid.UUID,
    request: Request,
    admin: User = Depends(_require_admin),  # noqa: B008
    db: Session = Depends(get_db),  # noqa: B008
) -> SyllabusVersionOut:
    verify_origin_allowed(request)
    row = academic_service.admin_archive_entity(
        db,
        actor=admin,
        model=SyllabusVersion,
        entity_type="syllabus_version",
        entity_id=version_id,
        archive=True,
        ip=get_client_ip(request),
        ua=request.headers.get("user-agent"),
    )
    return SyllabusVersionOut.model_validate(row)


# ---------- Semesters / Subjects / Units / Topics / Subtopics ----------
@router.post("/semesters", response_model=SemesterOut, status_code=201)
def create_semester(
    payload: SemesterCreate,
    request: Request,
    admin: User = Depends(_require_admin),  # noqa: B008
    db: Session = Depends(get_db),  # noqa: B008
) -> SemesterOut:
    verify_origin_allowed(request)
    row = academic_service.admin_create_semester(
        db,
        actor=admin,
        data=payload.model_dump(),
        ip=get_client_ip(request),
        ua=request.headers.get("user-agent"),
    )
    return SemesterOut.model_validate(row)


@router.patch("/semesters/{semester_id}", response_model=SemesterOut)
def update_semester(
    semester_id: uuid.UUID,
    payload: SemesterUpdate,
    request: Request,
    admin: User = Depends(_require_admin),  # noqa: B008
    db: Session = Depends(get_db),  # noqa: B008
) -> SemesterOut:
    verify_origin_allowed(request)
    row = academic_service.admin_update_simple(
        db,
        actor=admin,
        model=Semester,
        entity_type="semester",
        entity_id=semester_id,
        data=payload.model_dump(exclude_unset=True),
        ip=get_client_ip(request),
        ua=request.headers.get("user-agent"),
    )
    return SemesterOut.model_validate(row)


@router.post("/semesters/{semester_id}/archive", response_model=SemesterOut)
def archive_semester(
    semester_id: uuid.UUID,
    request: Request,
    admin: User = Depends(_require_admin),  # noqa: B008
    db: Session = Depends(get_db),  # noqa: B008
) -> SemesterOut:
    verify_origin_allowed(request)
    row = academic_service.admin_archive_entity(
        db,
        actor=admin,
        model=Semester,
        entity_type="semester",
        entity_id=semester_id,
        archive=True,
        ip=get_client_ip(request),
        ua=request.headers.get("user-agent"),
    )
    return SemesterOut.model_validate(row)


@router.post("/subjects", response_model=SubjectOut, status_code=201)
def create_subject(
    payload: SubjectCreate,
    request: Request,
    admin: User = Depends(_require_admin),  # noqa: B008
    db: Session = Depends(get_db),  # noqa: B008
) -> SubjectOut:
    verify_origin_allowed(request)
    row = academic_service.admin_create_subject(
        db,
        actor=admin,
        data=payload.model_dump(),
        ip=get_client_ip(request),
        ua=request.headers.get("user-agent"),
    )
    return SubjectOut.model_validate(row)


@router.patch("/subjects/{subject_id}", response_model=SubjectOut)
def update_subject(
    subject_id: uuid.UUID,
    payload: SubjectUpdate,
    request: Request,
    admin: User = Depends(_require_admin),  # noqa: B008
    db: Session = Depends(get_db),  # noqa: B008
) -> SubjectOut:
    verify_origin_allowed(request)
    row = academic_service.admin_update_simple(
        db,
        actor=admin,
        model=Subject,
        entity_type="subject",
        entity_id=subject_id,
        data=payload.model_dump(exclude_unset=True),
        ip=get_client_ip(request),
        ua=request.headers.get("user-agent"),
    )
    return SubjectOut.model_validate(row)


@router.post("/subjects/{subject_id}/archive", response_model=SubjectOut)
def archive_subject(
    subject_id: uuid.UUID,
    request: Request,
    admin: User = Depends(_require_admin),  # noqa: B008
    db: Session = Depends(get_db),  # noqa: B008
) -> SubjectOut:
    verify_origin_allowed(request)
    row = academic_service.admin_archive_entity(
        db,
        actor=admin,
        model=Subject,
        entity_type="subject",
        entity_id=subject_id,
        archive=True,
        ip=get_client_ip(request),
        ua=request.headers.get("user-agent"),
    )
    return SubjectOut.model_validate(row)


@router.post("/units", response_model=UnitOut, status_code=201)
def create_unit(
    payload: UnitCreate,
    request: Request,
    admin: User = Depends(_require_admin),  # noqa: B008
    db: Session = Depends(get_db),  # noqa: B008
) -> UnitOut:
    verify_origin_allowed(request)
    row = academic_service.admin_create_unit(
        db,
        actor=admin,
        data=payload.model_dump(),
        ip=get_client_ip(request),
        ua=request.headers.get("user-agent"),
    )
    return UnitOut.model_validate(row)


@router.patch("/units/{unit_id}", response_model=UnitOut)
def update_unit(
    unit_id: uuid.UUID,
    payload: UnitUpdate,
    request: Request,
    admin: User = Depends(_require_admin),  # noqa: B008
    db: Session = Depends(get_db),  # noqa: B008
) -> UnitOut:
    verify_origin_allowed(request)
    row = academic_service.admin_update_simple(
        db,
        actor=admin,
        model=Unit,
        entity_type="unit",
        entity_id=unit_id,
        data=payload.model_dump(exclude_unset=True),
        ip=get_client_ip(request),
        ua=request.headers.get("user-agent"),
    )
    return UnitOut.model_validate(row)


@router.post("/units/{unit_id}/archive", response_model=UnitOut)
def archive_unit(
    unit_id: uuid.UUID,
    request: Request,
    admin: User = Depends(_require_admin),  # noqa: B008
    db: Session = Depends(get_db),  # noqa: B008
) -> UnitOut:
    verify_origin_allowed(request)
    row = academic_service.admin_archive_entity(
        db,
        actor=admin,
        model=Unit,
        entity_type="unit",
        entity_id=unit_id,
        archive=True,
        ip=get_client_ip(request),
        ua=request.headers.get("user-agent"),
    )
    return UnitOut.model_validate(row)


@router.post("/topics", response_model=TopicOut, status_code=201)
def create_topic(
    payload: TopicCreate,
    request: Request,
    admin: User = Depends(_require_admin),  # noqa: B008
    db: Session = Depends(get_db),  # noqa: B008
) -> TopicOut:
    verify_origin_allowed(request)
    row = academic_service.admin_create_topic(
        db,
        actor=admin,
        data=payload.model_dump(),
        ip=get_client_ip(request),
        ua=request.headers.get("user-agent"),
    )
    return TopicOut.model_validate(row)


@router.patch("/topics/{topic_id}", response_model=TopicOut)
def update_topic(
    topic_id: uuid.UUID,
    payload: TopicUpdate,
    request: Request,
    admin: User = Depends(_require_admin),  # noqa: B008
    db: Session = Depends(get_db),  # noqa: B008
) -> TopicOut:
    verify_origin_allowed(request)
    row = academic_service.admin_update_simple(
        db,
        actor=admin,
        model=Topic,
        entity_type="topic",
        entity_id=topic_id,
        data=payload.model_dump(exclude_unset=True),
        ip=get_client_ip(request),
        ua=request.headers.get("user-agent"),
    )
    return TopicOut.model_validate(row)


@router.post("/topics/{topic_id}/archive", response_model=TopicOut)
def archive_topic(
    topic_id: uuid.UUID,
    request: Request,
    admin: User = Depends(_require_admin),  # noqa: B008
    db: Session = Depends(get_db),  # noqa: B008
) -> TopicOut:
    verify_origin_allowed(request)
    row = academic_service.admin_archive_entity(
        db,
        actor=admin,
        model=Topic,
        entity_type="topic",
        entity_id=topic_id,
        archive=True,
        ip=get_client_ip(request),
        ua=request.headers.get("user-agent"),
    )
    return TopicOut.model_validate(row)


@router.post("/subtopics", response_model=SubtopicOut, status_code=201)
def create_subtopic(
    payload: SubtopicCreate,
    request: Request,
    admin: User = Depends(_require_admin),  # noqa: B008
    db: Session = Depends(get_db),  # noqa: B008
) -> SubtopicOut:
    verify_origin_allowed(request)
    row = academic_service.admin_create_subtopic(
        db,
        actor=admin,
        data=payload.model_dump(),
        ip=get_client_ip(request),
        ua=request.headers.get("user-agent"),
    )
    return SubtopicOut.model_validate(row)


@router.patch("/subtopics/{subtopic_id}", response_model=SubtopicOut)
def update_subtopic(
    subtopic_id: uuid.UUID,
    payload: SubtopicUpdate,
    request: Request,
    admin: User = Depends(_require_admin),  # noqa: B008
    db: Session = Depends(get_db),  # noqa: B008
) -> SubtopicOut:
    verify_origin_allowed(request)
    row = academic_service.admin_update_simple(
        db,
        actor=admin,
        model=Subtopic,
        entity_type="subtopic",
        entity_id=subtopic_id,
        data=payload.model_dump(exclude_unset=True),
        ip=get_client_ip(request),
        ua=request.headers.get("user-agent"),
    )
    return SubtopicOut.model_validate(row)


@router.post("/subtopics/{subtopic_id}/archive", response_model=SubtopicOut)
def archive_subtopic(
    subtopic_id: uuid.UUID,
    request: Request,
    admin: User = Depends(_require_admin),  # noqa: B008
    db: Session = Depends(get_db),  # noqa: B008
) -> SubtopicOut:
    verify_origin_allowed(request)
    row = academic_service.admin_archive_entity(
        db,
        actor=admin,
        model=Subtopic,
        entity_type="subtopic",
        entity_id=subtopic_id,
        archive=True,
        ip=get_client_ip(request),
        ua=request.headers.get("user-agent"),
    )
    return SubtopicOut.model_validate(row)


# ---------- Curated NPTEL / SWAYAM Catalog Import ----------
@router.post("/catalog/import-nptel", response_model=NptelImportReportOut)
async def import_nptel_catalog(
    request: Request,
    file: UploadFile = File(...),  # noqa: B008
    admin: User = Depends(_require_admin),  # noqa: B008
    db: Session = Depends(get_db),  # noqa: B008
) -> NptelImportReportOut:
    verify_origin_allowed(request)
    raw = await file.read(5 * 1024 * 1024 + 1)
    if len(raw) > 5 * 1024 * 1024:
        raise AppError(
            code="CSV_TOO_LARGE",
            message="CSV import file must be 5 MB or smaller.",
            status_code=400,
        )
    report = nptel_swayam_catalog.import_nptel_swayam_csv(db, csv_bytes=raw, actor=admin)
    record_admin_action(
        db,
        actor=admin,
        action="catalog.import_nptel",
        entity_type="resource_catalog",
        entity_id=None,
        after_snapshot={
            "filename": file.filename,
            "inserted": report["inserted"],
            "updated": report["updated"],
            "skipped": report["skipped"],
        },
        ip_address=get_client_ip(request),
        user_agent=request.headers.get("user-agent"),
    )
    db.commit()
    return NptelImportReportOut(**report)


# ---------- Community Moderation: Reviews ----------
@router.get("/reviews", response_model=PaginatedResponse[ReviewOut])
def admin_list_reviews(
    moderation_status: str | None = None,
    q: str | None = Query(default=None, max_length=160),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    _admin: User = Depends(_require_admin),  # noqa: B008
    db: Session = Depends(get_db),  # noqa: B008
) -> PaginatedResponse[ReviewOut]:
    items, total = community_service.admin_list_reviews(
        db, moderation_status=moderation_status, q=q, page=page, page_size=page_size
    )
    return PaginatedResponse(
        items=[ReviewOut(**i) for i in items],
        total=total,
        page=page,
        page_size=page_size,
        has_next=(page * page_size) < total,
    )


@router.patch("/reviews/{review_id}/moderate", response_model=ReviewOut)
def admin_moderate_review(
    review_id: uuid.UUID,
    payload: ReviewModerationRequest,
    request: Request,
    admin: User = Depends(_require_admin),  # noqa: B008
    db: Session = Depends(get_db),  # noqa: B008
) -> ReviewOut:
    verify_origin_allowed(request)
    data = community_service.admin_moderate_review(
        db,
        admin=admin,
        review_id=review_id,
        moderation_status=payload.moderation_status,
        note=payload.note,
        ip_address=get_client_ip(request),
        user_agent=request.headers.get("user-agent"),
    )
    return ReviewOut(**data)


# ---------- Community Moderation: Reports ----------
@router.get("/reports", response_model=PaginatedResponse[ReportOut])
def admin_list_reports(
    status: str | None = None,
    report_type: str | None = None,
    q: str | None = Query(default=None, max_length=160),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    _admin: User = Depends(_require_admin),  # noqa: B008
    db: Session = Depends(get_db),  # noqa: B008
) -> PaginatedResponse[ReportOut]:
    items, total = community_service.admin_list_reports(
        db, status=status, report_type=report_type, q=q, page=page, page_size=page_size
    )
    return PaginatedResponse(
        items=[ReportOut(**i) for i in items],
        total=total,
        page=page,
        page_size=page_size,
        has_next=(page * page_size) < total,
    )


@router.patch("/reports/{report_id}", response_model=ReportOut)
def admin_resolve_report(
    report_id: uuid.UUID,
    payload: ReportResolveRequest,
    request: Request,
    admin: User = Depends(_require_admin),  # noqa: B008
    db: Session = Depends(get_db),  # noqa: B008
) -> ReportOut:
    verify_origin_allowed(request)
    data = community_service.admin_resolve_report(
        db,
        admin=admin,
        report_id=report_id,
        status=payload.status,
        resolution_note=payload.resolution_note,
        ip_address=get_client_ip(request),
        user_agent=request.headers.get("user-agent"),
    )
    return ReportOut(**data)


# ---------- Community Moderation: Contributor Submissions ----------
@router.get("/submissions", response_model=PaginatedResponse[SubmissionOut])
def admin_list_submissions(
    status: str | None = None,
    submission_type: str | None = None,
    q: str | None = Query(default=None, max_length=160),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    _admin: User = Depends(_require_admin),  # noqa: B008
    db: Session = Depends(get_db),  # noqa: B008
) -> PaginatedResponse[SubmissionOut]:
    items, total = community_service.list_all_submissions(
        db, status=status, submission_type=submission_type, q=q, page=page, page_size=page_size
    )
    return PaginatedResponse(
        items=[SubmissionOut(**i) for i in items],
        total=total,
        page=page,
        page_size=page_size,
        has_next=(page * page_size) < total,
    )


@router.patch("/submissions/{submission_id}/review", response_model=SubmissionOut)
def admin_review_submission(
    submission_id: uuid.UUID,
    payload: SubmissionReviewRequest,
    request: Request,
    admin: User = Depends(_require_admin),  # noqa: B008
    db: Session = Depends(get_db),  # noqa: B008
) -> SubmissionOut:
    verify_origin_allowed(request)
    data = community_service.review_submission(
        db,
        reviewer=admin,
        submission_id=submission_id,
        status=payload.status,
        review_note=payload.review_note,
        ip_address=get_client_ip(request),
        user_agent=request.headers.get("user-agent"),
    )
    return SubmissionOut(**data)


# ---------- User & Role Management ----------
@router.get("/users", response_model=PaginatedResponse[AdminUserOut])
def admin_list_users(
    role: str | None = None,
    is_active: bool | None = None,
    q: str | None = Query(default=None, max_length=160),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    _admin: User = Depends(_require_admin),  # noqa: B008
    db: Session = Depends(get_db),  # noqa: B008
) -> PaginatedResponse[AdminUserOut]:
    stmt = select(User)
    if role:
        stmt = stmt.where(User.role == role)
    if is_active is not None:
        stmt = stmt.where(User.is_active.is_(is_active))
    if q and q.strip():
        pat = f"%{q.strip()}%"
        stmt = stmt.where(User.email.ilike(pat) | User.full_name.ilike(pat))
    total = int(db.execute(select(func.count()).select_from(stmt.subquery())).scalar_one())
    rows = list(
        db.execute(
            stmt.order_by(desc(User.created_at))
            .offset((page - 1) * page_size)
            .limit(page_size)
        )
        .scalars()
        .all()
    )
    return PaginatedResponse(
        items=[AdminUserOut.model_validate(u) for u in rows],
        total=total,
        page=page,
        page_size=page_size,
        has_next=(page * page_size) < total,
    )


@router.patch("/users/{user_id}/role", response_model=AdminUserOut)
def admin_update_user_role(
    user_id: uuid.UUID,
    payload: AdminUserRoleUpdateRequest,
    request: Request,
    admin: User = Depends(_require_admin),  # noqa: B008
    db: Session = Depends(get_db),  # noqa: B008
) -> AdminUserOut:
    verify_origin_allowed(request)
    target = db.get(User, user_id)
    if target is None:
        raise AppError(code="NOT_FOUND", message="User not found.", status_code=404)
    if target.id == admin.id:
        if payload.is_active is False:
            raise AppError(
                code="SELF_DEACTIVATION_FORBIDDEN",
                message="Administrators cannot deactivate their own account.",
                status_code=400,
            )
        if payload.role != target.role:
            raise AppError(
                code="SELF_ROLE_CHANGE_FORBIDDEN",
                message="Administrators cannot change their own role.",
                status_code=400,
            )
    before = {"role": target.role, "is_active": target.is_active}
    was_active = target.is_active
    target.role = payload.role
    if payload.is_active is not None:
        target.is_active = payload.is_active
    revoked_sessions = 0
    if was_active and not target.is_active:
        rev_res = db.execute(
            update(UserSession)
            .where(UserSession.user_id == target.id, UserSession.revoked_at.is_(None))
            .values(revoked_at=datetime.now(UTC))
        )
        revoked_sessions = int(rev_res.rowcount or 0)
    record_admin_action(
        db,
        actor=admin,
        action="user.update_role",
        entity_type="user",
        entity_id=target.id,
        before_snapshot=before,
        after_snapshot={
            "role": target.role,
            "is_active": target.is_active,
            "revoked_sessions": revoked_sessions,
        },
        ip_address=get_client_ip(request),
        user_agent=request.headers.get("user-agent"),
    )
    db.commit()
    db.refresh(target)
    return AdminUserOut.model_validate(target)
