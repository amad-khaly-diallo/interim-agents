"""`uv run python -m server`: serve every agent's MCP server over Streamable HTTP."""

import logging

import uvicorn

from server.app import create_app
from server.config import Settings


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
    logging.getLogger("httpx").setLevel(logging.WARNING)  # do not log every API URL
    settings = Settings()
    app = create_app(settings)
    logging.getLogger("server").info(
        "MCP servers mounted: %s", ", ".join(f"/{a}/mcp" for a in app.state.agents) or "none"
    )
    uvicorn.run(app, host=settings.mcp_host, port=settings.mcp_port)


if __name__ == "__main__":
    main()
