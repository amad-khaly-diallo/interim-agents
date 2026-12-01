# backend/ — application métier (FastAPI)

## Structure cible
```
backend/
  pyproject.toml            # géré par uv
  alembic/ alembic.ini
  app/
    main.py                 # création de l'app, routers, CORS
    config.py               # pydantic-settings, lit .env
    db.py                   # engine, SessionLocal, get_db
    models/<resource>.py    # SQLAlchemy 2 (Mapped[...])
    schemas/<resource>.py   # Pydantic v2 : <X>Create, <X>Update, <X>Read
    routers/<resource>.py   # une ressource = un router
    services/               # logique métier (scoring, approvals, events)
    events.py               # bus d'événements en mémoire → SSE
    auth.py                 # tokens de service par agent + login dashboard
  tests/
    conftest.py             # base de test isolée, client HTTP
    test_<resource>.py
  scripts/seed.py           # données fictives (Faker fr_FR)
```

## Règles
- Les routes ne contiennent pas de logique métier : elles appellent `services/`.
- Chaque appel authentifié par un token d'agent écrit une ligne `agent_actions` (middleware ou dépendance).
- Les actions sensibles (`book_interview`, `send_candidate_message`, `propose_candidates_to_client`)
  créent une `approval` en `pending` et renvoient `202 Accepted` avec l'id de l'approval.
- Tout changement d'état publie un événement (`events.publish(...)`) pour le dashboard.
- Pagination `?limit=&offset=` sur les listes ; erreurs au format `{"detail": "..."}`.
- Migration Alembic pour tout changement de modèle (`uv run alembic revision --autogenerate -m "..."`).
- Tests : un fichier par ressource, cas nominal + cas d'erreur + permissions.

## Commandes
```bash
uv sync
uv run alembic upgrade head
uv run fastapi dev app/main.py      # http://localhost:8000/docs
uv run pytest -q
uv run python scripts/seed.py
```
