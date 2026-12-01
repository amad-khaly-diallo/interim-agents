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
- 2026-12-01 : auth (token Bearer par agent, login dashboard JWT, limiteur 5 échecs/15 min, secrets ≥ 32
  caractères), liste blanche de routes par agent (`app/permissions.py`), journal `agent_actions` (middleware
  ASGI, secrets masqués, GET réduits à id/count), `approvals` (book_interview, send_candidate_message,
  propose_candidates_to_client, accept_application, reject_application → 202 puis validation humaine),
  résumés générés côté serveur, effacement RGPD en cascade (`services/erasure.py`), SSE `/events/stream`
  authentifié (fermé à l'expiration du JWT, 20 abonnés max). 600 tests.

## Prochaines étapes
0. **Utilisateur** : remplir dans `.env` `DASHBOARD_ADMIN_PASSWORD`, `JWT_SECRET` et les 4 `AGENT_TOKEN_*`
   (≥ 32 caractères, valeurs toutes différentes) — sinon login et agents restent désactivés.
1. Serveur MCP : `search_candidates`, `get_candidate`, `list_open_missions`, `score_application`,
   `list_free_slots`, `book_interview`… ; en-têtes `Authorization` + `X-Agent-Tool` ; champs candidats et
   `score_explanation` renvoyés entre délimiteurs « donnée non fiable » ; CV anonymisé au scoring.
2. OpenClaw (voir `docs/research/openclaw.md`) : délégation native, MCP streamable-http, Telegram allowlist.
3. Frontend : dashboard (SSE via fetch streaming, texte brut partout, file des validations), puis portail.
4. n8n : envoi au client uniquement sur `missions.proposal_sent` ; relances.
5. Multi-agents, deux LLM, robot, déploiement VPS (uvicorn `--proxy-headers`, `APP_ENV=production`), vidéo.

## Points en suspens
- Effacement RGPD d'un candidat : service en cascade (entretiens, candidatures, événements) à écrire.
- Missions : détecter les critères discriminatoires (âge, sexe, origine) avant scoring.
- Démarrage en production avec config refusée : la trace peut afficher l'URL de la base.
- Les sous-agents qui écrivent `\uXXXX` obtiennent parfois le caractère littéral : un test
  (`test_source_contains_no_literal_invisible_characters`) protège le backend.

## Questions ouvertes
- Fournisseur(s) de LLM et budget API.
- VPS : fournisseur et nom de domaine.
