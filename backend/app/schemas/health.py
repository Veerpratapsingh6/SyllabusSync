from datetime import datetime
from typing import Literal

from pydantic import BaseModel


class HealthResponse(BaseModel):
    status: Literal["ok"]
    service: str
    environment: str
    timestamp: datetime


class ReadinessResponse(BaseModel):
    status: Literal["ready", "degraded"]
    database_connected: bool
    postgres_version: str | None = None
    pgvector_enabled: bool
    pgvector_version: str | None = None
    error: str | None = None
    timestamp: datetime
