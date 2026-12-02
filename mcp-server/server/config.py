"""MCP server settings, read from the environment and from the repository-level `.env`.

Two separate secrets per agent:
- `MCP_TOKEN_<AGENT>` (inbound): OpenClaw -> this server. The only one OpenClaw ever holds.
- `AGENT_TOKEN_<AGENT>` (outbound): this server -> API, on behalf of the agent. Never leaves this
  process, so a leaked OpenClaw config cannot call the API directly, bypassing the tools
  (pseudonymization, framing of untrusted data).
"""

from collections import Counter
from dataclasses import dataclass, field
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


@dataclass(frozen=True)
class AgentTokens:
    inbound: str = field(repr=False)  # OpenClaw -> MCP server
    outbound: str = field(repr=False)  # MCP server -> API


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

    mcp_token_orchestrator: str = ""
    mcp_token_recruiter: str = ""
    mcp_token_scheduler: str = ""
    mcp_token_followup: str = ""

    mcp_host: str = "127.0.0.1"
    mcp_port: int = 8100
    # Comma-separated extra Host values accepted (DNS rebinding protection), e.g. `mcp-server:*`.
    mcp_allowed_hosts: str = ""

    def disabled_agents(self) -> dict[str, str]:
        """{agent name: reason}, the reason never containing a secret value."""
        inbound = {name: getattr(self, f"mcp_token_{name}") for name in AGENT_NAMES}
        outbound = {name: getattr(self, f"agent_token_{name}") for name in AGENT_NAMES}
        uses = Counter([*inbound.values(), *outbound.values()])
        reasons = {}
        for name in AGENT_NAMES:
            for prefix, tokens in (("MCP_TOKEN", inbound), ("AGENT_TOKEN", outbound)):
                env_name = f"{prefix}_{name.upper()}"
                if not is_strong_secret(tokens[name]):
                    reasons[name] = (
                        f"{env_name} is missing, a placeholder or shorter than "
                        f"{MIN_SECRET_LENGTH} characters"
                    )
                    break
                if uses[tokens[name]] > 1:
                    reasons[name] = f"{env_name} is reused: every token must be different"
                    break
        return reasons

    def enabled_tokens(self) -> dict[str, AgentTokens]:
        """Enabled agents only: both tokens strong and used nowhere else."""
        disabled = self.disabled_agents()
        return {
            name: AgentTokens(
                inbound=getattr(self, f"mcp_token_{name}"),
                outbound=getattr(self, f"agent_token_{name}"),
            )
            for name in AGENT_NAMES
            if name not in disabled
        }

    def allowed_hosts(self) -> list[str]:
        extra = [h.strip() for h in self.mcp_allowed_hosts.split(",") if h.strip()]
        return list(dict.fromkeys([*DEFAULT_ALLOWED_HOSTS, *extra]))
