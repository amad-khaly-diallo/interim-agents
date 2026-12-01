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
- 2026-12-01 : auth (token Bearer par agent, login dashboard JWT, limiteur 5 échecs/15 min, secrets ≥ 32
  caractères), liste blanche de routes par agent (`app/permissions.py`), journal `agent_actions` (middleware
  ASGI, secrets masqués, GET réduits à id/count), `approvals` (book_interview, send_candidate_message,
  propose_candidates_to_client, accept_application, reject_application → 202 puis validation humaine),
  résumés générés côté serveur, effacement RGPD en cascade (`services/erasure.py`), SSE `/events/stream`
  authentifié (fermé à l'expiration du JWT, 20 abonnés max). 600 tests.
- 2026-12-01 : serveur MCP (`mcp-server/`, SDK officiel `mcp` 2.3, `MCPServer`, Streamable HTTP, port 8100).
  Un serveur par agent (`/recruiter|scheduler|orchestrator|followup/mcp`), auth Bearer = token de l'agent
  du chemin (refus par défaut sauf `/health`, WebSocket refusés, anti DNS rebinding). Outils :
  `search_candidates` (minimisé), `get_candidate` (pseudonymisé : ni nom, ni contacts, ni âge, NIR, adresse),
  `list_open_missions`, `score_application`, `list_free_slots`, `book_interview` (202 → approval, jamais
  « réservé »). Texte de tiers dans `<untrusted_data>` (NFKC, invisibles retirés, échappé). En-têtes
  `Authorization` + `X-Agent-Tool` vers l'API. 104 tests (API simulée respx, alignement avec
  `permissions.py`). Relu par security-reviewer. Recherche SDK : `docs/research/mcp-python-sdk.md`.

## En cours
- (rien)

## Prochaines étapes
1. OpenClaw (voir `docs/research/openclaw.md`) : délégation native, MCP streamable-http vers
   `http://mcp-server:8100/<agent>/mcp`, Telegram allowlist. **Avant de brancher** : tokens entrants MCP
   distincts (`MCP_TOKEN_<AGENT>`, nouveaux secrets à créer par l'utilisateur) pour que les `AGENT_TOKEN_*`
   ne quittent pas le conteneur mcp-server ; refuser `exec`/`process` (ou sandbox) à l'orchestrateur,
   qui lit des CV. Service `mcp-server` dans docker-compose (port non publié, `MCP_ALLOWED_HOSTS=mcp-server:*`).
2. Outils MCP restants : `create_mission`, `send_candidate_message`, `propose_candidates_to_client`, `robot_command`.
3. Frontend : dashboard (SSE via fetch streaming, texte brut partout, file des validations), puis portail.
4. n8n : envoi au client uniquement sur `missions.proposal_sent` ; relances.
5. Multi-agents, deux LLM, robot, déploiement VPS (uvicorn `--proxy-headers`, `APP_ENV=production`), vidéo.

## Points en suspens
- MCP : refus côté MCP (validation, 401) seulement dans les logs serveur, pas dans `agent_actions` ;
  pas de limite de débit ; pseudonymisation par regex « au mieux ».
- Missions : détecter les critères discriminatoires (âge, sexe, origine) avant scoring.
- Démarrage en production avec config refusée : la trace peut afficher l'URL de la base.
- Les sous-agents qui écrivent `\uXXXX` obtiennent parfois le caractère littéral : un test
  (`test_source_contains_no_literal_invisible_characters`) protège le backend.

## Questions ouvertes
- Fournisseur(s) de LLM et budget API.
- VPS : fournisseur et nom de domaine.
