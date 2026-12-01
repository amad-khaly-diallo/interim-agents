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


def application_status(client: TestClient, application_id: int) -> str:
    return client.get(f"/applications/{application_id}").json()["status"]


def set_status(client: TestClient, interview_id: int, status: str) -> Any:
    return client.patch(f"/interviews/{interview_id}", json={"status": status})


# --- create -------------------------------------------------------------------


@pytest.mark.parametrize("start", ["pending", "shortlisted"])
def test_create_interview_books_slot_and_moves_application(client: TestClient, start: str) -> None:
    application = make_application(client)
    client.patch(f"/applications/{application['id']}", json={"status": start})
    slot = make_slot(client)
    events.clear_history()

    interview = book(client, application_id=application["id"], slot_id=slot["id"])

    assert interview["status"] == "scheduled"
    assert interview["booked_via"] == "human"
    assert slot_of(client, interview)["is_booked"] is True
    assert application_status(client, application["id"]) == "interview"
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
    assert application_status(client, other_application["id"]) == "pending"


def test_second_scheduled_interview_for_same_application_returns_409(client: TestClient) -> None:
    """The application is in `interview` after the first booking: status check answers first."""
    first = book(client)
    response = client.post(
        "/interviews",
        json={"application_id": first["application_id"], "slot_id": make_slot(client)["id"]},
    )
    assert response.status_code == 409
    assert response.json() == {
        "detail": "Application must be pending or shortlisted to book an interview"
    }


def test_rejected_application_cannot_be_booked(client: TestClient) -> None:
    application = make_application(client)
    client.patch(f"/applications/{application['id']}", json={"status": "rejected"})
    slot = make_slot(client)
    response = client.post(
        "/interviews", json={"application_id": application["id"], "slot_id": slot["id"]}
    )
    assert response.status_code == 409
    assert slot_of(client, {"slot_id": slot["id"]})["is_booked"] is False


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


# --- status workflow ----------------------------------------------------------


def test_cancel_frees_slot_and_restores_application(client: TestClient) -> None:
    interview = book(client)
    events.clear_history()

    response = set_status(client, interview["id"], "cancelled")

    assert response.status_code == 200
    assert response.json()["status"] == "cancelled"
    assert slot_of(client, interview)["is_booked"] is False
    assert application_status(client, interview["application_id"]) == "shortlisted"
    assert [e.type for e in events.recent()] == [
        "interviews.updated",
        "slots.updated",
        "applications.updated",
    ]


def test_freed_slot_and_application_can_be_rebooked(client: TestClient) -> None:
    interview = book(client)
    set_status(client, interview["id"], "cancelled")
    # Another application takes the freed slot (the cancelled row stays as history)...
    rebooked = book(client, slot_id=interview["slot_id"])
    assert slot_of(client, rebooked)["is_booked"] is True
    # ...and the first application can be booked again on another slot.
    again = book(client, application_id=interview["application_id"])
    assert application_status(client, again["application_id"]) == "interview"


def test_cancelled_is_final(client: TestClient) -> None:
    interview = book(client)
    set_status(client, interview["id"], "cancelled")
    for target in ("scheduled", "done", "no_show"):
        response = set_status(client, interview["id"], target)
        assert response.status_code == 409
        assert "not allowed" in response.json()["detail"]
    assert slot_of(client, interview)["is_booked"] is False


def test_done_keeps_slot_booked_and_application_in_interview(client: TestClient) -> None:
    interview = book(client)
    assert set_status(client, interview["id"], "done").status_code == 200
    assert slot_of(client, interview)["is_booked"] is True
    assert application_status(client, interview["application_id"]) == "interview"
    # Outcome correction done <-> no_show is allowed, back to scheduled or cancelled is not.
    assert set_status(client, interview["id"], "no_show").status_code == 200
    assert set_status(client, interview["id"], "scheduled").status_code == 409
    assert set_status(client, interview["id"], "cancelled").status_code == 409


@pytest.mark.parametrize("payload", [{"status": None}, {"status": "postponed"}])
def test_update_invalid_returns_422(client: TestClient, payload: dict[str, Any]) -> None:
    interview = book(client)
    assert client.patch(f"/interviews/{interview['id']}", json=payload).status_code == 422


def test_update_unknown_returns_404(client: TestClient) -> None:
    assert set_status(client, 999999, "done").status_code == 404


# --- read / list --------------------------------------------------------------


def test_get_list_and_filters(client: TestClient) -> None:
    first = book(client)
    second = book(client)
    set_status(client, second["id"], "no_show")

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


# --- delete -------------------------------------------------------------------


def test_delete_scheduled_interview_frees_slot_and_restores_application(
    client: TestClient,
) -> None:
    interview = book(client)
    assert client.delete(f"/interviews/{interview['id']}").status_code == 204
    assert client.get(f"/interviews/{interview['id']}").status_code == 404
    assert slot_of(client, interview)["is_booked"] is False
    assert application_status(client, interview["application_id"]) == "shortlisted"
    assert "interviews.deleted" in [e.type for e in events.recent()]
    assert client.delete(f"/interviews/{interview['id']}").status_code == 404


def test_delete_done_interview_keeps_application_status(client: TestClient) -> None:
    interview = book(client)
    set_status(client, interview["id"], "done")
    assert client.delete(f"/interviews/{interview['id']}").status_code == 204
    assert application_status(client, interview["application_id"]) == "interview"


def test_slot_with_cancelled_interview_cannot_be_deleted(client: TestClient) -> None:
    interview = book(client)
    set_status(client, interview["id"], "cancelled")
    response = client.delete(f"/slots/{interview['slot_id']}")
    assert response.status_code == 409
    assert response.json() == {"detail": "Slot is referenced by past interviews"}
