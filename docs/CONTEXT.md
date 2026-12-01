# Contexte du projet

## Pourquoi ce projet existe
Projet de démonstration pour un entretien le **18 décembre 2026** chez **I-INTERIM**
(agence d'intérim, Paris 11e – Nation), poste **Développeur IA – OpenClaw et agents autonomes** (CDI).

La candidature a été présélectionnée par **leur agent IA**, puis le rendez-vous a été pris via un
lien de réservation automatique. **Aucun humain n'a encore vu le profil** : l'entretien est le
premier contact humain. Le projet doit prouver concrètement qu'on sait faire le travail.

Accroche prévue : « Je suis passé par votre recrutement automatisé ; je me suis demandé comment
je l'aurais construit. Je vous le montre. »

## Ce que demande l'offre → ce que couvre le projet
| Offre | Projet |
|---|---|
| Agents IA avec OpenClaw | Agents OpenClaw sur Telegram |
| Architecture multi-agents | Orchestrateur + Recruteur + Planificateur + Suivi |
| Connexion aux applis métiers via API et MCP | App métier FastAPI + serveur MCP |
| OpenClaw + n8n + plusieurs LLM | Workflows n8n qui déclenchent les agents ; LLM puissant + LLM léger (+ Ollama en local) |
| Automatisations et supervision | Dashboard web : actions en direct, coûts, validation humaine |
| Intégration robots Unitree | Couche de commandes du robot d'accueil (borne web → ROS2 → simulation) |
| Python, JS/TS, REST, Linux, Docker | Tout le projet, `docker compose` |
| n8n, MCP, ROS2 appréciés | Les trois sont présents |

## Ce qu'on sait de l'entreprise
- SARL créée en 2017, gérant Samy Hammami. Secteurs : aéroportuaire, transport/logistique, médical.
- CA 10,7 M€ (2024) → 798 k€ (2025), effectif ≈ 3 : l'entreprise se réinvente autour de l'IA.
- Ils recrutent en parallèle consultant, commercial, coordinateur : tous « pilotent des agents IA ».
- Un technicien travaille déjà sur un **Unitree G1** (accueil, service).

## Points de vigilance à aborder en entretien
- Salaire incohérent dans l'annonce (35–45 k€ vs 40–45 k€) → viser 40 k€ minimum.
- 40 h/semaine : demander le traitement des heures au-delà de 35 h.
- Qui encadre techniquement ? Sécurité d'OpenClaw, RGPD, AI Act (tri de CV = système « à haut risque »).
