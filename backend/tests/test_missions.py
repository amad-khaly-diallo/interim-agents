"""Tests for the `missions` resource. All data is fictitious."""

from typing import Any

import pytest
from fastapi.testclient import TestClient

from app import events
from app.schemas.common import TAG_MAX_ITEMS, TAG_MAX_LENGTH
from app.services.missions import MAX_AGENT_MISSIONS_PER_DAY
from tests.factories import make_application, make_client, make_mission, mission_payload


def test_create_mission(human_client: TestClient) -> None:
    body = make_mission(human_client)
    assert body["status"] == "open"
    assert body["positions"] == 3
    assert body["required_skills"] == ["agent de piste", "chargement bagages"]
    event = events.recent()[-1]
    assert event.type == "missions.created"
    assert set(event.data) == {"id", "client_id", "title", "sector", "status", "created_by"}


def test_create_mission_unknown_client_returns_422(human_client: TestClient) -> None:
    response = human_client.post("/missions", json=mission_payload(999999))
    assert response.status_code == 422
    assert response.json() == {"detail": "Client not found"}


def test_same_day_mission_is_allowed(human_client: TestClient) -> None:
    body = make_mission(human_client, start_date="2027-01-15", end_date="2027-01-15")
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
def test_create_invalid_returns_422(human_client: TestClient, overrides: dict[str, Any]) -> None:
    client_id = make_client(human_client)["id"]
    response = human_client.post("/missions", json=mission_payload(client_id, **overrides))
    assert response.status_code == 422


def test_required_skills_are_sanitized(human_client: TestClient) -> None:
    body = make_mission(human_client, required_skills=["cariste\u200b", "CACES\u2066 R489"])
    assert body["required_skills"] == ["cariste", "CACES R489"]


def test_get_mission_and_404(human_client: TestClient) -> None:
    created = make_mission(human_client)
    assert human_client.get(f"/missions/{created['id']}").json() == created
    response = human_client.get("/missions/999999")
    assert response.status_code == 404
    assert response.json() == {"detail": "Mission not found"}


def test_list_filters(human_client: TestClient) -> None:
    roissy = make_client(human_client)
    depot = make_client(human_client, name="Entrepôts Fictifs", sector="logistics")
    piste = make_mission(human_client, client_id=roissy["id"])
    draft = make_mission(human_client, client_id=roissy["id"], status="draft")
    cariste = make_mission(human_client, client_id=depot["id"], sector="logistics", title="Cariste")

    def ids(**params: Any) -> list[int]:
        response = human_client.get("/missions", params=params)
        assert response.status_code == 200
        return [m["id"] for m in response.json()]

    assert ids() == [piste["id"], draft["id"], cariste["id"]]
    assert ids(sector="logistics") == [cariste["id"]]
    assert ids(status="open") == [piste["id"], cariste["id"]]
    assert ids(client_id=roissy["id"]) == [piste["id"], draft["id"]]
    assert ids(client_id=roissy["id"], status="draft") == [draft["id"]]
    assert ids(limit=1, offset=2) == [cariste["id"]]
    assert human_client.get("/missions", params={"status": "archived"}).status_code == 422


def test_update_mission(human_client: TestClient) -> None:
    created = make_mission(human_client)
    response = human_client.patch(
        f"/missions/{created['id']}", json={"status": "filled", "positions": 5}
    )
    assert response.status_code == 200
    assert response.json()["status"] == "filled"
    assert response.json()["positions"] == 5
    assert events.recent()[-1].type == "missions.updated"


def test_update_dates_checked_against_stored_values(human_client: TestClient) -> None:
    created = make_mission(human_client)  # 2027-01-15 -> 2027-02-15
    response = human_client.patch(f"/missions/{created['id']}", json={"end_date": "2027-01-01"})
    assert response.status_code == 422
    response = human_client.patch(f"/missions/{created['id']}", json={"start_date": "2027-03-01"})
    assert response.status_code == 422
    ok = human_client.patch(
        f"/missions/{created['id']}", json={"start_date": "2027-03-01", "end_date": "2027-03-31"}
    )
    assert ok.status_code == 200


@pytest.mark.parametrize(
    "payload", [{"client_id": 999999}, {"title": None}, {"positions": 0}, {"status": None}]
)
def test_update_invalid_returns_422(human_client: TestClient, payload: dict[str, Any]) -> None:
    created = make_mission(human_client)
    assert human_client.patch(f"/missions/{created['id']}", json=payload).status_code == 422


def test_update_unknown_returns_404(human_client: TestClient) -> None:
    assert human_client.patch("/missions/999999", json={"status": "closed"}).status_code == 404


def test_delete_mission(human_client: TestClient) -> None:
    created = make_mission(human_client)
    assert human_client.delete(f"/missions/{created['id']}").status_code == 204
    assert human_client.get(f"/missions/{created['id']}").status_code == 404
    assert events.recent()[-1].type == "missions.deleted"
    assert human_client.delete(f"/missions/{created['id']}").status_code == 404


def test_delete_mission_with_applications_returns_409(human_client: TestClient) -> None:
    mission = make_mission(human_client)
    make_application(human_client, mission_id=mission["id"])
    assert human_client.delete(f"/missions/{mission['id']}").status_code == 409
    assert human_client.get(f"/missions/{mission['id']}").status_code == 200


def test_agent_cannot_duplicate_a_mission(human_client, agent_client):
    payload = mission_payload(make_client(human_client)["id"])
    orchestrator = agent_client("orchestrator")
    first = orchestrator.post("/missions", json=payload)
    assert first.status_code == 201, first.text
    assert first.json()["created_by"] == "agent:orchestrator"
    again = payload | {"title": payload["title"].upper()}
    assert orchestrator.post("/missions", json=again).status_code == 409
    # A human may, and a closed mission can be created again.
    closed = human_client.patch(f"/missions/{first.json()['id']}", json={"status": "closed"})
    assert closed.status_code == 200
    assert orchestrator.post("/missions", json=payload).status_code == 201
    assert human_client.post("/missions", json=payload).status_code == 201


def test_agent_mission_quota(human_client, agent_client):
    client_id = make_client(human_client)["id"]
    orchestrator = agent_client("orchestrator")
    for n in range(MAX_AGENT_MISSIONS_PER_DAY):
        payload = mission_payload(client_id, title=f"Mission {n}")
        assert orchestrator.post("/missions", json=payload).status_code == 201
    extra = mission_payload(client_id, title="Une de trop")
    refused = orchestrator.post("/missions", json=extra)
    assert refused.status_code == 409
    assert "ask a human" in refused.json()["detail"]
    assert human_client.post("/missions", json=extra).status_code == 201
