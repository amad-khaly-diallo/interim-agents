"""Tests for the `clients` resource. All data is fictitious."""

from typing import Any

import pytest
from fastapi.testclient import TestClient

from app import events
from tests.factories import client_payload, make_client, make_mission


def event_types() -> list[str]:
    return [e.type for e in events.recent()]


def test_create_client(client: TestClient) -> None:
    body = make_client(client)
    assert body["id"] > 0
    assert body["sector"] == "airport"
    assert body["created_at"] and body["updated_at"]
    assert events.recent()[-1].type == "clients.created"
    assert events.recent()[-1].data == {"id": body["id"], "name": body["name"], "sector": "airport"}


def test_create_minimal_client(client: TestClient) -> None:
    response = client.post(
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
def test_create_invalid_returns_422(client: TestClient, overrides: dict[str, Any]) -> None:
    assert client.post("/clients", json=client_payload(**overrides)).status_code == 422


def test_text_fields_are_sanitized(client: TestClient) -> None:
    body = make_client(client, name="Clinique\u200b des\u202e Tilleuls\x00")
    assert body["name"] == "Clinique des Tilleuls"


def test_get_client_and_404(client: TestClient) -> None:
    created = make_client(client)
    assert client.get(f"/clients/{created['id']}").json() == created
    response = client.get("/clients/999999")
    assert response.status_code == 404
    assert response.json() == {"detail": "Client not found"}


def test_list_pagination_and_sector_filter(client: TestClient) -> None:
    airport = make_client(client, sector="airport")
    logistics = make_client(client, name="Entrepôts Fictifs", sector="logistics")
    health = make_client(client, name="EHPAD Imaginaire", sector="healthcare")

    assert [c["id"] for c in client.get("/clients").json()] == [
        airport["id"],
        logistics["id"],
        health["id"],
    ]
    page = client.get("/clients", params={"limit": 1, "offset": 1}).json()
    assert [c["id"] for c in page] == [logistics["id"]]
    filtered = client.get("/clients", params={"sector": "healthcare"}).json()
    assert [c["id"] for c in filtered] == [health["id"]]
    assert client.get("/clients", params={"sector": "retail"}).status_code == 422
    assert client.get("/clients", params={"limit": 201}).status_code == 422


def test_update_client(client: TestClient) -> None:
    created = make_client(client)
    response = client.patch(
        f"/clients/{created['id']}", json={"contact_name": None, "sector": "logistics"}
    )
    assert response.status_code == 200
    body = response.json()
    assert body["contact_name"] is None
    assert body["sector"] == "logistics"
    assert body["name"] == created["name"]
    assert "clients.updated" in event_types()


@pytest.mark.parametrize("payload", [{"name": None}, {"sector": None}, {"sector": "retail"}])
def test_update_invalid_returns_422(client: TestClient, payload: dict[str, Any]) -> None:
    created = make_client(client)
    assert client.patch(f"/clients/{created['id']}", json=payload).status_code == 422


def test_update_unknown_returns_404(client: TestClient) -> None:
    assert client.patch("/clients/999999", json={"name": "X"}).status_code == 404


def test_delete_client(client: TestClient) -> None:
    created = make_client(client)
    assert client.delete(f"/clients/{created['id']}").status_code == 204
    assert client.get(f"/clients/{created['id']}").status_code == 404
    assert events.recent()[-1].type == "clients.deleted"
    assert client.delete(f"/clients/{created['id']}").status_code == 404


def test_delete_client_with_missions_returns_409(client: TestClient) -> None:
    created = make_client(client)
    make_mission(client, client_id=created["id"])
    response = client.delete(f"/clients/{created['id']}")
    assert response.status_code == 409
    assert "detail" in response.json()
    assert client.get(f"/clients/{created['id']}").status_code == 200
