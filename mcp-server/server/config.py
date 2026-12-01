"""MCP server settings, read from the environment and from the repository-level `.env`.

Reuses the four `AGENT_TOKEN_*` of the backend: the same token authenticates the agent to this
server (inbound) and this server to the API on behalf of the agent (outbound).
"""

from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

# Resolve `.env` relative to this file (repo root), not to the current working directory.
REPO_ROOT = Path(__file__).resolve().parents[2]

PLACEHOLDER = "change-me"
MIN_SECRET_LENGTH = 32
AGENT_NAMES = ("orchestrator", "recruiter", "scheduler", "followup")
DEFAULT_ALLOWED_HOSTS = ("localhost:*", "127.0.0.1:*", "[::1]:*")
DEFAULT_ALLOWED_ORIGINS = ("http://localhost:*", "http://127.0.0.1:*", "http://[::1]:*")


def is_strong_secret(secret: str) -> bool:
    """Same rule as the backend: set, not the `change-me` placeholder, at least 32 chars."""
    return bool(secret) and PLACEHOLDER not in secret and len(secret) >= MIN_SECRET_LENGTH


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=REPO_ROOT / ".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    api_base_url: str = "http://localhost:8000"
    api_timeout_seconds: float = 10.0

    agent_token_orchestrator: str = ""
    agent_token_recruiter: str = ""
    agent_token_scheduler: str = ""
    agent_token_followup: str = ""

    mcp_host: str = "127.0.0.1"
    mcp_port: int = 8100
    # Comma-separated extra Host values accepted (DNS rebinding protection), e.g. `mcp-server:*`.
    mcp_allowed_hosts: str = ""

    def agent_tokens(self) -> dict[str, str]:
        """Enabled agents only: {agent name: token}."""
        tokens = {name: getattr(self, f"agent_token_{name}") for name in AGENT_NAMES}
        return {name: token for name, token in tokens.items() if is_strong_secret(token)}

    def disabled_agents(self) -> list[str]:
        enabled = self.agent_tokens()
        return [name for name in AGENT_NAMES if name not in enabled]

    def allowed_hosts(self) -> list[str]:
        extra = [h.strip() for h in self.mcp_allowed_hosts.split(",") if h.strip()]
        return list(dict.fromkeys([*DEFAULT_ALLOWED_HOSTS, *extra]))
