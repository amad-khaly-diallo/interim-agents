---
name: add-api-resource
description: Ajoute une ressource complète à l'API métier FastAPI (modèle, migration, schémas, service, routes CRUD, événements, tests). Utiliser quand on crée une nouvelle entité (ex. missions, slots) ou qu'on veut exposer une entité existante.
---

# Ajouter une ressource API

Argument attendu : le nom de la ressource (ex. `missions`) et ses champs, sinon les prendre dans
`docs/architecture.md` (modèle de données).

## Étapes
1. **Modèle** `backend/app/models/<resource>.py` (SQLAlchemy 2, `Mapped[...]`, `created_at`/`updated_at`),
   importé dans `app/models/__init__.py` pour qu'Alembic le voie.
2. **Migration** : `cd backend && uv run alembic revision --autogenerate -m "add <resource>"`,
   relire le fichier généré, puis `uv run alembic upgrade head`.
3. **Schémas** `app/schemas/<resource>.py` : `<X>Create`, `<X>Update` (champs optionnels), `<X>Read`
   (`model_config = ConfigDict(from_attributes=True)`).
4. **Service** `app/services/<resource>.py` : fonctions `list_`, `get`, `create`, `update`, `delete`.
   Publier un événement (`events.publish("<resource>.created", ...)`) après chaque écriture.
5. **Router** `app/routers/<resource>.py` : `GET /<resource>` (pagination), `GET /<resource>/{id}`,
   `POST`, `PATCH /{id}`, `DELETE /{id}`. Codes : 201 création, 404 introuvable, 422 validation.
   Inclure le router dans `app/main.py`.
6. **Tests** `tests/test_<resource>.py` : création, liste, lecture, mise à jour, suppression, 404, 422.
7. `uv run pytest -q` doit passer.
8. Si la ressource doit être utilisée par un agent → enchaîner avec le skill `add-mcp-tool`.
9. Mettre à jour `docs/PROGRESS.md`.
