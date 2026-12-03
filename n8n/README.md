# Workflows n8n

| # | Fichier | Déclencheur | Étapes | Sortie |
|---|---|---|---|---|
| 01 | `workflows/01-cv-received.json` | Candidature déposée sur le portail (webhook) | hook OpenClaw → agent Recruteur → relecture de la note dans l'API | Note dans le dashboard, message Telegram au recruteur |
| 02 | `workflows/02-daily-follow-up.json` (à créer) | Tous les jours à 9 h | Candidatures sans réponse depuis 48 h → agent Suivi | Messages en attente de validation |

## 01 - CV reçu
1. L'API enregistre la candidature, répond au candidat, puis envoie à n8n **trois identifiants** (jamais le CV).
2. n8n appelle `http://openclaw:18080/hooks/cv-received`. Caddy (`openclaw-hooks`) ne laisse passer que cette route ;
   la consigne est construite par `openclaw/config/hooks/transforms/cv-received.mjs`, pas par n8n.
3. Toutes les 45 s (7 lectures au plus), n8n relit la candidature dans l'API. Il ne croit pas l'agent : il vérifie la note.
4. Telegram : « note proposée », « évaluation non aboutie » ou « limite quotidienne atteinte » (30 par 24 h).

Aucune décision n'est prise. Un agent ne peut pas remplacer une note existante (409).

### Installer
Dans `.env` : `N8N_WEBHOOK_TOKEN`, `OPENCLAW_HOOKS_TOKEN`, `AGENT_TOKEN_N8N` (tous différents) et une vraie
`N8N_ENCRYPTION_KEY` (32 caractères min.). Puis :
```bash
docker compose up -d --build
docker compose run --rm n8n-setup
docker compose restart n8n
```
n8n doit avoir démarré une fois avant `n8n-setup` (sinon « No active encryption key found »).
Ouvrir ensuite http://localhost:5678 et créer le compte propriétaire avec un mot de passe fort.

### Tester
Déposer une candidature fictive sur `/portal` : note dans le dashboard et message Telegram en 1 à 2 minutes.

### Modifier
Réimporter **écrase** la version de l'interface : exporter d'abord, remettre `__TELEGRAM_CHAT_ID__` à la place de
l'identifiant Telegram, puis vérifier qu'aucun secret n'est dans le JSON. Aucune exécution n'est conservée (RGPD) ;
pour déboguer, activer « Save failed executions » temporairement.
