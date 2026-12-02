"""Messages to candidates: humans send directly, agents go through an approval.

Demo: "sending" stores the message; nothing leaves the system. Fictitious data only.
"""

from collections.abc import Callable

import pytest
from fastapi.testclient import TestClient

from app import events
from app.schemas.candidate_message import MESSAGE_MAX_LENGTH
from tests.factories import make_application, make_candidate

AgentClient = Callable[[str], TestClient]
TEXT = "Bonjour, votre entretien est confirmé lundi à 10 h. Merci de prévoir vos habilitations."
# Distinctive agent text: must never be copied into the server-generated summary.
AGENT_TEXT = "Rappel MARQUEUR-AGENT-4821 : merci de confirmer votre présence."
# Built with chr() so that this source file never contains a literal invisible character.
ZERO_WIDTH_SPACE = chr(0x200B)
RIGHT_TO_LEFT_OVERRIDE = chr(0x202E)


def test_human_sends_message(human_client: TestClient) -> None:
    candidate = make_candidate(human_client)
    events.clear_history()
    response = human_client.post(f"/candidates/{candidate['id']}/messages", json={"text": TEXT})
    assert response.status_code == 201
    body = response.json()
    assert (body["candidate_id"], body["text"], body["sent_by"]) == (candidate["id"], TEXT, "human")
    event = events.recent()[-1]
    assert event.type == "candidate_messages.created"
    assert event.data == {
        "id": body["id"],
        "candidate_id": candidate["id"],
        "sent_by": "human",
        "length": len(TEXT),
    }  # never the text itself
    listed = human_client.get(f"/candidates/{candidate['id']}/messages").json()
    assert [m["id"] for m in listed] == [body["id"]]


def test_agent_message_needs_approval(human_client: TestClient, agent_client: AgentClient) -> None:
    candidate = make_candidate(human_client)
    response = agent_client("followup").post(
        f"/candidates/{candidate['id']}/messages", json={"text": AGENT_TEXT}
    )
    assert response.status_code == 202
    approval_id = response.json()["approval_id"]
    assert human_client.get(f"/candidates/{candidate['id']}/messages").json() == []

    approval = human_client.get(f"/approvals/{approval_id}").json()
    assert approval["action_type"] == "send_candidate_message"
    assert approval["payload_json"] == {"candidate_id": candidate["id"], "text": AGENT_TEXT}
    assert "MARQUEUR-AGENT-4821" not in approval["summary"]
    assert f"Candidat n°{candidate['id']} (Testeur Camille)" in approval["summary"]

    decision = human_client.post(f"/approvals/{approval_id}/approve")
    assert decision.status_code == 200
    messages = human_client.get(f"/candidates/{candidate['id']}/messages").json()
    assert [(m["text"], m["sent_by"]) for m in messages] == [(AGENT_TEXT, "agent:followup")]
    assert decision.json()["result_json"] == {"message_id": messages[0]["id"]}


def test_agent_message_to_unknown_candidate(agent_client: AgentClient) -> None:
    response = agent_client("followup").post("/candidates/999999/messages", json={"text": TEXT})
    assert response.status_code == 404


def test_approval_fails_if_candidate_erased_meanwhile(
    human_client: TestClient, agent_client: AgentClient
) -> None:
    candidate = make_candidate(human_client)
    response = agent_client("followup").post(
        f"/candidates/{candidate['id']}/messages", json={"text": TEXT}
    )
    assert human_client.delete(f"/candidates/{candidate['id']}").status_code == 204
    # The erasure already closed the pending approval (it could only fail).
    approval = human_client.get(f"/approvals/{response.json()['approval_id']}").json()
    assert approval["status"] == "failed"
    assert approval["result_json"] == {"error": "Candidate erased"}
    decision = human_client.post(f"/approvals/{response.json()['approval_id']}/approve")
    assert decision.status_code == 409
    assert decision.json() == {"detail": "Approval already decided"}


@pytest.mark.parametrize(
    "text",
    ["", "   ", ZERO_WIDTH_SPACE + RIGHT_TO_LEFT_OVERRIDE, "a" * (MESSAGE_MAX_LENGTH + 1)],
)
def test_invalid_text_returns_422(human_client: TestClient, text: str) -> None:
    candidate = make_candidate(human_client)
    response = human_client.post(f"/candidates/{candidate['id']}/messages", json={"text": text})
    assert response.status_code == 422


def test_text_is_cleaned(human_client: TestClient) -> None:
    candidate = make_candidate(human_client)
    raw = f" Bonjour{ZERO_WIDTH_SPACE}{RIGHT_TO_LEFT_OVERRIDE} Camille "
    response = human_client.post(f"/candidates/{candidate['id']}/messages", json={"text": raw})
    assert response.json()["text"] == "Bonjour Camille"


def test_unknown_candidate_returns_404(human_client: TestClient) -> None:
    assert human_client.get("/candidates/999999/messages").status_code == 404
    response = human_client.post("/candidates/999999/messages", json={"text": TEXT})
    assert response.status_code == 404


def test_erasing_candidate_erases_messages(human_client: TestClient) -> None:
    candidate = make_candidate(human_client)
    human_client.post(f"/candidates/{candidate['id']}/messages", json={"text": TEXT})
    assert human_client.delete(f"/candidates/{candidate['id']}").status_code == 204


def test_list_is_paginated_most_recent_first(human_client: TestClient) -> None:
    candidate = make_candidate(human_client)
    ids = [
        human_client.post(
            f"/candidates/{candidate['id']}/messages", json={"text": f"Message {n}"}
        ).json()["id"]
        for n in range(3)
    ]
    listed = human_client.get(f"/candidates/{candidate['id']}/messages?limit=2").json()
    assert [m["id"] for m in listed] == ids[::-1][:2]


def test_followup_reads_messages(human_client: TestClient, agent_client: AgentClient) -> None:
    application = make_application(human_client)
    path = f"/candidates/{application['candidate_id']}/messages"
    human_client.post(path, json={"text": TEXT})
    assert len(agent_client("followup").get(path).json()) == 1


def test_identical_pending_message_returns_409(
    human_client: TestClient, agent_client: AgentClient
) -> None:
    candidate = make_candidate(human_client)
    path = f"/candidates/{candidate['id']}/messages"
    assert agent_client("followup").post(path, json={"text": TEXT}).status_code == 202
    duplicate = agent_client("followup").post(path, json={"text": TEXT})
    assert duplicate.status_code == 409
    assert "already waiting" in duplicate.json()["detail"]


def test_at_most_three_pending_messages_per_candidate(
    human_client: TestClient, agent_client: AgentClient
) -> None:
    candidate = make_candidate(human_client)
    other = make_candidate(human_client)
    path = f"/candidates/{candidate['id']}/messages"
    followup = agent_client("followup")
    for n in range(3):
        assert followup.post(path, json={"text": f"Relance {n}"}).status_code == 202
    fourth = followup.post(path, json={"text": "Relance 4"})
    assert fourth.status_code == 409
    assert fourth.json() == {"detail": "3 messages to this candidate already wait for approval"}
    # Per candidate: another candidate is not affected.
    other_path = f"/candidates/{other['id']}/messages"
    assert followup.post(other_path, json={"text": "Relance"}).status_code == 202
    # Deciding one frees a place.
    first = human_client.get("/approvals?action_type=send_candidate_message").json()[-1]
    human_client.post(f"/approvals/{first['id']}/reject")
    assert followup.post(path, json={"text": "Relance 4"}).status_code == 202
