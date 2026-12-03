"""GDPR erasure of a candidate: approvals, agent journal and in-memory events are scrubbed.

Fictitious data only.
"""

from collections.abc import Callable
from typing import Any

from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.orm import Session

from app import events
from app.models import AgentAction, Base
from tests.factories import make_application, make_candidate, make_mission, make_slot

AgentClient = Callable[[str], TestClient]
MESSAGE = "Bonjour Camille, votre dossier est complet. Merci et à bientôt."


def get_json(client: TestClient, path: str) -> Any:
    response = client.get(path)
    assert response.status_code == 200, response.text
    return response.json()


def erase(human_client: TestClient, candidate_id: int) -> None:
    for application in get_json(human_client, f"/applications?candidate_id={candidate_id}"):
        for interview in get_json(human_client, f"/interviews?application_id={application['id']}"):
            assert human_client.delete(f"/interviews/{interview['id']}").status_code == 204
        assert human_client.delete(f"/applications/{application['id']}").status_code == 204
    assert human_client.delete(f"/candidates/{candidate_id}").status_code == 204


def test_erasure_scrubs_approvals(human_client: TestClient, agent_client: AgentClient) -> None:
    application = make_application(human_client)
    candidate_id = application["candidate_id"]
    slot = make_slot(human_client)
    booking = agent_client("scheduler").post(
        "/interviews", json={"application_id": application["id"], "slot_id": slot["id"]}
    )
    decided = human_client.post(
        f"/approvals/{booking.json()['approval_id']}/approve", json={"note": "OK pour Camille"}
    )
    assert decided.status_code == 200
    message = agent_client("followup").post(
        f"/candidates/{candidate_id}/messages", json={"text": MESSAGE}
    )
    other = make_candidate(human_client, first_name="Noé", last_name="Fictif")
    mission = make_mission(human_client, status="open")
    proposal = agent_client("orchestrator").post(
        f"/missions/{mission['id']}/proposals", json={"candidate_ids": [candidate_id, other["id"]]}
    )

    erase(human_client, candidate_id)

    for response in (booking, message, proposal):
        approval = get_json(human_client, f"/approvals/{response.json()['approval_id']}")
        assert approval["summary"] == "[candidat supprimé]"
        assert "text" not in approval["payload_json"]
        assert approval["payload_json"].get("candidate_id") is None
        assert candidate_id not in approval["payload_json"].get("candidate_ids", [])
        assert approval["decision_note"] is None
        assert "Camille" not in str(approval) and "Testeur" not in str(approval)
    # Already decided approvals keep their status; pending ones are closed as failed.
    booked = get_json(human_client, f"/approvals/{booking.json()['approval_id']}")
    assert booked["status"] == "approved"
    for response in (message, proposal):
        closed = get_json(human_client, f"/approvals/{response.json()['approval_id']}")
        assert closed["status"] == "failed"
        assert closed["decided_by"] == "system:erasure"
    scrubbed_proposal = get_json(human_client, f"/approvals/{proposal.json()['approval_id']}")
    assert scrubbed_proposal["payload_json"]["candidate_ids"] == [other["id"]]


def test_erasure_scrubs_agent_journal(human_client: TestClient, agent_client: AgentClient) -> None:
    candidate = make_candidate(human_client)
    other = make_candidate(human_client)
    agent_client("followup").get(f"/candidates/{candidate['id']}")
    agent_client("followup").post(f"/candidates/{candidate['id']}/messages", json={"text": MESSAGE})
    agent_client("followup").get(f"/candidates/{other['id']}")
    # A path that only starts with the same digits must not be touched.
    agent_client("followup").get(f"/candidates/{candidate['id']}0")

    erase(human_client, candidate["id"])

    actions = get_json(human_client, "/agent-actions?limit=200")
    by_path: dict[str, list[dict[str, Any]]] = {}
    for action in actions:
        by_path.setdefault(action["path"], []).append(action)
    for path in (f"/candidates/{candidate['id']}", f"/candidates/{candidate['id']}/messages"):
        for action in by_path[path]:
            assert action["input_json"] == {"_anonymized": "candidate erased"}
            assert action["output_json"] is None
    assert by_path[f"/candidates/{other['id']}"][0]["input_json"] != {
        "_anonymized": "candidate erased"
    }
    assert by_path[f"/candidates/{candidate['id']}0"][0]["input_json"]["query"] == {}
    assert MESSAGE not in str(actions)


def test_erasure_purges_in_memory_events(
    human_client: TestClient, agent_client: AgentClient
) -> None:
    application = make_application(human_client)
    candidate_id = application["candidate_id"]
    keeper = make_application(human_client)
    slot = make_slot(human_client)
    human_client.post(
        "/interviews", json={"application_id": application["id"], "slot_id": slot["id"]}
    )
    agent_client("followup").post(f"/candidates/{candidate_id}/messages", json={"text": MESSAGE})
    human_client.post(f"/candidates/{candidate_id}/messages", json={"text": MESSAGE})

    erase(human_client, candidate_id)

    purged_prefixes = ("approvals.", "applications.", "interviews.", "candidate_messages.")
    for event in events.recent(limit=500):
        if event.type.startswith(purged_prefixes):
            assert event.data.get("candidate_id") != candidate_id, event
            assert candidate_id not in event.data.get("candidate_ids", []), event
        if event.type.startswith("candidates."):
            assert event.type == "candidates.deleted" or event.data.get("id") != candidate_id
    # Events about other candidates are kept.
    assert any(
        e.type == "applications.created" and e.data["candidate_id"] == keeper["candidate_id"]
        for e in events.recent(limit=500)
    )


CV_MARK = "CV-MARQUEUR-7391 manutention de nuit"
EXPLANATION_MARK = "EXPLICATION-MARQUEUR-5526 profil solide"


def tables_containing(db: Session, needle: str) -> list[str]:
    """Search a text in every column of every row of every table."""
    return [
        table.name
        for table in Base.metadata.sorted_tables
        if db.scalar(
            text(f'SELECT count(*) FROM "{table.name}" AS t WHERE strpos(t::text, :needle) > 0'),
            {"needle": needle},
        )
    ]


def test_erasure_leaves_no_candidate_text_in_any_table(
    human_client: TestClient, agent_client: AgentClient, db_session: Session
) -> None:
    candidate = make_candidate(
        human_client, first_name="Zélie", last_name="Effacée", cv_text=CV_MARK
    )
    cid = candidate["id"]
    mission = make_mission(human_client)
    recruiter, scheduler = agent_client("recruiter"), agent_client("scheduler")
    scored = {"score": 80, "score_explanation": f"{EXPLANATION_MARK} ; {CV_MARK}"}
    body = {"candidate_id": cid, "mission_id": mission["id"], **scored}

    created = recruiter.post("/applications", json=body)
    assert created.status_code == 201
    aid = created.json()["id"]
    path = f"/applications/{aid}"
    # Journaled as a truncated preview, whether the id is inside the preview or after it.
    long_note = {**body, "note": CV_MARK * 1_000}
    long_note_first = {"note": CV_MARK * 1_000, **body}
    slot = make_slot(human_client)
    # An agent never replaces a score: a human clears it first, so that the PATCH below succeeds.
    assert human_client.patch(path, json={"score": None}).status_code == 200
    calls = [
        (recruiter.post("/applications", json=body), 409),
        (recruiter.post("/applications", json={**body, "score": 999}), 422),
        (
            recruiter.post("/applications", json={**body, "candidate_id": str(cid), "score": -1}),
            422,
        ),
        (recruiter.post("/applications", json=long_note), 409),
        (recruiter.post("/applications", json=long_note_first), 409),
        (recruiter.patch(path, json=scored), 200),
        (recruiter.patch(path, json={**scored, "status": "accepted"}), 422),
        (recruiter.patch(path, json={"status": "accepted", "note": CV_MARK}), 409),
        (recruiter.patch(f"/applications/0{aid}", json={**scored, "score": 999}), 422),
        (recruiter.delete(path), 403),
        (
            scheduler.post("/interviews", json={"application_id": aid, "slot_id": 0, "x": CV_MARK}),
            422,
        ),
        (
            scheduler.post(
                "/interviews", json={"application_id": aid, "slot_id": slot["id"], "x": CV_MARK}
            ),
            202,
        ),
        (agent_client("followup").post(f"/candidates/{cid}/messages", json={"text": CV_MARK}), 202),
        (recruiter.get("/candidates", params={"skill": "Zélie Effacée"}), 200),
        (recruiter.get("/candidates", params={"city": candidate["email"]}), 200),
    ]
    assert [response.status_code for response, _ in calls] == [expected for _, expected in calls]
    booking_id = calls[11][0].json()["approval_id"]
    assert human_client.post(f"/approvals/{booking_id}/approve", json={}).status_code == 200
    (interview,) = get_json(human_client, f"/interviews?application_id={aid}")
    refused = scheduler.patch(f"/interviews/{interview['id']}", json={"note": CV_MARK})
    assert refused.status_code == 403

    # Someone else's journal must survive.
    other = make_candidate(human_client)
    kept = {"candidate_id": other["id"], "mission_id": mission["id"], "score": 50}
    recruiter.post("/applications", json={**kept, "score_explanation": "TEXTE-CONSERVE"})

    before = db_session.query(AgentAction).count()
    assert set(tables_containing(db_session, CV_MARK)) >= {"agent_actions", "candidates"}
    assert "agent_actions" in tables_containing(db_session, EXPLANATION_MARK)

    erase(human_client, cid)

    for needle in ("MARQUEUR", "Zélie", "Effacée", candidate["email"]):
        assert tables_containing(db_session, needle) == [], needle
    assert "MARQUEUR" not in str(events.recent(limit=500))
    assert set(tables_containing(db_session, "TEXTE-CONSERVE")) == {"applications", "agent_actions"}
    assert db_session.query(AgentAction).count() == before  # anonymized, never deleted
