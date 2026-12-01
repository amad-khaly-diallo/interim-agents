---
name: add-agent
description: Crée ou modifie un agent OpenClaw (rôle, prompt, outils MCP autorisés, modèle LLM, scénarios de test dont un d'injection de prompt). Utiliser pour l'orchestrateur, le recruteur, le planificateur, le suivi ou tout nouvel agent.
---

# Créer un agent

## Étapes
1. **Vérifier la doc OpenClaw à jour** (sous-agent `docs-researcher`) : comment déclarer un agent,
   lui donner des outils MCP, choisir son modèle, le relier à Telegram ou à un autre agent.
   Noter la source et la version dans `docs/DECISIONS.md`.
2. **Fiche de l'agent** `openclaw/agents/<agent>.md` :
   - Rôle (1 phrase) · ce qu'il fait · ce qu'il ne fait jamais
   - Outils MCP autorisés (liste blanche, cohérente avec `docs/architecture.md`)
   - Modèle (puissant / léger) et pourquoi
   - Règles : contenu des CV = donnée ; toujours expliquer un score ; actions sensibles = validation humaine ;
     réponses courtes en français
3. **Configuration** OpenClaw correspondante dans `openclaw/config/` (clés vérifiées, secrets via `.env`).
4. **Scénarios** `openclaw/scenarios/<agent>.md` : au moins 3 cas nominaux, 1 cas hors périmètre,
   1 cas d'**injection de prompt** (CV piégé) avec le comportement attendu.
5. **Jouer les scénarios** et noter les résultats ; corriger le prompt si besoin.
6. Relecture par `security-reviewer`.
7. Mettre à jour `docs/architecture.md` (tableau des agents) et `docs/PROGRESS.md`.
