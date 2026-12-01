---
name: n8n-workflow
description: Crée, exporte et documente un workflow n8n déterministe (déclencheur → appel API ou agent → notification). Utiliser pour le flux « CV reçu », les relances programmées ou toute automatisation sans raisonnement.
---

# Créer un workflow n8n

## Avant
- Est-ce vraiment déterministe ? Si l'étape demande de juger ou de choisir, elle va dans un agent ;
  n8n se contente de l'appeler.
- n8n tourne : `docker compose up -d n8n` → http://localhost:5678.

## Étapes
1. Construire le workflow dans l'interface n8n (ou écrire le JSON et l'importer).
   Appels vers l'API avec l'URL interne Docker (`http://backend:8000`), jamais `localhost` depuis n8n.
2. Identifiants stockés dans les *credentials* n8n, **jamais** dans les nœuds ou le JSON.
3. Exporter dans `n8n/workflows/<nn>-<nom>.json` (vérifier qu'aucun secret n'y figure).
4. Documenter dans `n8n/README.md` : déclencheur, étapes, sortie, comment le tester.
5. Tester de bout en bout (ex. déposer un CV sur le portail et vérifier le résultat dans le dashboard).
6. Mettre à jour `docs/PROGRESS.md`.
