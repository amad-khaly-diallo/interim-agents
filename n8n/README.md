# Workflows n8n

| # | Fichier | Déclencheur | Étapes | Sortie |
|---|---|---|---|---|
| 01 | `workflows/01-cv-received.json` | Webhook (portail candidat) | API → agent Recruteur → enregistrement | Score visible dans le dashboard |
| 02 | `workflows/02-daily-follow-up.json` | Tous les jours à 9 h | Candidatures sans réponse depuis 48 h → agent Suivi | Messages en attente de validation |

(À créer avec le skill `/n8n-workflow`.)
