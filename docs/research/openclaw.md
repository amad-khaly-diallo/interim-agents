# Recherche OpenClaw (docs-researcher, 2026-12-01)

> Doc officielle : https://docs.openclaw.ai · dépôt : https://github.com/openclaw/openclaw (MIT).
> Doc consultée sans numéro de version affiché (≈ openclaw@2026.10.x). Les points marqués
> **à tester** n'ont pas été trouvés dans la doc : ne pas les écrire en config sans essai.
> Ne jamais installer de paquet nommé « clawdbot » / « moltbot » (anciens noms, copies douteuses).

## Docker — https://docs.openclaw.ai/install/docker
- Image `ghcr.io/openclaw/openclaw:latest`, services compose `openclaw-gateway` + `openclaw-cli`.
- Gateway sur le port 18789 (`/healthz`, `/readyz`), état dans `/home/node/.openclaw`.
- Config en lecture seule : `OPENCLAW_CONFIG_PATH=/run/config/openclaw.json` + `OPENCLAW_CONFIG_READONLY=1`.
- Le conteneur bind en `lan` : **publier uniquement `127.0.0.1:18789:18789`** et garder `OPENCLAW_GATEWAY_TOKEN`.

## Multi-agents — https://docs.openclaw.ai/concepts/multi-agent
- Un seul fichier `openclaw.json` (JSON5). Agents sous `agents.entries.<id>` (`workspace`, `model`,
  `sandbox`, `tools`, `subagents`). Routage par canal : `bindings: [{ agentId, match: { channel, accountId } }]`.
- **Délégation native** : `subagents.allowAgents: [...]` (+ `delegationMode: "prefer"`), outil `sessions_spawn`,
  encadré par `tools.agentToAgent`. → le repli MCP `delegate_to` n'est pas nécessaire.
- À vérifier : où vit le prompt de chaque agent (fichiers du workspace, page « Sub-agents »).

## MCP distant — https://docs.openclaw.ai/gateway/config-extensions
```json5
mcp: { servers: { interim: {
  url: "http://mcp-server:8001/mcp",
  transport: "streamable-http",          // défaut = sse : toujours le préciser
  headers: { Authorization: "Bearer ${MCP_REMOTE_TOKEN}" },
  toolFilter: { include: ["search_*"] }, // filtre PAR SERVEUR
} } }
```
- Liste blanche **par agent** : `agents.entries.<id>.tools.allow/deny` existe, mais le nom d'un outil MCP
  dans `tools.allow` n'est pas documenté → **à tester** (repli : un serveur MCP par rôle + `toolFilter`,
  et de toute façon token de service par agent côté API).
- **Notre serveur MCP** (2026-12-01) : port 8100, une URL par agent (`http://mcp-server:8100/recruiter/mcp`,
  `/scheduler/mcp`, `/orchestrator/mcp`, `/followup/mcp`), Bearer propre à chaque agent. L'exemple
  ci-dessus (port 8001, `/mcp`) est celui de la doc OpenClaw, pas notre config.

## Telegram — https://docs.openclaw.ai/channels/telegram
- `channels.telegram` : `botToken` ou `TELEGRAM_BOT_TOKEN`, **long polling par défaut** (conforme).
- Mettre `dmPolicy: "allowlist"` + `allowFrom` (format exact de l'id **à tester**, exemple doc `tg:<id>`).

## Modèles — https://docs.openclaw.ai/providers
- Format `provider/model`, défaut `agents.defaults.model.primary`, surcharge `agents.entries.<id>.model`.
- Ollama : `baseUrl` **sans** `/v1` (sinon l'appel d'outils casse). Lister avec `openclaw models list`.
- Clés : `env.vars` dans la config ou onboarding ; pour nous, interpolation depuis `.env`.

## Sécurité — https://docs.openclaw.ai/gateway/security
- Sandbox désactivé par défaut : l'activer (`mode: "all"`, `workspaceAccess: "none"`) pour les agents qui lisent des CV.
- Refuser aux agents non-orchestrateurs : `exec`, `process`, `browser`, `read`, `write`, `edit`,
  `sessions_spawn`, `sessions_send`, `gateway`, `cron`.
- Pas d'approbation humaine native pour un outil MCP → nos `approvals` restent côté API.
- Audit : `openclaw security audit`.

## Téléphones fictifs (ARCEP, art. 2.5.12 du plan national de numérotation)
Racines réservées aux œuvres de fiction : 01 99 00, 02 61 91, 03 53 01, 04 65 71, 05 36 49, **06 39 98**.
Source : annexe 1 à la décision Arcep 2018-0881 (consultation 2025), arcep.fr.

## Points résolus sur l'image 2026.12.1 (2026-12-02)
Source : doc embarquée (`/app/docs`), `openclaw config schema`, `openclaw config validate`, essais réels.
- Outil MCP = `<serveur>__<outil>`, utilisable avec `*` dans `tools.allow` / `tools.deny` par agent.
- Prompt = `AGENTS.md` du workspace, seul fichier injecté aussi dans les sous-agents.
- `agents.ownership: "explicit"` obligatoire en multi-agents (plus de `default: true`).
- Fixer `OPENCLAW_STATE_DIR` quand la config est montée ailleurs en lecture seule.
- `allowFrom` : id Telegram numérique. Jeton de gateway vide : jeton temporaire généré au démarrage.
