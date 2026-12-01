"""Tests for the `clients` resource. All data is fictitious."""

from typing import Any

import pytest
from fastapi.testclient import TestClient

from app import events
from tests.factories import client_payload, make_client, make_mission


def event_types() -> list[str]:
    return [e.type for e in events.recent()]


def test_create_client(human_client: TestClient) -> None:
    body = make_client(human_client)
    assert body["id"] > 0
    assert body["sector"] == "airport"
    assert body["created_at"] and body["updated_at"]
    assert events.recent()[-1].type == "clients.created"
    assert events.recent()[-1].data == {"id": body["id"], "name": body["name"], "sector": "airport"}


def test_create_minimal_client(human_client: TestClient) -> None:
    response = human_client.post(
        "/clients", json={"name": "Logistique Imaginaire", "sector": "logistics"}
    )
    assert response.status_code == 201
    assert response.json()["address"] is None
    assert response.json()["contact_name"] is None


@pytest.mark.parametrize(
    "overrides",
    [
        {"sector": "retail"},
        {"name": ""},
        {"name": "a" * 151},
        {"address": "a" * 256},
        {"contact_name": "a" * 151},
        {"name": "\u200b\u200b"},
    ],
)
def test_create_invalid_returns_422(human_client: TestClient, overrides: dict[str, Any]) -> None:
    assert human_client.post("/clients", json=client_payload(**overrides)).status_code == 422


def test_text_fields_are_sanitized(human_client: TestClient) -> None:
    body = make_client(human_client, name="Clinique\u200b des\u202e Tilleuls\x00")
    assert body["name"] == "Clinique des Tilleuls"


def test_get_client_and_404(human_client: TestClient) -> None:
    created = make_client(human_client)
    assert human_client.get(f"/clients/{created['id']}").json() == created
    response = human_client.get("/clients/999999")
    assert response.status_code == 404
    assert response.json() == {"detail": "Client not found"}


def test_list_pagination_and_sector_filter(human_client: TestClient) -> None:
    airport = make_client(human_client, sector="airport")
    logistics = make_client(human_client, name="Entrepôts Fictifs", sector="logistics")
    health = make_client(human_client, name="EHPAD Imaginaire", sector="healthcare")

    assert [c["id"] for c in human_client.get("/clients").json()] == [
        airport["id"],
        logistics["id"],
        health["id"],
    ]
    page = human_client.get("/clients", params={"limit": 1, "offset": 1}).json()
    assert [c["id"] for c in page] == [logistics["id"]]
    filtered = human_client.get("/clients", params={"sector": "healthcare"}).json()
    assert [c["id"] for c in filtered] == [health["id"]]
    assert human_client.get("/clients", params={"sector": "retail"}).status_code == 422
    assert human_client.get("/clients", params={"limit": 201}).status_code == 422


def test_update_client(human_client: TestClient) -> None:
    created = make_client(human_client)
    response = human_client.patch(
        f"/clients/{created['id']}", json={"contact_name": None, "sector": "logistics"}
    )
    assert response.status_code == 200
    body = response.json()
    assert body["contact_name"] is None
    assert body["sector"] == "logistics"
    assert body["name"] == created["name"]
    assert "clients.updated" in event_types()


@pytest.mark.parametrize("payload", [{"name": None}, {"sector": None}, {"sector": "retail"}])
def test_update_invalid_returns_422(human_client: TestClient, payload: dict[str, Any]) -> None:
    created = make_client(human_client)
    assert human_client.patch(f"/clients/{created['id']}", json=payload).status_code == 422


def test_update_unknown_returns_404(human_client: TestClient) -> None:
    assert human_client.patch("/clients/999999", json={"name": "X"}).status_code == 404


def test_delete_client(human_client: TestClient) -> None:
    created = make_client(human_client)
    assert human_client.delete(f"/clients/{created['id']}").status_code == 204
    assert human_client.get(f"/clients/{created['id']}").status_code == 404
    assert events.recent()[-1].type == "clients.deleted"
    assert human_client.delete(f"/clients/{created['id']}").status_code == 404


def test_delete_client_with_missions_returns_409(human_client: TestClient) -> None:
    created = make_client(human_client)
    make_mission(human_client, client_id=created["id"])
    response = human_client.delete(f"/clients/{created['id']}")
    assert response.status_code == 409
    assert "detail" in response.json()
    assert human_client.get(f"/clients/{created['id']}").status_code == 200
