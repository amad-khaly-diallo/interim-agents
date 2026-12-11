# mcp-server/ — outils MCP exposés aux agents

## Principe
Le serveur MCP est une **façade fine** : il ne contient aucune logique métier et aucun accès à la
base. Chaque outil appelle une route de l'API backend en HTTP (httpx) avec le token de l'agent.

SDK MCP officiel Python **v2** (`mcp>=2.3,<3`) : la classe s'appelle `MCPServer`
(`from mcp.server import MCPServer`), anciennement `FastMCP` (même SDK, renommé).

## Structure
```
mcp-server/
  pyproject.toml        # projet uv (package = false), ruff, pytest
  server/
    __main__.py         # uv run python -m server -> uvicorn sur MCP_HOST:MCP_PORT (8100)
    app.py              # un MCPServer par agent, montés dans Starlette + auth entrante + /health
    config.py           # pydantic-settings : environnement puis .env racine
    api_client.py       # appels sortants : Bearer de l'agent + X-Agent-Tool, erreurs -> ToolError
    anonymize.py        # pseudonymisation du CV (nom, prénom, email, téléphones FR)
    untrusted.py        # wrap_untrusted : balises <untrusted_data> + échappement
    tools/
      __init__.py       # TOOLS, AGENT_TOOLS (qui voit quoi), TOOL_ROUTES (routes appelées)
      base.py           # ToolSpec (outil écrit une fois, enregistré sur plusieurs serveurs), pending_approval
      candidates.py     # search_candidates, get_candidate
      missions.py       # list_open_missions, create_mission, propose_candidates_to_client
      clients.py        # list_clients (id, nom, secteur seulement)
      messages.py       # send_candidate_message
      applications.py   # score_application
      scheduling.py     # list_free_slots, book_interview
      robot.py          # robot_command (borne d'accueil ; announce -> approval)
      interviews.py     # list_today_interviews (entretiens du jour, sans identité)
  tests/                # pytest, API simulée avec respx (aucun réseau, aucune base)
```

## Un serveur par agent (moindre privilège)
| URL | Outils |
|---|---|
| `/recruiter/mcp` | search_candidates, get_candidate, list_open_missions, score_application |
| `/scheduler/mcp` | list_free_slots, book_interview |
| `/orchestrator/mcp` | search_candidates, get_candidate, list_open_missions, list_free_slots, list_clients, create_mission, propose_candidates_to_client, robot_command, list_today_interviews |
| `/followup/mcp` | get_candidate, send_candidate_message |

- `AGENT_TOOLS` doit rester aligné sur `backend/app/permissions.py` : le test
  `tests/test_exposure.py` vérifie que chaque route de `TOOL_ROUTES` est autorisée pour l'agent.
- Un agent dont l'un des deux tokens (entrant, sortant) est vide, contient `change-me`, fait moins
  de 32 caractères ou est réutilisé ailleurs n'est pas monté (avertissement au démarrage, sans afficher le token).
- Le lifespan de l'app hôte entre `server.session_manager.run()` de chaque serveur
  (`AsyncExitStack`) : les lifespans des sous-apps montées ne tournent pas.

## Authentification
- **Entrante** (agent -> MCP) : `Authorization: Bearer <MCP_TOKEN_<AGENT>>`, le token de CET
  agent (`hmac.compare_digest`), sinon 401 `{"detail": "Unauthorized"}` (journalisé sans token).
  Refus par défaut : tout chemin exige le token, sauf exactement `GET`/`HEAD /health` (chemin de
  routage, sans `root_path`). Les connexions WebSocket sont refusées.
- **Sortante** (MCP -> API) : `AGENT_TOKEN_<AGENT>`, qu'OpenClaw ne connaît jamais, + `X-Agent-Tool: <outil>` (journalisé dans `agent_actions`).
- Protection DNS rebinding du SDK (`TransportSecuritySettings`) : Host autorisés `localhost:*`,
  `127.0.0.1:*`, `[::1]:*` + `MCP_ALLOWED_HOSTS` (ex. `mcp-server:*` en Docker) ; sinon 421.
  Origin navigateur autorisée : `http://localhost:*` / `127.0.0.1` uniquement (sinon 403).

## Règles pour écrire un outil
- Nom en `snake_case`, verbe d'action (`search_candidates`, `book_interview`).
- **La description de l'outil est un prompt** : dire quand l'utiliser, quand NE PAS l'utiliser,
  et ce que renvoie l'outil. C'est ce que lit le LLM pour choisir.
- Paramètres typés et documentés (`Annotated[..., Field(description=..., ge=, le=, max_length=)]`).
- Réponses compactes : seulement les champs utiles à l'agent (économie de tokens).
- Lecture : `annotations=READ_ONLY`. Outil sensible : renvoyer clairement
  « action en attente de validation humaine (approval #id) ».
- Minimisation : jamais de nom, email ni téléphone de candidat ; CV pseudonymisé (`anonymize_cv` :
  nom, prénom, emails, téléphones FR et internationaux, NIR, date de naissance, âge, adresse ;
  au mieux, « 5 ans d'expérience » est conservé).
- Tout texte libre non maîtrisé (CV, ville, compétences, certifications, titre et compétences
  d'une mission, nom du recruteur d'un créneau, `detail` d'erreur 409/422 de l'API, et
  `score_explanation` si un outil la renvoie) passe par `wrap_untrusted(value, field)` : NFKC,
  retrait des caractères invisibles (catégorie Cf, tags, sélecteurs de variante), échappement.
- Outils sensibles : passer par `pending_approval(...)`. Toute réponse autre que 202 + `approval_id` est une erreur (jamais présentée comme faite).
- Déclarer les routes appelées dans `ToolSpec.routes`, ajouter l'outil à `TOOLS` / `AGENT_TOOLS`.
- Erreurs API : lever `ApiError`/`ToolError` via `api_client` (message court, sans token ni URL).
- Chaque nouvel outil est ajouté au catalogue de `docs/architecture.md`.

## Commandes
```bash
uv sync
uv run pytest -q
uv run ruff check . && uv run ruff format --check .
uv run python -m server                 # http://127.0.0.1:8100/<agent>/mcp, /health
```

## Tester avec l'inspecteur MCP
```bash
uv run python -m server
npx @modelcontextprotocol/inspector
```
Transport « Streamable HTTP », URL `http://localhost:8100/recruiter/mcp` (ou `/scheduler/mcp`…),
en-tête `Authorization: Bearer <valeur de MCP_TOKEN_RECRUITER>` (token de l'agent de l'URL).
