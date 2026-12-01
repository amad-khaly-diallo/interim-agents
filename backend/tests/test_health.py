from fastapi.testclient import TestClient


def test_health(human_client: TestClient) -> None:
    response = human_client.get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_cors_allows_dashboard_origin(human_client: TestClient) -> None:
    response = human_client.options(
        "/health",
        headers={"Origin": "http://localhost:5173", "Access-Control-Request-Method": "GET"},
    )
    assert response.headers.get("access-control-allow-origin") == "http://localhost:5173"
