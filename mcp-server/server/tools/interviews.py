"""`list_today_interviews`: the interviews of today (Europe/Paris), to greet with the kiosk.

The API has no date filter on `/interviews`: an interview's time is its slot's. So the tool reads
today's slots (`GET /slots?from&to`), the scheduled interviews (`GET /interviews?status=scheduled`),
keeps those whose slot is today, then reads each application for its `mission_id`. It is a join
of read-only API answers, no business rule. Never any name, first name nor contact detail.
"""

import logging
from datetime import date, datetime, time, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from server.api_client import ApiClient, ApiError
from server.tools.base import READ_ONLY, ToolSpec

logger = logging.getLogger(__name__)

TOOL = "list_today_interviews"
PARIS = ZoneInfo("Europe/Paris")
PAGE_SIZE = 200  # API maximum
MAX_PAGES = 5  # at most 1000 scheduled interviews read
MAX_INTERVIEWS = 30  # bounds the GET /applications/{id} calls


def now() -> datetime:
    """Current time (patched in tests)."""
    return datetime.now(PARIS)


async def _all_pages(api: ApiClient, path: str, params: dict[str, Any]) -> tuple[list, bool]:
    """Every item of a paginated list, up to MAX_PAGES. Returns (items, truncated)."""
    items: list = []
    for page in range(MAX_PAGES):
        response = await api.request(
            "GET",
            path,
            tool=TOOL,
            resource="Entretiens",
            params=params | {"limit": PAGE_SIZE, "offset": page * PAGE_SIZE},
        )
        batch = response.json()
        items.extend(batch)
        if len(batch) < PAGE_SIZE:
            return items, False
    return items, True


def _local_time(value: Any, day: date) -> str | None:
    """HH:MM in Paris if `value` is an aware datetime on `day` (Paris), else None."""
    try:
        moment = datetime.fromisoformat(str(value))
    except ValueError:
        return None
    if moment.tzinfo is None:  # the API always sends aware datetimes; never guess
        return None
    local = moment.astimezone(PARIS)
    return local.strftime("%H:%M") if local.date() == day else None


def _list_today_factory(api: ApiClient):
    async def list_today_interviews() -> dict[str, Any]:
        today = now().astimezone(PARIS).date()
        start = datetime.combine(today, time.min, tzinfo=PARIS)
        end = start + timedelta(days=1)
        slots, slots_truncated = await _all_pages(
            api, "/slots", {"from": start.isoformat(), "to": end.isoformat()}
        )
        slot_times = {
            s["id"]: t
            for s in slots
            if isinstance(s.get("id"), int) and (t := _local_time(s.get("starts_at"), today))
        }
        interviews, interviews_truncated = await _all_pages(
            api, "/interviews", {"status": "scheduled"}
        )
        today_interviews = sorted(
            (
                i
                for i in interviews
                if i.get("slot_id") in slot_times and i.get("status") != "cancelled"
            ),
            key=lambda i: (slot_times[i["slot_id"]], i["id"]),
        )
        truncated = slots_truncated or interviews_truncated
        if len(today_interviews) > MAX_INTERVIEWS:
            today_interviews = today_interviews[:MAX_INTERVIEWS]
            truncated = True

        result = []
        for interview in today_interviews:
            mission_id = None
            try:
                application = await api.request(
                    "GET",
                    f"/applications/{interview['application_id']}",
                    tool=TOOL,
                    resource="Candidature",
                )
                mission_id = application.json().get("mission_id")
            except ApiError as exc:
                if exc.status != 404:
                    raise
            result.append(
                {
                    "interview_id": interview["id"],
                    "time": slot_times[interview["slot_id"]],
                    "application_id": interview.get("application_id"),
                    "mission_id": mission_id if isinstance(mission_id, int) else None,
                    "status": interview.get("status"),
                }
            )
        output: dict[str, Any] = {
            "date": today.isoformat(),
            "count": len(result),
            "interviews": result,
        }
        if truncated:
            output["truncated"] = True
        return output

    return list_today_interviews


LIST_TODAY_INTERVIEWS = ToolSpec(
    name=TOOL,
    title="Lister les entretiens du jour",
    description=(
        "Liste les entretiens programmés AUJOURD'HUI (heure de Paris), triés par heure ; les "
        "entretiens annulés, terminés ou absents sont exclus. À utiliser pour obtenir "
        "l'interview_id nécessaire à robot_command (greet) quand le recruteur annonce l'arrivée "
        "d'une personne pour un entretien : choisir l'entretien d'après l'heure (et la mission) "
        "indiquées par le recruteur ; en cas de doute entre plusieurs entretiens, lui demander "
        "lequel. Ne sert pas à chercher des créneaux libres (list_free_slots). Aucune identité "
        "n'est fournie (ni nom, ni prénom, ni contact) et il ne faut pas en demander. "
        "Renvoie {date, count, interviews: [{interview_id, time (HH:MM, Paris), application_id, "
        "mission_id, status}]} ; truncated: true si la liste est incomplète."
    ),
    annotations=READ_ONLY,
    routes=(
        ("GET", "/slots"),
        ("GET", "/interviews"),
        ("GET", "/applications/{application_id}"),
    ),
    factory=_list_today_factory,
)
