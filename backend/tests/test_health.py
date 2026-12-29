from fastapi.testclient import TestClient

from app.api.v1 import health as health_module


def test_health_liveness_ok(client: TestClient) -> None:
    response = client.get("/api/v1/health")
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "ok"
    assert body["service"] == "SyllabusSync API"
    assert "timestamp" in body
    assert response.headers["x-content-type-options"] == "nosniff"
    assert response.headers["x-frame-options"] == "DENY"
    assert response.headers["referrer-policy"] == "strict-origin-when-cross-origin"
    assert response.headers.get("x-request-id")


def test_health_preserves_request_id(client: TestClient) -> None:
    response = client.get("/api/v1/health", headers={"X-Request-ID": "req-phase0-check"})
    assert response.status_code == 200
    assert response.headers["x-request-id"] == "req-phase0-check"


def test_health_ready_returns_200_when_db_and_pgvector_ok(
    client: TestClient, monkeypatch: object
) -> None:
    monkeypatch.setattr(  # type: ignore[attr-defined]
        health_module,
        "check_database_and_pgvector",
        lambda: {
            "database_connected": True,
            "postgres_version": "16.4",
            "pgvector_enabled": True,
            "pgvector_version": "0.8.0",
            "error": None,
        },
    )
    response = client.get("/api/v1/health/ready")
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "ready"
    assert body["pgvector_enabled"] is True


def test_health_ready_returns_503_when_pgvector_missing(
    client: TestClient, monkeypatch: object
) -> None:
    monkeypatch.setattr(  # type: ignore[attr-defined]
        health_module,
        "check_database_and_pgvector",
        lambda: {
            "database_connected": True,
            "postgres_version": "16.4",
            "pgvector_enabled": False,
            "pgvector_version": None,
            "error": None,
        },
    )
    response = client.get("/api/v1/health/ready")
    assert response.status_code == 503
    assert response.json()["status"] == "degraded"


def test_error_envelope_on_404(client: TestClient) -> None:
    response = client.get("/api/v1/does-not-exist")
    assert response.status_code == 404
    body = response.json()
    assert body["error"]["code"] == "HTTP_404"
    assert body["error"]["request_id"]
