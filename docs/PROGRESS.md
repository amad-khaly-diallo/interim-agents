# Progression — mémoire du projet

> Mettre à jour à la fin de chaque session de travail : ce qui est fait, ce qui est en cours,
> la prochaine étape. Rester court. Le hook de démarrage de session affiche la section
> « Prochaines étapes ».

## Fait
- 2026-12-01 : création du projet, environnement de dev agentique (règles, hooks, permissions,
  sous-agents, skills, mémoire), squelette des dossiers, docker-compose (postgres + n8n).
- 2026-12-01 : backend FastAPI initialisé (uv, SQLAlchemy 2, Alembic, pydantic-settings), ressource
  `candidates` (CRUD, filtres city/skill/status, pagination), bus d'événements en mémoire, 61 tests
  pytest sur base `interim_test` isolée, seed de 62 candidats fictifs dont 2 CV piégés
  (`sophie.lambert@example.com`, `thomas.girard@example.com`). Relu par security-reviewer :
  limites de taille + nettoyage des caractères invisibles, garde-fou du seed, CORS resserré.
- 2026-12-01 : ressources `clients`, `missions`, `applications`, `slots`, `interviews` (217 tests).
  Réservation d'entretien transactionnelle (verrous + index uniques partiels), transitions de statut
  contrôlées (`accepted` bloqué en attendant les approvals), score toujours accompagné d'une explication,
  nettoyage Unicode renforcé (NFKC + catégorie Cf : « ASCII smuggling »). Seed complet : 8 clients,
  15 missions, 26 candidatures, 240 créneaux, 3 entretiens ; téléphones en plage ARCEP fiction 06 39 98.
  Recherche OpenClaw archivée dans `docs/research/openclaw.md`.

## En cours
- (rien)

## Prochaines étapes
1. Auth : token de service par agent (Bearer) + login dashboard ; `created_by`/`booked_via` déduits de
   l'identité, plus fournis par le client ; liste blanche de routes par agent (aucun DELETE pour un agent).
2. `agent_actions` (journal de chaque appel d'agent) + `approvals` : `POST /interviews` par un agent → 202 +
   approval ; `accepted` via approval ; validation humaine qui exécute l'action.
3. SSE `GET /events/stream` authentifié (attention : `asyncio.Queue` non thread-safe depuis les routes
   sync → `loop.call_soon_threadsafe`).
4. Serveur MCP : `search_candidates`, `get_candidate`, `list_open_missions` ; champs candidats et
   `score_explanation` renvoyés entre délimiteurs « donnée non fiable » ; CV anonymisé au scoring.
5. OpenClaw (voir `docs/research/openclaw.md`) : délégation native, MCP streamable-http, Telegram allowlist.
6. Frontend : dashboard (texte brut pour score_explanation, jamais de Markdown/HTML), puis portail candidat.
7. Multi-agents, n8n, deux LLM. 8. Robot, déploiement VPS, vidéo, README final.

## Points en suspens
- Effacement RGPD d'un candidat : service en cascade (entretiens, candidatures, événements) à écrire.
- Missions : détecter les critères discriminatoires (âge, sexe, origine) avant scoring.
- Démarrage en production avec config refusée : la trace peut afficher l'URL de la base.
- Les sous-agents qui écrivent `\uXXXX` obtiennent parfois le caractère littéral : un test
  (`test_source_contains_no_literal_invisible_characters`) protège le backend.

## Questions ouvertes
- Fournisseur(s) de LLM et budget API.
- VPS : fournisseur et nom de domaine.
