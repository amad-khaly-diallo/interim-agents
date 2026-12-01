"""Helpers creating fictitious resources through the API (example.com only)."""

from datetime import UTC, datetime, timedelta
from itertools import count
from typing import Any

from fastapi.testclient import TestClient

_seq = count(1)

BASE_SLOT_START = datetime(2027, 1, 11, 9, 0, tzinfo=UTC)


def post(client: TestClient, path: str, payload: dict[str, Any]) -> dict[str, Any]:
    response = client.post(path, json=payload)
    assert response.status_code == 201, response.text
    return response.json()


def client_payload(**overrides: Any) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "name": "Aéroservices Fictifs Roissy",
        "sector": "airport",
        "address": "1 rue de l'Exemple, 95700 Roissy-en-France",
        "contact_name": "Alex Exemple",
    }
    payload.update(overrides)
    return payload


def make_client(client: TestClient, **overrides: Any) -> dict[str, Any]:
    return post(client, "/clients", client_payload(**overrides))


def mission_payload(client_id: int, **overrides: Any) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "client_id": client_id,
        "title": "Agent de piste H/F",
        "sector": "airport",
        "start_date": "2027-01-15",
        "end_date": "2027-02-15",
        "positions": 3,
        "required_skills": ["agent de piste", "chargement bagages"],
    }
    payload.update(overrides)
    return payload


def make_mission(
    client: TestClient, client_id: int | None = None, **overrides: Any
) -> dict[str, Any]:
    if client_id is None:
        client_id = make_client(client)["id"]
    return post(client, "/missions", mission_payload(client_id, **overrides))


def make_candidate(client: TestClient, **overrides: Any) -> dict[str, Any]:
    n = next(_seq)
    payload: dict[str, Any] = {
        "first_name": "Camille",
        "last_name": "Testeur",
        "email": f"candidat{n}@example.com",
        "skills": ["agent de piste"],
    }
    payload.update(overrides)
    return post(client, "/candidates", payload)


def make_application(
    client: TestClient,
    candidate_id: int | None = None,
    mission_id: int | None = None,
    **overrides: Any,
) -> dict[str, Any]:
    if candidate_id is None:
        candidate_id = make_candidate(client)["id"]
    if mission_id is None:
        mission_id = make_mission(client)["id"]
    payload = {"candidate_id": candidate_id, "mission_id": mission_id, **overrides}
    return post(client, "/applications", payload)


def slot_payload(start: datetime | None = None, **overrides: Any) -> dict[str, Any]:
    start = start or BASE_SLOT_START
    payload: dict[str, Any] = {
        "starts_at": start.isoformat(),
        "ends_at": (start + timedelta(minutes=30)).isoformat(),
        "recruiter": "Recruteur Fictif",
    }
    payload.update(overrides)
    return payload


def make_slot(
    client: TestClient, start: datetime | None = None, **overrides: Any
) -> dict[str, Any]:
    return post(client, "/slots", slot_payload(start, **overrides))
