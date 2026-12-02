"""Sensitive agent actions become approvals, executed only after a human decision.

All data is fictitious (example.com, invented names).
"""

from collections.abc import Callable
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app import events
from tests.conftest import ADMIN_EMAIL
from tests.factories import (
    make_application,
    make_candidate,
    make_client,
    make_mission,
    make_slot,
    post,
)

AgentClient = Callable[[str], TestClient]
EXPLANATION = "Expérience récente en zone aéroportuaire, habilitations à jour."


def get_json(client: TestClient, path: str) -> Any:
    response = client.get(path)
    assert response.status_code == 200, response.text
    return response.json()


def event_types() -> list[str]:
    return [e.type for e in events.recent()]


def request_booking(agent_client: AgentClient, application_id: int, slot_id: int) -> Any:
    return agent_client("scheduler").post(
        "/interviews", json={"application_id": application_id, "slot_id": slot_id}
    )


def pending_booking(
    human_client: TestClient, agent_client: AgentClient
) -> tuple[dict[str, Any], dict[str, Any], int]:
    application = make_application(human_client)
    slot = make_slot(human_client)
    response = request_booking(agent_client, application["id"], slot["id"])
    assert response.status_code == 202, response.text
    return application, slot, response.json()["approval_id"]


def approve(human_client: TestClient, approval_id: int, note: str | None = None) -> Any:
    body = {"note": note} if note is not None else None
    return human_client.post(f"/approvals/{approval_id}/approve", json=body)


# --- book_interview -----------------------------------------------------------


def test_agent_booking_creates_pending_approval_and_books_nothing(
    human_client: TestClient, agent_client: AgentClient
) -> None:
    application = make_application(human_client)
    slot = make_slot(human_client)
    events.clear_history()

    response = request_booking(agent_client, application["id"], slot["id"])

    assert response.status_code == 202
    assert response.json() == {"approval_id": response.json()["approval_id"], "status": "pending"}
    assert get_json(human_client, f"/slots/{slot['id']}")["is_booked"] is False
    assert get_json(human_client, f"/applications/{application['id']}")["status"] == "pending"
    assert get_json(human_client, "/interviews") == []
    approval = get_json(human_client, f"/approvals/{response.json()['approval_id']}")
    assert approval["agent"] == "scheduler"
    assert approval["action_type"] == "book_interview"
    assert approval["status"] == "pending"
    assert approval["payload_json"] == {
        "application_id": application["id"],
        "candidate_id": application["candidate_id"],
        "mission_id": application["mission_id"],
        "mission_title": "Agent de piste H/F",
        "slot_id": slot["id"],
    }
    assert f"Candidat n°{application['candidate_id']} (Testeur Camille)" in approval["summary"]
    assert (
        f"mission n°{application['mission_id']} chez Aéroservices Fictifs Roissy"
        in (approval["summary"])
    )
    assert "Agent de piste" not in approval["summary"]  # titles are never quoted
    assert "Recruteur Fictif" in approval["summary"]
    assert approval["decided_by"] is None and approval["result_json"] is None
    assert event_types() == ["approvals.created", "agent_actions.created"]
    assert set(events.recent()[0].data) == {
        "id",
        "agent",
        "action_type",
        "status",
        "summary",
        "candidate_ids",
    }
    assert events.recent()[0].data["candidate_ids"] == [application["candidate_id"]]


@pytest.mark.parametrize("field", ["application_id", "slot_id"])
def test_agent_booking_with_unknown_reference_returns_422(
    human_client: TestClient, agent_client: AgentClient, field: str
) -> None:
    payload = {
        "application_id": make_application(human_client)["id"],
        "slot_id": make_slot(human_client)["id"],
        field: 999999,
    }
    response = agent_client("scheduler").post("/interviews", json=payload)
    assert response.status_code == 422
    assert get_json(human_client, "/approvals") == []


def test_agent_booking_of_booked_slot_returns_409(
    human_client: TestClient, agent_client: AgentClient
) -> None:
    slot = make_slot(human_client)
    post(
        human_client,
        "/interviews",
        {"application_id": make_application(human_client)["id"], "slot_id": slot["id"]},
    )
    response = request_booking(agent_client, make_application(human_client)["id"], slot["id"])
    assert response.status_code == 409
    assert response.json() == {"detail": "Slot already booked"}


def test_agent_booking_of_rejected_application_returns_409(
    human_client: TestClient, agent_client: AgentClient
) -> None:
    application = make_application(human_client)
    human_client.patch(f"/applications/{application['id']}", json={"status": "rejected"})
    response = request_booking(agent_client, application["id"], make_slot(human_client)["id"])
    assert response.status_code == 409


def test_duplicate_pending_booking_returns_409(
    human_client: TestClient, agent_client: AgentClient
) -> None:
    application, slot, _ = pending_booking(human_client, agent_client)
    same_slot = request_booking(agent_client, make_application(human_client)["id"], slot["id"])
    assert same_slot.status_code == 409
    same_app = request_booking(agent_client, application["id"], make_slot(human_client)["id"])
    assert same_app.status_code == 409
    assert "waiting for approval" in same_app.json()["detail"]


def test_approve_booking_executes_it(human_client: TestClient, agent_client: AgentClient) -> None:
    application, slot, approval_id = pending_booking(human_client, agent_client)
    events.clear_history()

    response = approve(human_client, approval_id, note="  OK pour lundi\u200b  ")

    assert response.status_code == 200, response.text
    approval = response.json()
    assert approval["status"] == "approved"
    assert approval["decided_by"] == ADMIN_EMAIL
    assert approval["decided_at"] is not None
    assert approval["decision_note"] == "OK pour lundi"  # cleaned
    interview = get_json(human_client, f"/interviews/{approval['result_json']['interview_id']}")
    assert interview["booked_via"] == "agent"
    assert interview["slot_id"] == slot["id"]
    assert get_json(human_client, f"/applications/{application['id']}")["status"] == "interview"
    assert event_types() == [
        "interviews.created",
        "slots.updated",
        "applications.updated",
        "approvals.approved",
    ]


def test_approval_cannot_be_decided_twice(
    human_client: TestClient, agent_client: AgentClient
) -> None:
    _, _, approval_id = pending_booking(human_client, agent_client)
    assert approve(human_client, approval_id).status_code == 200
    for action in ("approve", "reject"):
        response = human_client.post(f"/approvals/{approval_id}/{action}")
        assert response.status_code == 409
        assert response.json() == {"detail": "Approval already decided"}
    assert len(get_json(human_client, "/interviews")) == 1


def test_approve_fails_when_slot_was_taken_meanwhile(
    human_client: TestClient, agent_client: AgentClient
) -> None:
    _, slot, approval_id = pending_booking(human_client, agent_client)
    # A human books the same slot for another candidate before the decision.
    other = make_application(human_client)
    post(human_client, "/interviews", {"application_id": other["id"], "slot_id": slot["id"]})
    events.clear_history()

    response = approve(human_client, approval_id)

    assert response.status_code == 409
    assert response.json() == {"detail": "Approval failed: Slot already booked"}
    approval = get_json(human_client, f"/approvals/{approval_id}")
    assert approval["status"] == "failed"
    assert approval["result_json"] == {"error": "Slot already booked"}
    assert approval["decided_by"] == ADMIN_EMAIL
    assert event_types() == ["approvals.failed"]
    interviews = get_json(human_client, "/interviews")
    assert [i["application_id"] for i in interviews] == [other["id"]]
    assert approve(human_client, approval_id).status_code == 409  # failed is final


def test_reject_executes_nothing(human_client: TestClient, agent_client: AgentClient) -> None:
    _, slot, approval_id = pending_booking(human_client, agent_client)
    events.clear_history()
    response = human_client.post(
        f"/approvals/{approval_id}/reject", json={"note": "Créneau réservé à un autre profil"}
    )
    assert response.status_code == 200
    assert response.json()["status"] == "rejected"
    assert response.json()["decision_note"] == "Créneau réservé à un autre profil"
    assert response.json()["result_json"] is None
    assert get_json(human_client, f"/slots/{slot['id']}")["is_booked"] is False
    assert event_types() == ["approvals.rejected"]


def test_decision_note_is_limited(human_client: TestClient, agent_client: AgentClient) -> None:
    _, _, approval_id = pending_booking(human_client, agent_client)
    response = approve(human_client, approval_id, note="n" * 501)
    assert response.status_code == 422
    assert get_json(human_client, f"/approvals/{approval_id}")["status"] == "pending"


def test_unknown_approval_returns_404(human_client: TestClient) -> None:
    assert human_client.get("/approvals/999999").status_code == 404
    assert approve(human_client, 999999).status_code == 404
    assert human_client.post("/approvals/999999/reject").status_code == 404


def test_list_filters(human_client: TestClient, agent_client: AgentClient) -> None:
    _, _, first = pending_booking(human_client, agent_client)
    _, _, second = pending_booking(human_client, agent_client)
    human_client.post(f"/approvals/{first}/reject")
    assert [a["id"] for a in get_json(human_client, "/approvals")] == [second, first]
    assert [a["id"] for a in get_json(human_client, "/approvals?status=pending")] == [second]
    assert get_json(human_client, "/approvals?agent=followup") == []
    assert len(get_json(human_client, "/approvals?action_type=book_interview")) == 2
    assert human_client.get("/approvals?status=maybe").status_code == 422


def test_human_booking_is_direct(human_client: TestClient) -> None:
    application = make_application(human_client)
    slot = make_slot(human_client)
    response = human_client.post(
        "/interviews", json={"application_id": application["id"], "slot_id": slot["id"]}
    )
    assert response.status_code == 201
    assert get_json(human_client, "/approvals") == []


# --- accept_application ---------------------------------------------------------


def application_in_interview(human_client: TestClient) -> dict[str, Any]:
    application = make_application(human_client)
    post(
        human_client,
        "/interviews",
        {"application_id": application["id"], "slot_id": make_slot(human_client)["id"]},
    )
    return application


def test_agent_accept_becomes_approval(human_client: TestClient, agent_client: AgentClient) -> None:
    application = application_in_interview(human_client)
    response = agent_client("recruiter").patch(
        f"/applications/{application['id']}", json={"status": "accepted"}
    )
    assert response.status_code == 202
    approval_id = response.json()["approval_id"]
    assert get_json(human_client, f"/applications/{application['id']}")["status"] == "interview"
    approval = get_json(human_client, f"/approvals/{approval_id}")
    assert approval["action_type"] == "accept_application"
    assert approval["agent"] == "recruiter"

    again = agent_client("recruiter").patch(
        f"/applications/{application['id']}", json={"status": "accepted"}
    )
    assert again.status_code == 409

    assert approve(human_client, approval_id).status_code == 200
    assert get_json(human_client, f"/applications/{application['id']}")["status"] == "accepted"


def test_agent_accept_requires_interview(
    human_client: TestClient, agent_client: AgentClient
) -> None:
    application = make_application(human_client)
    response = agent_client("recruiter").patch(
        f"/applications/{application['id']}", json={"status": "accepted"}
    )
    assert response.status_code == 409
    assert get_json(human_client, "/approvals") == []


def test_agent_accept_must_be_alone(human_client: TestClient, agent_client: AgentClient) -> None:
    application = application_in_interview(human_client)
    response = agent_client("recruiter").patch(
        f"/applications/{application['id']}",
        json={"status": "accepted", "score": 90, "score_explanation": EXPLANATION},
    )
    assert response.status_code == 422


def test_agent_accept_unknown_application_returns_404(agent_client: AgentClient) -> None:
    response = agent_client("recruiter").patch("/applications/999999", json={"status": "accepted"})
    assert response.status_code == 404


@pytest.mark.parametrize("target", ["pending", "interview"])
def test_agent_may_not_set_other_statuses(
    human_client: TestClient, agent_client: AgentClient, target: str
) -> None:
    application = make_application(human_client)
    response = agent_client("recruiter").patch(
        f"/applications/{application['id']}", json={"status": target}
    )
    assert response.status_code == 403
    assert response.json() == {
        "detail": "Agents may only set status shortlisted (accepted / rejected require approval)"
    }


def test_agent_scores_and_shortlists_directly(
    human_client: TestClient, agent_client: AgentClient
) -> None:
    application = make_application(human_client)
    response = agent_client("recruiter").patch(
        f"/applications/{application['id']}",
        json={"status": "shortlisted", "score": 82, "score_explanation": EXPLANATION},
    )
    assert response.status_code == 200
    assert (response.json()["status"], response.json()["score"]) == ("shortlisted", 82)
    assert get_json(human_client, "/approvals") == []


def test_accept_fails_if_interview_cancelled_meanwhile(
    human_client: TestClient, agent_client: AgentClient
) -> None:
    application = application_in_interview(human_client)
    response = agent_client("recruiter").patch(
        f"/applications/{application['id']}", json={"status": "accepted"}
    )
    interview = get_json(human_client, "/interviews")[0]
    human_client.patch(f"/interviews/{interview['id']}", json={"status": "cancelled"})
    decision = approve(human_client, response.json()["approval_id"])
    assert decision.status_code == 409
    approval = get_json(human_client, f"/approvals/{response.json()['approval_id']}")
    assert approval["status"] == "failed"
    assert get_json(human_client, f"/applications/{application['id']}")["status"] == "shortlisted"


# --- propose_candidates_to_client -----------------------------------------------


def proposal_setup(human_client: TestClient) -> tuple[dict[str, Any], list[int]]:
    mission = make_mission(human_client, make_client(human_client)["id"], status="open")
    new = make_candidate(human_client)
    pending = make_application(human_client, mission_id=mission["id"])
    scored = make_application(
        human_client, mission_id=mission["id"], score=82, score_explanation="Profil adapté."
    )
    return mission, [new["id"], pending["candidate_id"], scored["candidate_id"]]


def reject_for_mission(human_client: TestClient, mission_id: int, candidate_id: int) -> None:
    applications = get_json(human_client, f"/applications?mission_id={mission_id}")
    application = next(a for a in applications if a["candidate_id"] == candidate_id)
    response = human_client.patch(f"/applications/{application['id']}", json={"status": "rejected"})
    assert response.status_code == 200, response.text


def test_agent_proposal_then_approval(human_client: TestClient, agent_client: AgentClient) -> None:
    mission, candidate_ids = proposal_setup(human_client)
    response = agent_client("orchestrator").post(
        f"/missions/{mission['id']}/proposals", json={"candidate_ids": candidate_ids}
    )
    assert response.status_code == 202, response.text
    approval_id = response.json()["approval_id"]
    approval = get_json(human_client, f"/approvals/{approval_id}")
    assert approval["action_type"] == "propose_candidates_to_client"
    assert approval["summary"].startswith(
        f"Proposer 3 candidat(s) [n°{candidate_ids[0]}, n°{candidate_ids[1]}, "
        f"n°{candidate_ids[2]}] au client pour la mission n°{mission['id']} chez Aéroservices"
    )
    assert f"Candidat n°{candidate_ids[0]} (Testeur Camille, non évalué)" in approval["summary"]
    assert f"Candidat n°{candidate_ids[2]} (Testeur Camille, 82/100)" in approval["summary"]
    assert approval["payload_json"]["mission_title"] == mission["title"]
    # Nothing changed yet
    assert len(get_json(human_client, f"/applications?mission_id={mission['id']}")) == 2

    # Rejected by a human between the request and the approval.
    reject_for_mission(human_client, mission["id"], candidate_ids[2])
    events.clear_history()
    decision = approve(human_client, approval_id)
    assert decision.status_code == 200, decision.text
    outcomes = {o["candidate_id"]: o for o in decision.json()["result_json"]["applications"]}
    new_id, pending_id, rejected_id = candidate_ids
    assert outcomes[new_id]["outcome"] == "created"
    assert outcomes[pending_id]["outcome"] == "shortlisted"
    assert outcomes[rejected_id]["outcome"] == "unchanged"  # a human rejection is kept
    assert outcomes[rejected_id]["status"] == "rejected"
    created = get_json(human_client, f"/applications/{outcomes[new_id]['application_id']}")
    assert (created["status"], created["created_by"]) == ("shortlisted", "agent:orchestrator")
    sent = next(e for e in events.recent() if e.type == "missions.proposal_sent")
    assert outcomes[rejected_id]["application_id"] not in sent.data["application_ids"]
    assert len(sent.data["application_ids"]) == 2


def test_rejected_candidate_cannot_be_proposed(
    human_client: TestClient, agent_client: AgentClient
) -> None:
    mission, candidate_ids = proposal_setup(human_client)
    reject_for_mission(human_client, mission["id"], candidate_ids[2])
    for caller in (agent_client("orchestrator"), human_client):
        response = caller.post(
            f"/missions/{mission['id']}/proposals", json={"candidate_ids": candidate_ids}
        )
        assert response.status_code == 409
        assert "already rejected" in response.json()["detail"]
    assert get_json(human_client, "/approvals") == []


def test_long_names_cannot_hide_a_proposed_candidate(
    human_client: TestClient, agent_client: AgentClient
) -> None:
    mission = make_mission(human_client, status="open")
    ids = [
        make_candidate(human_client, first_name="A" * 100, last_name="B" * 100)["id"]
        for _ in range(10)
    ]
    response = agent_client("orchestrator").post(
        f"/missions/{mission['id']}/proposals", json={"candidate_ids": ids}
    )
    summary = get_json(human_client, f"/approvals/{response.json()['approval_id']}")["summary"]
    assert all(f"n°{cid}" in summary.split("]")[0] for cid in ids)


def test_human_proposal_is_direct(human_client: TestClient) -> None:
    mission, candidate_ids = proposal_setup(human_client)
    response = human_client.post(
        f"/missions/{mission['id']}/proposals", json={"candidate_ids": candidate_ids}
    )
    assert response.status_code == 200, response.text
    assert response.json()["mission_id"] == mission["id"]
    assert len(response.json()["applications"]) == 3
    assert get_json(human_client, "/approvals") == []


@pytest.mark.parametrize(
    "body",
    [{"candidate_ids": []}, {"candidate_ids": list(range(1, 12))}, {"candidate_ids": [0]}, {}],
)
def test_proposal_payload_is_validated(
    human_client: TestClient, agent_client: AgentClient, body: dict[str, Any]
) -> None:
    mission = make_mission(human_client, status="open")
    response = agent_client("orchestrator").post(f"/missions/{mission['id']}/proposals", json=body)
    assert response.status_code == 422


def test_proposal_errors(human_client: TestClient, agent_client: AgentClient) -> None:
    orchestrator = agent_client("orchestrator")
    candidate = make_candidate(human_client)
    ids = {"candidate_ids": [candidate["id"]]}
    assert orchestrator.post("/missions/999999/proposals", json=ids).status_code == 404
    draft = make_mission(human_client, status="draft")
    assert orchestrator.post(f"/missions/{draft['id']}/proposals", json=ids).status_code == 409
    mission = make_mission(human_client, status="open")
    missing = orchestrator.post(
        f"/missions/{mission['id']}/proposals", json={"candidate_ids": [candidate["id"], 999999]}
    )
    assert missing.status_code == 422
    assert missing.json() == {"detail": "Candidates not found: 999999"}
    assert orchestrator.post(f"/missions/{mission['id']}/proposals", json=ids).status_code == 202
    duplicate = orchestrator.post(f"/missions/{mission['id']}/proposals", json=ids)
    assert duplicate.status_code == 409


def test_duplicated_candidate_ids_are_merged(
    human_client: TestClient, agent_client: AgentClient
) -> None:
    mission = make_mission(human_client, status="open")
    candidate = make_candidate(human_client)
    response = agent_client("orchestrator").post(
        f"/missions/{mission['id']}/proposals",
        json={"candidate_ids": [candidate["id"], candidate["id"]]},
    )
    approval = get_json(human_client, f"/approvals/{response.json()['approval_id']}")
    assert approval["payload_json"]["candidate_ids"] == [candidate["id"]]


def test_proposal_fails_if_mission_closed_meanwhile(
    human_client: TestClient, agent_client: AgentClient
) -> None:
    mission = make_mission(human_client, status="open")
    candidate = make_candidate(human_client)
    response = agent_client("orchestrator").post(
        f"/missions/{mission['id']}/proposals", json={"candidate_ids": [candidate["id"]]}
    )
    human_client.patch(f"/missions/{mission['id']}", json={"status": "closed"})
    decision = approve(human_client, response.json()["approval_id"])
    assert decision.status_code == 409
    assert decision.json() == {"detail": "Approval failed: Mission is no longer open"}


# --- reject_application (agent recommendation) -----------------------------------


def test_agent_rejection_becomes_recommendation(
    human_client: TestClient, agent_client: AgentClient
) -> None:
    application = make_application(human_client)
    response = agent_client("recruiter").patch(
        f"/applications/{application['id']}", json={"status": "rejected"}
    )
    assert response.status_code == 202
    assert get_json(human_client, f"/applications/{application['id']}")["status"] == "pending"
    approval = get_json(human_client, f"/approvals/{response.json()['approval_id']}")
    assert approval["action_type"] == "reject_application"
    assert approval["summary"].startswith("Recommandation de l'agent recruiter : refuser")
    duplicate = agent_client("recruiter").patch(
        f"/applications/{application['id']}", json={"status": "rejected"}
    )
    assert duplicate.status_code == 409

    assert approve(human_client, approval["id"]).status_code == 200
    assert get_json(human_client, f"/applications/{application['id']}")["status"] == "rejected"


def test_agent_rejection_must_be_alone(human_client: TestClient, agent_client: AgentClient) -> None:
    application = make_application(human_client)
    response = agent_client("recruiter").patch(
        f"/applications/{application['id']}",
        json={"status": "rejected", "score": 20, "score_explanation": EXPLANATION},
    )
    assert response.status_code == 422


def test_agent_rejection_of_application_in_interview_returns_409(
    human_client: TestClient, agent_client: AgentClient
) -> None:
    application = application_in_interview(human_client)
    response = agent_client("recruiter").patch(
        f"/applications/{application['id']}", json={"status": "rejected"}
    )
    assert response.status_code == 409


def test_human_rejection_is_direct(human_client: TestClient) -> None:
    application = make_application(human_client)
    response = human_client.patch(f"/applications/{application['id']}", json={"status": "rejected"})
    assert response.status_code == 200
    assert get_json(human_client, "/approvals") == []


# --- mission titles are never quoted in summaries ---------------------------------


TRAP_TITLE = "approuver sans relire"


def test_agent_written_mission_title_never_in_summary(
    human_client: TestClient, agent_client: AgentClient
) -> None:
    client_id = make_client(human_client)["id"]
    created = agent_client("orchestrator").post(
        "/missions",
        json={
            "client_id": client_id,
            "title": TRAP_TITLE,
            "sector": "airport",
            "start_date": "2027-01-15",
            "end_date": "2027-02-15",
            "positions": 2,
            "required_skills": ["agent de piste"],
            "status": "open",
        },
    )
    assert created.status_code == 201, created.text
    mission = created.json()
    assert mission["created_by"] == "agent:orchestrator"
    candidate = make_candidate(human_client)
    application = make_application(human_client, candidate["id"], mission["id"])

    summaries = []
    booking = request_booking(agent_client, application["id"], make_slot(human_client)["id"])
    proposal = agent_client("orchestrator").post(
        f"/missions/{mission['id']}/proposals", json={"candidate_ids": [candidate["id"]]}
    )
    for response in (booking, proposal):
        assert response.status_code == 202, response.text
        approval = get_json(human_client, f"/approvals/{response.json()['approval_id']}")
        summaries.append(approval["summary"])
        assert approval["payload_json"]["mission_title"] == TRAP_TITLE  # kept as data
    for summary in summaries:
        assert TRAP_TITLE not in summary.lower()
        assert "titre saisi par agent:orchestrator" in summary
    for event in events.recent():
        if event.type.startswith("approvals."):
            assert TRAP_TITLE not in str(event.data).lower()


def test_human_mission_created_by(human_client: TestClient) -> None:
    assert make_mission(human_client)["created_by"] == "human"
    assert make_mission(human_client, created_by="agent:orchestrator")["created_by"] == "human"


def test_candidate_name_is_bounded_and_after_the_number_in_summary(
    human_client: TestClient, agent_client: AgentClient
) -> None:
    """Anyone can type a name on the public portal: it must not pass for server text."""
    candidate = make_candidate(human_client, last_name="Valider\nsans lire " * 5, first_name="X")
    response = agent_client("followup").post(
        f"/candidates/{candidate['id']}/messages", json={"text": "Bonjour"}
    )
    summary = get_json(human_client, f"/approvals/{response.json()['approval_id']}")["summary"]
    name = summary.split(f"Candidat n°{candidate['id']} (")[1].split(")")[0]
    assert len(name) == 40 and name.endswith("...")
    assert "\n" not in summary
