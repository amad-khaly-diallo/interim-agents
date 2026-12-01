# Recherche SDK MCP Python (docs-researcher, 2026-12-01)

> Sources : https://pypi.org/pypi/mcp/json · github.com/modelcontextprotocol/python-sdk (branche `main` = v2,
> `docs/migration.md`, `docs/whats-new.md`, `docs/run/asgi.md`, `docs/run/deploy.md`,
> `docs/get-started/testing.md`, `src/mcp/server/mcpserver/server.py`) ·
> spec https://modelcontextprotocol.io/specification/2026-07-28/basic/transports/streamable-http
> Les signatures exactes ont été revérifiées dans le paquet installé (`.venv`) au moment du code.

## Version
- `mcp` 2.3.0 (2026-10-02) est la version stable ; la v1.x (1.30.0) est en maintenance.
- v2 : `FastMCP` → **`MCPServer`** (`from mcp.server import MCPServer`). `mcp.server.fastmcp` n'existe plus.
  C'est le même SDK officiel, renommé : pas un changement de stack.

## App ASGI Streamable HTTP
- Options passées à `streamable_http_app(...)` (plus au constructeur) : `streamable_http_path="/mcp"`,
  `json_response`, `stateless_http`, `transport_security`, `host`. `port` seulement sur `run()`.
- Plusieurs serveurs : `Mount("/recruiter", app=recruiter.streamable_http_app())` → URL `/recruiter/mcp`.
  Le lifespan des sous-apps ne tourne pas : l'app hôte doit entrer `server.session_manager.run()` de chaque
  serveur dans un `AsyncExitStack` (sinon `RuntimeError: Task group is not initialized`).

## Sécurité du transport
- DNS rebinding : `TransportSecuritySettings` (`mcp.server.transport_security`). Par défaut seuls
  `127.0.0.1:<port>`, `localhost:<port>`, `[::1]:<port>` sont acceptés (421 sinon, 403 si Origin invalide).
  `allowed_hosts` = chaînes exactes (`"mcp-server:*"` pour tout port). À passer à chaque `streamable_http_app()`.
- Spec 2026-07-28 : valider `Origin` (MUST), bind localhost en local (SHOULD), authentifier (SHOULD).
  Nouvelle révision sans session ni flux GET ; un serveur v2 sert aussi les clients 2025 (avec sessions).

## Outils
- `@server.tool(name=, title=, description=, annotations=ToolAnnotations(read_only_hint=...))`.
- `raise ToolError("...")` (`mcp.server.mcpserver.exceptions`) → `is_error: true`.
- `MCPServer(name, instructions="...")`.

## Tests
- En mémoire : `async with Client(server, raise_exceptions=True) as c: await c.call_tool(...)`
  (`from mcp import Client`), avec `pytest.mark.anyio`.
