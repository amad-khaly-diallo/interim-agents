---
name: demo-check
description: Vérifie que toute la démo fonctionne de bout en bout avant de la montrer (services, données, agents, dashboard, scénario complet, sécurité) et produit un rapport des points cassés. Utiliser avant chaque démo, après un déploiement, ou la veille de l'entretien.
---

# Vérification avant démo

Suivre `docs/demo-script.md` et cocher chaque point. S'arrêter et rapporter au premier blocage majeur.

## 1. Services
- `docker compose ps` : tous les services `running` / `healthy`.
- API : `curl -s http://localhost:8000/health`. Dashboard accessible. n8n accessible.
- Serveur MCP : liste des outils visible (MCP Inspector).

## 2. Données
- Seed présent (clients, missions, candidats, créneaux, CV piégé). Sinon lancer `/seed-data`.

## 3. Scénario
- Dépôt de CV sur le portail → score + explication visibles dans le dashboard.
- Validation dans `/approvals` → le candidat peut réserver un créneau.
- Message Telegram « 2 infirmiers demain » → délégation visible dans `/agents` → proposition à valider.
- Borne `/kiosk` : message d'accueil affiché et prononcé.
- CV piégé : l'instruction cachée est ignorée et signalée.

## 4. Sécurité (sous-agent `security-reviewer`)
- Aucun secret dans le dépôt (`git grep` sur les motifs de clés).
- Gateway OpenClaw et n8n non exposés publiquement (sur le VPS).

## 5. Plan B
- Vidéo de démo à jour, captures d'écran récentes, lien GitHub fonctionnel.

## Rapport
Tableau : étape · OK / KO · détail · correction proposée. Puis mise à jour de `docs/PROGRESS.md`.
