from datetime import UTC, datetime

from fastapi import APIRouter
from fastapi.responses import JSONResponse

from app.config import get_settings
from app.database import check_database_and_pgvector
from app.schemas.health import HealthResponse, ReadinessResponse

router = APIRouter(tags=["health"])


@router.get("/health", response_model=HealthResponse, summary="Liveness check")
def liveness() -> HealthResponse:
    settings = get_settings()
    return HealthResponse(
        status="ok",
        service=settings.app_name,
        environment=settings.app_env,
        timestamp=datetime.now(UTC),
    )


@router.get(
    "/health/ready",
    response_model=ReadinessResponse,
    summary="Database and pgvector readiness check",
)
def readiness() -> JSONResponse:
    check = check_database_and_pgvector()
    is_ready = bool(check["database_connected"] and check["pgvector_enabled"])
    payload = ReadinessResponse(
        status="ready" if is_ready else "degraded",
        database_connected=bool(check["database_connected"]),
        postgres_version=check["postgres_version"],
        pgvector_enabled=bool(check["pgvector_enabled"]),
        pgvector_version=check["pgvector_version"],
        error=check["error"],
        timestamp=datetime.now(UTC),
    )
    return JSONResponse(
        status_code=200 if is_ready else 503,
        content=payload.model_dump(mode="json"),
    )
