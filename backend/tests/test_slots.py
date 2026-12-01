"""Tests for the `slots` resource. All data is fictitious."""

from datetime import datetime, timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app import events
from tests.factories import BASE_SLOT_START, make_application, make_slot, post, slot_payload


def test_create_slot(human_client: TestClient) -> None:
    body = make_slot(human_client)
    assert body["is_booked"] is False
    assert body["recruiter"] == "Recruteur Fictif"
    assert events.recent()[-1].type == "slots.created"


def test_is_booked_cannot_be_set_by_client(human_client: TestClient) -> None:
    body = make_slot(human_client, is_booked=True)
    assert body["is_booked"] is False


def test_timezone_is_preserved(human_client: TestClient) -> None:
    body = make_slot(
        human_client, starts_at="2027-01-11T09:00:00+01:00", ends_at="2027-01-11T09:30:00+01:00"
    )
    stored = human_client.get(f"/slots/{body['id']}").json()
    # Same instant, whatever the offset used for the response.
    assert datetime.fromisoformat(stored["starts_at"]) == datetime.fromisoformat(
        "2027-01-11T08:00:00+00:00"
    )


@pytest.mark.parametrize(
    "overrides",
    [
        {"starts_at": "2027-01-11T09:00:00", "ends_at": "2027-01-11T09:30:00"},  # naive
        {"ends_at": BASE_SLOT_START.isoformat()},  # ends == starts
        {"ends_at": (BASE_SLOT_START - timedelta(minutes=5)).isoformat()},
        {"recruiter": ""},
        {"recruiter": "a" * 101},
    ],
)
def test_create_invalid_returns_422(human_client: TestClient, overrides: dict[str, Any]) -> None:
    assert human_client.post("/slots", json=slot_payload(**overrides)).status_code == 422


def test_get_slot_and_404(human_client: TestClient) -> None:
    created = make_slot(human_client)
    assert human_client.get(f"/slots/{created['id']}").json() == created
    response = human_client.get("/slots/999999")
    assert response.status_code == 404
    assert response.json() == {"detail": "Slot not found"}


def test_list_filters(human_client: TestClient) -> None:
    # Created out of order to check sorting by start time.
    later = make_slot(human_client, BASE_SLOT_START + timedelta(days=1))
    first = make_slot(human_client, BASE_SLOT_START)
    middle = make_slot(human_client, BASE_SLOT_START + timedelta(hours=1))
    post(
        human_client,
        "/interviews",
        {"application_id": make_application(human_client)["id"], "slot_id": middle["id"]},
    )

    def ids(**params: Any) -> list[int]:
        response = human_client.get("/slots", params=params)
        assert response.status_code == 200, response.text
        return [s["id"] for s in response.json()]

    assert ids() == [first["id"], middle["id"], later["id"]]
    assert ids(free_only=True) == [first["id"], later["id"]]
    start = BASE_SLOT_START
    assert ids(**{"from": (start + timedelta(minutes=1)).isoformat()}) == [
        middle["id"],
        later["id"],
    ]
    assert ids(to=(start + timedelta(hours=2)).isoformat()) == [first["id"], middle["id"]]
    window = {"from": start.isoformat(), "to": (start + timedelta(hours=2)).isoformat()}
    assert ids(**window, free_only=True) == [first["id"]]
    assert ids(limit=1, offset=1) == [middle["id"]]
    assert human_client.get("/slots", params={"from": "2027-01-11T09:00:00"}).status_code == 422


def test_update_slot(human_client: TestClient) -> None:
    created = make_slot(human_client)
    new_end = (BASE_SLOT_START + timedelta(hours=1)).isoformat()
    response = human_client.patch(
        f"/slots/{created['id']}", json={"ends_at": new_end, "recruiter": "Autre Recruteur"}
    )
    assert response.status_code == 200
    assert response.json()["recruiter"] == "Autre Recruteur"
    assert events.recent()[-1].type == "slots.updated"


@pytest.mark.parametrize(
    "payload",
    [
        {"ends_at": (BASE_SLOT_START - timedelta(hours=1)).isoformat()},  # vs stored starts_at
        {"starts_at": (BASE_SLOT_START + timedelta(hours=1)).isoformat()},  # vs stored ends_at
        {"starts_at": "2027-01-11T08:00:00"},
        {"recruiter": None},
    ],
)
def test_update_invalid_returns_422(human_client: TestClient, payload: dict[str, Any]) -> None:
    created = make_slot(human_client)
    assert human_client.patch(f"/slots/{created['id']}", json=payload).status_code == 422


def test_update_unknown_returns_404(human_client: TestClient) -> None:
    assert human_client.patch("/slots/999999", json={"recruiter": "X"}).status_code == 404


def test_moving_a_booked_slot_returns_409(human_client: TestClient) -> None:
    slot = make_slot(human_client)
    post(
        human_client,
        "/interviews",
        {"application_id": make_application(human_client)["id"], "slot_id": slot["id"]},
    )
    new_start = (BASE_SLOT_START - timedelta(hours=1)).isoformat()
    assert (
        human_client.patch(f"/slots/{slot['id']}", json={"starts_at": new_start}).status_code == 409
    )
    # Renaming the recruiter does not move the interview: allowed.
    assert human_client.patch(f"/slots/{slot['id']}", json={"recruiter": "R2"}).status_code == 200


def test_delete_slot(human_client: TestClient) -> None:
    created = make_slot(human_client)
    assert human_client.delete(f"/slots/{created['id']}").status_code == 204
    assert human_client.get(f"/slots/{created['id']}").status_code == 404
    assert events.recent()[-1].type == "slots.deleted"
    assert human_client.delete(f"/slots/{created['id']}").status_code == 404


def test_delete_booked_slot_returns_409(human_client: TestClient) -> None:
    slot = make_slot(human_client)
    post(
        human_client,
        "/interviews",
        {"application_id": make_application(human_client)["id"], "slot_id": slot["id"]},
    )
    response = human_client.delete(f"/slots/{slot['id']}")
    assert response.status_code == 409
    assert response.json() == {"detail": "Slot is booked: cancel the interview first"}
