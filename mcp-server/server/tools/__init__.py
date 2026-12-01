"""Tool catalogue and least privilege: which agent sees which tool.

`AGENT_TOOLS` must stay aligned with `backend/app/permissions.py` (checked by
`tests/test_exposure.py` through `TOOL_ROUTES`).
"""

from server.tools.applications import SCORE_APPLICATION
from server.tools.base import Route, ToolSpec
from server.tools.candidates import GET_CANDIDATE, SEARCH_CANDIDATES
from server.tools.missions import LIST_OPEN_MISSIONS
from server.tools.scheduling import BOOK_INTERVIEW, LIST_FREE_SLOTS

TOOLS: dict[str, ToolSpec] = {
    spec.name: spec
    for spec in (
        SEARCH_CANDIDATES,
        GET_CANDIDATE,
        LIST_OPEN_MISSIONS,
        SCORE_APPLICATION,
        LIST_FREE_SLOTS,
        BOOK_INTERVIEW,
    )
}

AGENT_TOOLS: dict[str, tuple[str, ...]] = {
    "recruiter": ("search_candidates", "get_candidate", "list_open_missions", "score_application"),
    "scheduler": ("list_free_slots", "book_interview"),
    "orchestrator": ("search_candidates", "get_candidate", "list_open_missions", "list_free_slots"),
    "followup": ("get_candidate",),
}

# API routes called by each tool, as (method, FastAPI route template).
TOOL_ROUTES: dict[str, tuple[Route, ...]] = {name: spec.routes for name, spec in TOOLS.items()}

__all__ = ["AGENT_TOOLS", "TOOLS", "TOOL_ROUTES", "ToolSpec"]
