"""Tests for the `missions` resource. All data is fictitious."""

from typing import Any

import pytest
from fastapi.testclient import TestClient

from app import events
from app.schemas.common import TAG_MAX_ITEMS, TAG_MAX_LENGTH
from tests.factories import make_application, make_client, make_mission, mission_payload


def test_create_mission(client: TestClient) -> None:
    body = make_mission(client)
    assert body["status"] == "open"
    assert body["positions"] == 3
    assert body["required_skills"] == ["agent de piste", "chargement bagages"]
    event = events.recent()[-1]
    assert event.type == "missions.created"
    assert set(event.data) == {"id", "client_id", "title", "sector", "status"}


def test_create_mission_unknown_client_returns_422(client: TestClient) -> None:
    response = client.post("/missions", json=mission_payload(999999))
    assert response.status_code == 422
    assert response.json() == {"detail": "Client not found"}


def test_same_day_mission_is_allowed(client: TestClient) -> None:
    body = make_mission(client, start_date="2027-01-15", end_date="2027-01-15")
    assert body["start_date"] == body["end_date"]


@pytest.mark.parametrize(
    "overrides",
    [
        {"end_date": "2027-01-14"},  # before start_date
        {"positions": 0},
        {"positions": 1001},
        {"sector": "retail"},
        {"status": "archived"},
        {"title": ""},
        {"title": "a" * 151},
        {"required_skills": ["a" * (TAG_MAX_LENGTH + 1)]},
        {"required_skills": [f"skill {i}" for i in range(TAG_MAX_ITEMS + 1)]},
        {"start_date": "pas-une-date"},
    ],
)
def test_create_invalid_returns_422(client: TestClient, overrides: dict[str, Any]) -> None:
    client_id = make_client(client)["id"]
    response = client.post("/missions", json=mission_payload(client_id, **overrides))
    assert response.status_code == 422


def test_required_skills_are_sanitized(client: TestClient) -> None:
    body = make_mission(client, required_skills=["cariste\u200b", "CACES\u2066 R489"])
    assert body["required_skills"] == ["cariste", "CACES R489"]


def test_get_mission_and_404(client: TestClient) -> None:
    created = make_mission(client)
    assert client.get(f"/missions/{created['id']}").json() == created
    response = client.get("/missions/999999")
    assert response.status_code == 404
    assert response.json() == {"detail": "Mission not found"}


def test_list_filters(client: TestClient) -> None:
    roissy = make_client(client)
    depot = make_client(client, name="Entrepôts Fictifs", sector="logistics")
    piste = make_mission(client, client_id=roissy["id"])
    draft = make_mission(client, client_id=roissy["id"], status="draft")
    cariste = make_mission(client, client_id=depot["id"], sector="logistics", title="Cariste")

    def ids(**params: Any) -> list[int]:
        response = client.get("/missions", params=params)
        assert response.status_code == 200
        return [m["id"] for m in response.json()]

    assert ids() == [piste["id"], draft["id"], cariste["id"]]
    assert ids(sector="logistics") == [cariste["id"]]
    assert ids(status="open") == [piste["id"], cariste["id"]]
    assert ids(client_id=roissy["id"]) == [piste["id"], draft["id"]]
    assert ids(client_id=roissy["id"], status="draft") == [draft["id"]]
    assert ids(limit=1, offset=2) == [cariste["id"]]
    assert client.get("/missions", params={"status": "archived"}).status_code == 422


def test_update_mission(client: TestClient) -> None:
    created = make_mission(client)
    response = client.patch(f"/missions/{created['id']}", json={"status": "filled", "positions": 5})
    assert response.status_code == 200
    assert response.json()["status"] == "filled"
    assert response.json()["positions"] == 5
    assert events.recent()[-1].type == "missions.updated"


def test_update_dates_checked_against_stored_values(client: TestClient) -> None:
    created = make_mission(client)  # 2027-01-15 -> 2027-02-15
    response = client.patch(f"/missions/{created['id']}", json={"end_date": "2027-01-01"})
    assert response.status_code == 422
    response = client.patch(f"/missions/{created['id']}", json={"start_date": "2027-03-01"})
    assert response.status_code == 422
    ok = client.patch(
        f"/missions/{created['id']}", json={"start_date": "2027-03-01", "end_date": "2027-03-31"}
    )
    assert ok.status_code == 200


@pytest.mark.parametrize(
    "payload", [{"client_id": 999999}, {"title": None}, {"positions": 0}, {"status": None}]
)
def test_update_invalid_returns_422(client: TestClient, payload: dict[str, Any]) -> None:
    created = make_mission(client)
    assert client.patch(f"/missions/{created['id']}", json=payload).status_code == 422


def test_update_unknown_returns_404(client: TestClient) -> None:
    assert client.patch("/missions/999999", json={"status": "closed"}).status_code == 404


def test_delete_mission(client: TestClient) -> None:
    created = make_mission(client)
    assert client.delete(f"/missions/{created['id']}").status_code == 204
    assert client.get(f"/missions/{created['id']}").status_code == 404
    assert events.recent()[-1].type == "missions.deleted"
    assert client.delete(f"/missions/{created['id']}").status_code == 404


def test_delete_mission_with_applications_returns_409(client: TestClient) -> None:
    mission = make_mission(client)
    make_application(client, mission_id=mission["id"])
    assert client.delete(f"/missions/{mission['id']}").status_code == 409
    assert client.get(f"/missions/{mission['id']}").status_code == 200
