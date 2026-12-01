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

## En cours
- (rien)

## Prochaines étapes
1. Ressources `clients`, `missions`, `applications`, `slots`, `interviews` + compléter le seed.
2. Auth (tokens par agent + login dashboard), journal `agent_actions`, `approvals`, flux SSE
   `GET /events/stream` authentifié.
3. Serveur MCP : premiers outils (`search_candidates`, `get_candidate`, `list_open_missions`).
   Ne jamais exposer le PATCH générique aux agents : transitions de statut dédiées, `interview`/`placed`
   via approval ; champs candidats rendus entre délimiteurs « donnée non fiable » ; CV anonymisé au scoring.
4. OpenClaw : vérifier la doc, installer en Docker, brancher le MCP et Telegram, agent Recruteur.
5. Frontend : dashboard (vue d'ensemble, candidats, agents en direct, validations), puis portail candidat.
6. Multi-agents, n8n, deux LLM.
7. Robot (niveau 1 puis 2), sécurité (CV piégés), déploiement VPS, vidéo, README final.

## Points en suspens (sécurité)
- Téléphones du seed en `06 00 00 xx xx` : vérifier sur arcep.fr la plage réservée à la fiction.
- Au démarrage en production avec une config refusée, la trace pydantic peut afficher l'URL de la base :
  intercepter l'erreur avant le déploiement.

## Questions ouvertes
- Fournisseur(s) de LLM et budget API.
- VPS : fournisseur et nom de domaine.
