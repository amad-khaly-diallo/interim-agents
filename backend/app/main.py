"""FastAPI application entry point.

Every route requires an authenticated principal (`app.auth.authorize`, app-wide dependency)
except the public ones listed in `app.permissions.PUBLIC_ROUTES`. Agents are restricted to their
allow-list, and every agent call is journaled by `app.audit.AgentAuditMiddleware`.

At startup, the 24 h retention purge of the robot commands runs once
(`app.services.robot_commands.purge_if_due`); a failure is logged and never blocks the start.
"""

import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
from starlette.concurrency import run_in_threadpool

from app.audit import AgentAuditMiddleware
from app.auth import authorize
from app.config import settings
from app.db import get_db
from app.request_limits import BodyLimitMiddleware, PortalAttemptsMiddleware
from app.routers import (
    agent_actions,
    applications,
    approvals,
    auth,
    candidate_messages,
    candidates,
    clients,
    events,
    interviews,
    kiosk,
    missions,
    portal,
    robot_commands,
    slots,
)
from app.services import robot_commands as robot_commands_service

logger = logging.getLogger(__name__)

# Interactive docs and the OpenAPI schema are development tools: not exposed in production.
_docs = (
    {} if not settings.is_production else {"docs_url": None, "redoc_url": None, "openapi_url": None}
)


def _startup_purge(fastapi_app: FastAPI) -> None:
    provider = fastapi_app.dependency_overrides.get(get_db, get_db)  # test database in tests
    generator = provider()
    db = None
    try:
        db = next(generator)
        robot_commands_service.purge_if_due(db, force=True)
    except Exception:  # the API must start even if the database is not ready yet
        logger.exception("Startup retention purge of robot commands failed")
        if db is not None:
            db.rollback()
    finally:
        generator.close()


@asynccontextmanager
async def lifespan(fastapi_app: FastAPI) -> AsyncIterator[None]:
    await run_in_threadpool(_startup_purge, fastapi_app)
    yield


app = FastAPI(
    title="Interim Agents API",
    version="0.1.0",
    dependencies=[Depends(authorize)],
    lifespan=lifespan,
    **_docs,
)

# Added first = innermost. Order of a request: CORS, audit, portal attempts, body limit, routes.
# The audit sees the final status code of every agent call (413 included).
app.add_middleware(BodyLimitMiddleware)
app.add_middleware(PortalAttemptsMiddleware)
app.add_middleware(AgentAuditMiddleware, fastapi_app=app)
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    # Auth uses a bearer token (Authorization header), not cookies: no credentials needed.
    allow_credentials=False,
    allow_methods=["GET", "POST", "PATCH", "DELETE"],
    allow_headers=[
        "Authorization",
        "Content-Type",
        "Last-Event-ID",
        "X-Portal-Token",
        "X-Kiosk-Token",
    ],
    expose_headers=["Retry-After"],  # shown on the login page after too many failures
)


class HealthRead(BaseModel):
    status: str


@app.get("/health", response_model=HealthRead, tags=["system"])
def health() -> HealthRead:
    """Public."""
    return HealthRead(status="ok")


app.include_router(auth.router)
app.include_router(candidates.router)
app.include_router(candidate_messages.router)
app.include_router(clients.router)
app.include_router(missions.router)
app.include_router(applications.router)
app.include_router(slots.router)
app.include_router(interviews.router)
app.include_router(approvals.router)
app.include_router(agent_actions.router)
app.include_router(events.router)
app.include_router(portal.router)
app.include_router(robot_commands.router)
app.include_router(kiosk.router)
