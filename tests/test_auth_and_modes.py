"""双模式鉴权、user_id 透传与 /health 探活测试。"""

from fastapi.testclient import TestClient


def test_health_public(client_app: TestClient) -> None:
    resp = client_app.get("/health")
    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] == "ok"
    assert body["runtime_mode"] == "client"
    assert "version" in body


def test_client_mode_missing_token_rejected(client_app: TestClient) -> None:
    resp = client_app.post("/api/v1/sessions", json={})
    assert resp.status_code == 401


def test_client_mode_wrong_token_rejected(client_app: TestClient) -> None:
    resp = client_app.post("/api/v1/sessions", json={}, headers={"X-Agent-Token": "wrong"})
    assert resp.status_code == 401


def test_client_mode_bearer_token_accepted(client_app: TestClient) -> None:
    resp = client_app.post(
        "/api/v1/sessions",
        json={},
        headers={"Authorization": "Bearer test-agent-token"},
    )
    assert resp.status_code == 200
    assert resp.json()["session_id"].startswith("sess_")


def test_server_mode_missing_internal_token_rejected(server_app: TestClient) -> None:
    resp = server_app.post("/api/v1/sessions", json={}, headers={"X-User-Id": "u1"})
    assert resp.status_code == 401


def test_server_mode_missing_user_id_rejected(server_app: TestClient) -> None:
    resp = server_app.post(
        "/api/v1/sessions", json={}, headers={"X-Internal-Token": "test-internal-token"}
    )
    assert resp.status_code == 403


def test_server_mode_user_binding(server_app: TestClient, server_headers: dict[str, str]) -> None:
    resp = server_app.post("/api/v1/sessions", json={}, headers=server_headers)
    assert resp.status_code == 200
    body = resp.json()
    assert body["user_id"] == "u-100"
    assert body["tenant_id"] == "t-1"


def test_client_mode_session_defaults_local_user(
    client_app: TestClient, client_headers: dict[str, str]
) -> None:
    resp = client_app.post("/api/v1/sessions", json={}, headers=client_headers)
    assert resp.status_code == 200
    assert resp.json()["user_id"] == "local"


def test_cross_user_run_access_forbidden(
    server_app: TestClient, server_headers: dict[str, str]
) -> None:
    sess = server_app.post("/api/v1/sessions", json={}, headers=server_headers).json()
    other = dict(server_headers, **{"X-User-Id": "u-999"})
    resp = server_app.get("/api/v1/runs/run_nonexist/resume", headers=other)
    assert resp.status_code == 404
    resp2 = server_app.post(
        "/api/v1/sessions", json={"session_id": sess["session_id"]}, headers=other
    )
    assert resp2.status_code == 403
