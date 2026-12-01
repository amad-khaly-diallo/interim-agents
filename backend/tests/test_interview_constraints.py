"""Database-level guarantees behind the interview booking rules (concurrency safety net).

The service checks these rules first; these tests insert rows directly to prove that the
partial unique indexes still hold, and that `_commit` maps each one to the right error.
"""

from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy.orm import Session

from app.models import Application, Candidate, Client, Interview, Mission, Slot
from app.services import interviews as service


def _fixtures(db: Session) -> tuple[Application, Application, Slot, Slot]:
    candidate = Candidate(first_name="Lou", last_name="Contrainte", email="lou.c@example.com")
    other = Candidate(first_name="Max", last_name="Contrainte", email="max.c@example.com")
    client = Client(name="Escale Fictive", sector="airport")
    db.add_all([candidate, other, client])
    db.flush()
    mission = Mission(
        client_id=client.id,
        title="Agent de piste",
        sector="airport",
        start_date=datetime(2027, 1, 1).date(),
        end_date=datetime(2027, 2, 1).date(),
        positions=1,
    )
    db.add(mission)
    db.flush()
    first = Application(candidate_id=candidate.id, mission_id=mission.id)
    second = Application(candidate_id=other.id, mission_id=mission.id)
    start = datetime(2027, 1, 11, 9, tzinfo=UTC)
    slot_a = Slot(starts_at=start, ends_at=start + timedelta(minutes=30), recruiter="R")
    slot_b = Slot(starts_at=start, ends_at=start + timedelta(minutes=30), recruiter="S")
    db.add_all([first, second, slot_a, slot_b])
    db.flush()
    return first, second, slot_a, slot_b


def _interview(application: Application, slot: Slot, status: str = "scheduled") -> Interview:
    return Interview(
        application_id=application.id, slot_id=slot.id, status=status, booked_via="human"
    )


def test_slot_constraint_maps_to_slot_already_booked(db_session: Session) -> None:
    first, second, slot_a, _ = _fixtures(db_session)
    db_session.add(_interview(first, slot_a))
    db_session.flush()
    db_session.add(_interview(second, slot_a))
    with pytest.raises(service.SlotAlreadyBookedError):
        service._commit(db_session)


def test_application_constraint_maps_to_already_scheduled(db_session: Session) -> None:
    first, _, slot_a, slot_b = _fixtures(db_session)
    db_session.add(_interview(first, slot_a))
    db_session.flush()
    db_session.add(_interview(first, slot_b))
    with pytest.raises(service.ApplicationAlreadyScheduledError):
        service._commit(db_session)


def test_cancelled_rows_do_not_hold_slot_or_application(db_session: Session) -> None:
    first, second, slot_a, slot_b = _fixtures(db_session)
    db_session.add_all([_interview(first, slot_a, "cancelled"), _interview(first, slot_b)])
    db_session.add(_interview(second, slot_a))
    service._commit(db_session)  # no error


def test_other_integrity_errors_are_not_reported_as_double_booking(db_session: Session) -> None:
    first, _, _, _ = _fixtures(db_session)
    db_session.add(Interview(application_id=first.id, slot_id=999999, booked_via="human"))
    with pytest.raises(service.InterviewReferenceNotFoundError):
        service._commit(db_session)
