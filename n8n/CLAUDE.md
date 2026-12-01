# n8n/ — workflows déterministes

- n8n tourne dans Docker (`docker compose up -d n8n`, http://localhost:5678).
- Les workflows sont **exportés en JSON** dans `n8n/workflows/` pour être versionnés
  (`<nn>-<nom>.json`, ex. `01-cv-received.json`).
- n8n ne contient **aucune logique de décision** : il déclenche, transporte et notifie.
  Le raisonnement reste dans les agents.
- Les identifiants (credentials) restent dans n8n, jamais dans les JSON exportés.
- Chaque workflow est décrit dans `n8n/README.md` : déclencheur, étapes, sortie.
