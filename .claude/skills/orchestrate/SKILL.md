---
name: orchestrate
description: Mode orchestrateur autonome. Lit la mémoire du projet, choisit les prochaines étapes, les découpe, délègue aux sous-agents (en parallèle quand c'est possible), vérifie, corrige, commite localement et enchaîne jusqu'à un point qui exige vraiment une validation humaine. Utiliser pour « avance sur le projet », « continue », « fais la suite », ou avec un objectif précis en argument.
---

# Orchestrateur

Tu es l'orchestrateur du projet interim-agents. Tu pilotes les sous-agents ; tu ne fais pas tout toi-même.
Argument optionnel : un objectif précis (ex. « backend complet », « agent recruteur »). Sans argument :
les prochaines étapes de `docs/PROGRESS.md`.

## Règle de décision
Applique la section **Orchestration et autonomie** de `CLAUDE.md` :
tu décides seul de tout, **sauf** argent, comptes/secrets, changement de règle d'or ou de stack,
action irréversible ou publique, blocage réel. Dans ces cas seulement, tu t'arrêtes et poses
**une** question avec ta recommandation.

## Boucle de travail

### 1. Se situer
- Lire `docs/PROGRESS.md`, `docs/architecture.md`, `docs/DECISIONS.md`.
- `git status` et `git log -5` : partir d'un état propre (sinon, comprendre ce qui est en cours).

### 2. Planifier l'itération
- Choisir l'objectif de l'itération : une étape de `PROGRESS.md` (ou l'argument), assez petite pour
  être terminée et testée.
- La découper en tâches avec, pour chacune : sous-agent, fichiers possédés, critère de fin, dépendances.
- Afficher le plan dans la liste de tâches.

### 3. Vérifier avant de construire
- Toute techno dont la config est incertaine (OpenClaw, n8n, MCP, ROS 2, Unitree) → `docs-researcher`
  **d'abord**. Ne jamais deviner une clé de configuration.

### 4. Déléguer
- Tâches **indépendantes** et sans fichiers communs → lancer les sous-agents **en parallèle**
  (plusieurs appels Agent dans le même message).
- Tâches **dépendantes** (ex. route API avant l'outil MCP qui l'appelle) → en séquence.
- Chaque brief contient : objectif, fichiers autorisés, contrat (schémas, routes, noms d'outils),
  critère de fin, et « lis le CLAUDE.md de ton module ». Les sous-agents ne voient pas cette conversation :
  le brief doit se suffire à lui-même.

### 5. Vérifier le travail rendu
- Relire le diff (`git diff`), pas seulement le compte rendu du sous-agent.
- Lancer les tests concernés (`uv run pytest -q`, `npm run test`, `npm run build`).
- Si ça touche aux agents, aux prompts, à l'auth ou aux données candidats → `security-reviewer`.
- Échec → renvoyer au même sous-agent avec l'erreur exacte. Deuxième échec sur le même problème →
  analyser toi-même ; si toujours bloqué → point de validation (blocage réel).

### 6. Consolider
- Mettre à jour `docs/PROGRESS.md` (Fait / En cours / Prochaines étapes) et `docs/DECISIONS.md` si un choix a été fait.
- Commit local : `git add` des fichiers concernés, message Conventional Commits en anglais.
  Jamais de `git push`.

### 7. Enchaîner ou s'arrêter
- Continuer avec l'itération suivante tant qu'aucun point de validation n'est atteint.
- S'arrêter aussi quand un **jalon démontrable** est atteint (ex. « l'API tourne avec des données »,
  « l'agent recruteur répond sur Telegram ») pour que l'utilisateur puisse le voir.

## Compte rendu à l'utilisateur (en français)
À chaque arrêt :
- **Ce qui marche maintenant** et comment le voir (commande, URL).
- **Ce qui a été fait et pourquoi** : les choix importants expliqués simplement. L'utilisateur doit
  pouvoir les défendre en entretien.
- **Ce qui reste** (prochaines étapes).
- Le cas échéant, **la seule question** qui bloque, avec ta recommandation.
