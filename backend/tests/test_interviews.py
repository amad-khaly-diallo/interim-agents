"""Tests for the `interviews` resource, including the slot booking logic."""

from typing import Any

import pytest
from fastapi.testclient import TestClient

from app import events
from tests.factories import make_application, make_slot, post


def book(client: TestClient, **overrides: Any) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "application_id": overrides.pop("application_id", None) or make_application(client)["id"],
        "slot_id": overrides.pop("slot_id", None) or make_slot(client)["id"],
        **overrides,
    }
    return post(client, "/interviews", payload)


def slot_of(client: TestClient, interview: dict[str, Any]) -> dict[str, Any]:
    return client.get(f"/slots/{interview['slot_id']}").json()


def test_create_interview_books_slot_and_moves_application(client: TestClient) -> None:
    application = make_application(client, status="shortlisted")
    slot = make_slot(client)
    events.clear_history()

    interview = book(client, application_id=application["id"], slot_id=slot["id"])

    assert interview["status"] == "scheduled"
    assert interview["booked_via"] == "human"
    assert slot_of(client, interview)["is_booked"] is True
    assert client.get(f"/applications/{application['id']}").json()["status"] == "interview"
    assert [e.type for e in events.recent()] == [
        "interviews.created",
        "slots.updated",
        "applications.updated",
    ]
    assert set(events.recent()[0].data) == {
        "id",
        "application_id",
        "slot_id",
        "status",
        "booked_via",
    }


def test_booked_via_agent(client: TestClient) -> None:
    assert book(client, booked_via="agent")["booked_via"] == "agent"


def test_double_booking_returns_409(client: TestClient) -> None:
    first = book(client)
    other_application = make_application(client)
    response = client.post(
        "/interviews",
        json={"application_id": other_application["id"], "slot_id": first["slot_id"]},
    )
    assert response.status_code == 409
    assert response.json() == {"detail": "Slot already booked"}
    # The failed booking left the other application untouched.
    assert client.get(f"/applications/{other_application['id']}").json()["status"] == "pending"


@pytest.mark.parametrize("field", ["application_id", "slot_id"])
def test_create_with_unknown_reference_returns_422(client: TestClient, field: str) -> None:
    payload = {
        "application_id": make_application(client)["id"],
        "slot_id": make_slot(client)["id"],
        field: 999999,
    }
    response = client.post("/interviews", json=payload)
    assert response.status_code == 422
    assert response.json()["detail"].endswith("not found")


def test_create_invalid_booked_via_returns_422(client: TestClient) -> None:
    payload = {
        "application_id": make_application(client)["id"],
        "slot_id": make_slot(client)["id"],
        "booked_via": "telegram",
    }
    assert client.post("/interviews", json=payload).status_code == 422


def test_cancel_frees_slot_which_can_be_rebooked(client: TestClient) -> None:
    interview = book(client)
    events.clear_history()

    response = client.patch(f"/interviews/{interview['id']}", json={"status": "cancelled"})

    assert response.status_code == 200
    assert response.json()["status"] == "cancelled"
    assert slot_of(client, interview)["is_booked"] is False
    assert [e.type for e in events.recent()] == ["interviews.updated", "slots.updated"]
    # The freed slot can be booked by someone else (the cancelled row stays as history).
    rebooked = book(client, slot_id=interview["slot_id"])
    assert rebooked["slot_id"] == interview["slot_id"]
    assert slot_of(client, rebooked)["is_booked"] is True


def test_uncancel_rebooks_slot_or_409(client: TestClient) -> None:
    interview = book(client)
    client.patch(f"/interviews/{interview['id']}", json={"status": "cancelled"})
    response = client.patch(f"/interviews/{interview['id']}", json={"status": "scheduled"})
    assert response.status_code == 200
    assert slot_of(client, interview)["is_booked"] is True

    # Cancel again, let someone else take the slot, then try to re-activate: conflict.
    client.patch(f"/interviews/{interview['id']}", json={"status": "cancelled"})
    book(client, slot_id=interview["slot_id"])
    response = client.patch(f"/interviews/{interview['id']}", json={"status": "scheduled"})
    assert response.status_code == 409


def test_done_keeps_slot_booked(client: TestClient) -> None:
    interview = book(client)
    response = client.patch(f"/interviews/{interview['id']}", json={"status": "done"})
    assert response.status_code == 200
    assert slot_of(client, interview)["is_booked"] is True


@pytest.mark.parametrize("payload", [{"status": None}, {"status": "postponed"}])
def test_update_invalid_returns_422(client: TestClient, payload: dict[str, Any]) -> None:
    interview = book(client)
    assert client.patch(f"/interviews/{interview['id']}", json=payload).status_code == 422


def test_get_list_and_filters(client: TestClient) -> None:
    first = book(client)
    second = book(client)
    client.patch(f"/interviews/{second['id']}", json={"status": "no_show"})

    assert client.get(f"/interviews/{first['id']}").json() == first
    response = client.get("/interviews/999999")
    assert response.status_code == 404
    assert response.json() == {"detail": "Interview not found"}

    def ids(**params: Any) -> list[int]:
        return [i["id"] for i in client.get("/interviews", params=params).json()]

    assert ids() == [first["id"], second["id"]]
    assert ids(status="no_show") == [second["id"]]
    assert ids(application_id=first["application_id"]) == [first["id"]]
    assert ids(limit=1, offset=1) == [second["id"]]
    assert client.get("/interviews", params={"status": "postponed"}).status_code == 422


def test_update_unknown_returns_404(client: TestClient) -> None:
    assert client.patch("/interviews/999999", json={"status": "done"}).status_code == 404


def test_delete_interview_frees_slot(client: TestClient) -> None:
    interview = book(client)
    assert client.delete(f"/interviews/{interview['id']}").status_code == 204
    assert client.get(f"/interviews/{interview['id']}").status_code == 404
    assert slot_of(client, interview)["is_booked"] is False
    assert "interviews.deleted" in [e.type for e in events.recent()]
    assert client.delete(f"/interviews/{interview['id']}").status_code == 404


def test_slot_with_cancelled_interview_cannot_be_deleted(client: TestClient) -> None:
    interview = book(client)
    client.patch(f"/interviews/{interview['id']}", json={"status": "cancelled"})
    response = client.delete(f"/slots/{interview['slot_id']}")
    assert response.status_code == 409
    assert response.json() == {"detail": "Slot is referenced by past interviews"}
