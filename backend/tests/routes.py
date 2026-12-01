"""Enumerate the API routes (method, template) from the OpenAPI schema."""

from app.main import app

HTTP_METHODS = {"get", "post", "patch", "put", "delete"}


def api_routes() -> list[tuple[str, str]]:
    paths = app.openapi()["paths"]
    return sorted(
        (method.upper(), path)
        for path, operations in paths.items()
        for method in operations
        if method in HTTP_METHODS
    )


def concrete(template: str) -> str:
    """`/candidates/{candidate_id}/messages` -> `/candidates/1/messages`."""
    return "/".join("1" if part.startswith("{") else part for part in template.split("/"))
