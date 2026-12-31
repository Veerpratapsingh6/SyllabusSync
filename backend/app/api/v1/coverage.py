"""Coverage intelligence, human verification, and embedding endpoints (/api/v1)."""

import uuid

from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy.orm import Session

from app.core.exceptions import AppError
from app.database import get_db
from app.dependencies import (
    check_auth_rate_limit,
    get_current_user,
    get_optional_current_user,
    require_roles,
    verify_origin_allowed,
)
from app.models.user import User
from app.schemas.coverage import (
    CoverageAnalyzeRequest,
    CoverageEvidenceOut,
    CoverageVerifyRequest,
    EmbeddingProfileOut,
    EmbeddingSearchHit,
    EmbeddingSearchRequest,
    EmbeddingSearchResponse,
    SubjectCoverageResponse,
    TopicCoverageDetailResponse,
)
from app.schemas.syllabus import BackgroundJobOut
from app.services import job_queue_service
from app.services.ai import coverage_analysis_service, embedding_service

router = APIRouter(tags=["coverage"])


@router.get("/coverage/profiles", response_model=list[EmbeddingProfileOut])
def get_embedding_profiles(
    db: Session = Depends(get_db),  # noqa: B008
) -> list[EmbeddingProfileOut]:
    profiles = embedding_service.list_profiles(db)
    return [EmbeddingProfileOut.model_validate(p) for p in profiles]


@router.get("/subjects/{subject_id}/coverage", response_model=SubjectCoverageResponse)
def get_subject_coverage(
    subject_id: uuid.UUID,
    user: User | None = Depends(get_optional_current_user),  # noqa: B008
    db: Session = Depends(get_db),  # noqa: B008
) -> SubjectCoverageResponse:
    data = coverage_analysis_service.get_subject_coverage(db, subject_id=subject_id, user=user)
    return SubjectCoverageResponse(**data)


@router.get("/topics/{topic_id}/coverage", response_model=TopicCoverageDetailResponse)
def get_topic_coverage(
    topic_id: uuid.UUID,
    include_history: bool = Query(default=False),
    user: User | None = Depends(get_optional_current_user),  # noqa: B008
    db: Session = Depends(get_db),  # noqa: B008
) -> TopicCoverageDetailResponse:
    data = coverage_analysis_service.get_topic_coverage(
        db, topic_id=topic_id, include_history=include_history, user=user
    )
    return TopicCoverageDetailResponse(**data)


@router.post("/coverage/analyze", response_model=BackgroundJobOut, status_code=202)
def enqueue_coverage_analysis(
    payload: CoverageAnalyzeRequest,
    request: Request,
    actor: User = Depends(get_current_user),  # noqa: B008
    db: Session = Depends(get_db),  # noqa: B008
) -> BackgroundJobOut:
    check_auth_rate_limit(request, bucket="coverage_analyze")
    verify_origin_allowed(request)
    if payload.subject_id is None and not payload.topic_ids:
        raise AppError(
            code="TARGET_REQUIRED",
            message="Provide subject_id or topic_ids to analyze coverage.",
            status_code=400,
        )
    if payload.subject_id is not None:
        coverage_analysis_service.assert_subject_coverage_access(
            db, subject_id=payload.subject_id, user=actor
        )
    if payload.topic_ids:
        for tid in payload.topic_ids:
            coverage_analysis_service.assert_topic_coverage_access(db, topic_id=tid, user=actor)

    job_payload = {
        "subject_id": str(payload.subject_id) if payload.subject_id else None,
        "topic_ids": [str(t) for t in payload.topic_ids] if payload.topic_ids else [],
        "resource_ids": [str(r) for r in payload.resource_ids] if payload.resource_ids else [],
        "preferred_language": payload.preferred_language,
        "actor_id": str(actor.id),
        "force": payload.force,
    }
    dedup_key = "subject_id" if payload.subject_id else None
    dedup_value = str(payload.subject_id) if payload.subject_id else None

    job, _created = job_queue_service.enqueue_job(
        db,
        job_type="analyze_coverage",
        payload=job_payload,
        requested_by_user_id=actor.id,
        dedup_key=dedup_key,
        dedup_value=dedup_value,
    )
    db.commit()
    db.refresh(job)
    return BackgroundJobOut.model_validate(job)


@router.post(
    "/subjects/{subject_id}/coverage/analyze",
    response_model=dict[str, object],
)
def run_subject_coverage_now(
    subject_id: uuid.UUID,
    request: Request,
    force: bool = Query(default=False),
    actor: User = Depends(require_roles("contributor", "admin")),  # noqa: B008
    db: Session = Depends(get_db),  # noqa: B008
) -> dict[str, object]:
    """Run evidence-based analysis synchronously for a subject (contributor/admin)."""
    check_auth_rate_limit(request, bucket="coverage_analyze")
    verify_origin_allowed(request)
    coverage_analysis_service.assert_subject_coverage_access(db, subject_id=subject_id, user=actor)
    summary = coverage_analysis_service.analyze_batch(
        db, subject_id=subject_id, user=actor, force=force
    )
    return {"subject_id": str(subject_id), "requested_by": str(actor.id), **summary}


@router.get("/coverage/{evidence_id}/history", response_model=list[CoverageEvidenceOut])
def get_evidence_supersession_history(
    evidence_id: uuid.UUID,
    user: User | None = Depends(get_optional_current_user),  # noqa: B008
    db: Session = Depends(get_db),  # noqa: B008
) -> list[CoverageEvidenceOut]:
    rows = coverage_analysis_service.get_evidence_history(db, evidence_id=evidence_id, user=user)
    return [CoverageEvidenceOut(**r) for r in rows]


@router.patch("/coverage/{evidence_id}/verify", response_model=CoverageEvidenceOut)
def human_verify_coverage(
    evidence_id: uuid.UUID,
    payload: CoverageVerifyRequest,
    request: Request,
    actor: User = Depends(require_roles("contributor", "admin")),  # noqa: B008
    db: Session = Depends(get_db),  # noqa: B008
) -> CoverageEvidenceOut:
    verify_origin_allowed(request)
    ip = request.client.host if request.client else None
    ua = request.headers.get("user-agent")
    data = coverage_analysis_service.verify_coverage_evidence(
        db,
        evidence_id=evidence_id,
        actor=actor,
        human_status=payload.human_verification_status,
        corrected_status=payload.human_corrected_status,
        note=payload.human_correction_note,
        ip_address=ip,
        user_agent=ua,
    )
    return CoverageEvidenceOut(**data)


@router.post(
    "/embeddings/subjects/{subject_id}",
    response_model=BackgroundJobOut,
    status_code=202,
)
def enqueue_subject_embeddings(
    subject_id: uuid.UUID,
    request: Request,
    actor: User = Depends(require_roles("contributor", "admin")),  # noqa: B008
    db: Session = Depends(get_db),  # noqa: B008
) -> BackgroundJobOut:
    verify_origin_allowed(request)
    coverage_analysis_service.assert_subject_coverage_access(db, subject_id=subject_id, user=actor)
    job, _created = job_queue_service.enqueue_job(
        db,
        job_type="embed_entities",
        payload={"scope": "subject", "subject_id": str(subject_id)},
        requested_by_user_id=actor.id,
        dedup_key="subject_id",
        dedup_value=str(subject_id),
    )
    db.commit()
    db.refresh(job)
    return BackgroundJobOut.model_validate(job)


@router.post("/embeddings/search", response_model=EmbeddingSearchResponse)
def semantic_search(
    payload: EmbeddingSearchRequest,
    request: Request,
    _actor: User = Depends(get_current_user),  # noqa: B008
    db: Session = Depends(get_db),  # noqa: B008
) -> EmbeddingSearchResponse:
    check_auth_rate_limit(request, bucket="embedding_search")
    verify_origin_allowed(request)
    profile = embedding_service.get_active_profile(db, task_type=payload.task_type)
    # RETRIEVAL_QUERY is transient (never persisted); SEMANTIC_SIMILARITY embeds symmetrically
    query_vec = (
        embedding_service.embed_transient_query(db, query=payload.query)
        if payload.task_type == "RETRIEVAL_DOCUMENT"
        else embedding_service.embed_texts(
            db,
            texts=[payload.query.strip()],
            task_type="SEMANTIC_SIMILARITY",
            model=profile.model_name,
            dimensions=profile.dimensions,
        )[0]
    )
    hits = embedding_service.find_similar_embeddings(
        db,
        query_vector=query_vec,
        task_type=payload.task_type,
        entity_types=payload.entity_types,
        limit=payload.limit,
    )
    return EmbeddingSearchResponse(
        profile=EmbeddingProfileOut.model_validate(profile),
        hits=[EmbeddingSearchHit(**h) for h in hits],
    )
