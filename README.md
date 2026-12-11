# Interim Agents

Une agence d'intérim pilotée par des agents IA : une application métier, un serveur MCP,
des agents OpenClaw qui collaborent (orchestrateur, recruteur, planificateur, suivi),
des automatisations n8n, un tableau de bord de supervision avec validation humaine,
et un robot d'accueil.

> Données 100 % fictives. Projet de démonstration.

## Le projet en vidéo (1 min 12)

[![Aperçu : le candidat postule, l'agent Recruteur note et explique](docs/media/demo-preview.gif)](docs/media/interim-agents-demo.mp4)

**[▶ Voir la vidéo complète](docs/media/interim-agents-demo.mp4)** : architecture, candidature notée par l'IA,
journal des actions, validation humaine, demande client sur Telegram, CV piégé neutralisé.
Mise en scène animée du fonctionnement (données fictives), pas un enregistrement d'écran.

## Le projet en 3 schémas

### 1. Qui fait quoi ?
![Vue d'ensemble : candidat, recruteur, portail, tableau de bord, application, n8n, serveur MCP et équipe d'agents OpenClaw](docs/media/schema-qui-fait-quoi.png)

### 2. Le parcours d'une candidature
![Les 8 étapes d'une candidature, du dépôt sur le portail jusqu'à la proposition au client, avec les validations humaines](docs/media/schema-parcours-candidature.png)

### 3. Les garde-fous
![Pourquoi on peut faire confiance aux IA : validation humaine, journal, moindre privilège, anti-injection, accès à la base via l'API, vie privée](docs/media/schema-garde-fous.png)

## Architecture
Détail technique (modèle de données, outils MCP, agents) : [docs/architecture.md](docs/architecture.md).

## Prérequis
- Docker et Docker Compose
- Node.js 20+
- Python 3.12+ et [uv](https://docs.astral.sh/uv/) :
  ```bash
  pipx install uv
  ```
  (ou la méthode d'installation de la documentation officielle d'uv)

## Démarrage (dev)
```bash
cp .env.example .env      # puis remplir les valeurs
docker compose up -d postgres n8n
```
La suite (backend, MCP, agents, dashboard) est ajoutée au fil du développement : voir
[docs/PROGRESS.md](docs/PROGRESS.md).

## Développer avec Claude Code
Le dossier `.claude/` contient l'environnement de développement agentique :

| Élément | Rôle |
|---|---|
| `CLAUDE.md` (racine + un par module) | Règles du projet, conventions, architecture |
| `.claude/settings.json` | Permissions (autorisé / à confirmer / interdit) et hooks |
| `.claude/hooks/` | Garde-fous (secrets, commandes dangereuses), formatage auto, état du projet au démarrage |
| `.claude/agents/` | Sous-agents spécialisés : backend, MCP, agents IA, frontend, robot, sécurité, recherche doc |
| `.claude/skills/` | Procédures réutilisables : `/orchestrate` (mode autonome), `/add-api-resource`, `/add-mcp-tool`, `/add-agent`, `/n8n-workflow`, `/seed-data`, `/demo-check` |
| `docs/PROGRESS.md`, `docs/DECISIONS.md` | Mémoire du projet entre les sessions |
