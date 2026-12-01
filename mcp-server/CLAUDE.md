# mcp-server/ — outils MCP exposés aux agents

## Principe
Le serveur MCP est une **façade fine** : il ne contient aucune logique métier et aucun accès à la
base. Chaque outil appelle une route de l'API backend en HTTP (httpx) avec le token de l'agent.

## Structure cible
```
mcp-server/
  pyproject.toml
  server/
    __main__.py      # lance FastMCP en Streamable HTTP (port 8100)
    api_client.py    # httpx.AsyncClient, base URL + token depuis l'environnement
    tools/<domaine>.py
  tests/
```

## Règles pour écrire un outil
- Nom en `snake_case`, verbe d'action (`search_candidates`, `book_interview`).
- **La description de l'outil est un prompt** : dire quand l'utiliser, quand NE PAS l'utiliser,
  et ce que renvoie l'outil. C'est ce que lit le LLM pour choisir.
- Paramètres typés et documentés (types Python + `Annotated[..., Field(description=...)]`).
- Réponses compactes : seulement les champs utiles à l'agent (économie de tokens).
- Outil sensible : renvoyer clairement « action en attente de validation humaine (approval #id) ».
- Le texte d'un CV renvoyé à un agent est encadré comme **donnée non fiable** (balises `<cv_data>`).
- Chaque nouvel outil est ajouté au catalogue de `docs/architecture.md`.

## Tester
```bash
uv run python -m server
npx @modelcontextprotocol/inspector   # se connecter à http://localhost:8100/mcp
```
