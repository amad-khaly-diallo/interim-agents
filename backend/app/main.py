"""FastAPI application entry point."""

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

from app.config import settings
from app.routers import applications, candidates, clients, interviews, missions, slots

app = FastAPI(title="Interim Agents API", version="0.1.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    # Auth will use a bearer token (Authorization header), not cookies: no credentials needed.
    allow_credentials=False,
    allow_methods=["GET", "POST", "PATCH", "DELETE"],
    allow_headers=["Authorization", "Content-Type"],
)


class HealthRead(BaseModel):
    status: str


@app.get("/health", response_model=HealthRead, tags=["system"])
def health() -> HealthRead:
    return HealthRead(status="ok")


app.include_router(candidates.router)
app.include_router(clients.router)
app.include_router(missions.router)
app.include_router(applications.router)
app.include_router(slots.router)
app.include_router(interviews.router)
