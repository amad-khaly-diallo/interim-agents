# Progression — mémoire du projet

> Mettre à jour à la fin de chaque session de travail : ce qui est fait, ce qui est en cours,
> la prochaine étape. Rester court. Le hook de démarrage de session affiche la section
> « Prochaines étapes ».

## Fait
- 2026-12-01 : création du projet, environnement de dev agentique (règles, hooks, permissions,
  sous-agents, skills, mémoire), squelette des dossiers, docker-compose (postgres + n8n).

## En cours
- (rien)

## Prochaines étapes
1. Installer `uv` sur la machine (voir README) si ce n'est pas fait.
2. Backend : initialiser le projet FastAPI (uv), connexion Postgres, Alembic, premier modèle `candidates` + tests.
3. Seed de données fictives (`/seed-data`).
4. Ressources `clients`, `missions`, `applications`, `slots`, `interviews`.
5. Journal `agent_actions` + `approvals` + flux SSE.
6. Serveur MCP : premiers outils (`search_candidates`, `get_candidate`, `list_open_missions`).
7. OpenClaw : vérifier la doc, installer en Docker, brancher le MCP et Telegram, agent Recruteur.
8. Frontend : dashboard (vue d'ensemble, candidats, agents en direct, validations), puis portail candidat.
9. Multi-agents, n8n, deux LLM.
10. Robot (niveau 1 puis 2), sécurité (CV piégé), déploiement VPS, vidéo, README final.

## Questions ouvertes
- Fournisseur(s) de LLM et budget API.
- VPS : fournisseur et nom de domaine.
