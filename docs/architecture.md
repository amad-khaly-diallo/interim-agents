# Architecture

## Vue d'ensemble
```
                ┌──────────────────────────────────────────────┐
  Navigateur ──►│  FRONTEND  (React + TypeScript)              │
                │  • Dashboard recruteur  • Portail candidat   │
                │  • Borne d'accueil robot                     │
                └───────────────┬──────────────────────────────┘
                                │ REST + temps réel (SSE)
                ┌───────────────▼──────────────────────────────┐
                │  BACKEND  (FastAPI) + PostgreSQL             │
                │  = application métier de l'agence            │
                │  candidats · missions · clients · créneaux   │
                │  journal des actions · file de validations   │
                └──────▲─────────────────────────▲─────────────┘
                       │ REST (token de service)  │ webhooks
                ┌──────┴───────────┐      ┌──────┴──────┐
                │  SERVEUR MCP     │      │    n8n      │
                │  (outils métier) │      │  workflows  │
                └──────▲───────────┘      └──────┬──────┘
                       │ MCP (Streamable HTTP)   │ déclenche
                ┌──────┴─────────────────────────▼─────────────┐
                │  OPENCLAW                                    │
                │  Orchestrateur ─► Recruteur / Planificateur  │
                │                   / Suivi                    │
                └──────▲───────────────────────────────────────┘
                       │
                   Telegram (recruteur)          Robot : borne web → ROS2 → (MuJoCo)
```

## Principe de sécurité central
Agent → **outil MCP** → **API** → base. L'API :
- authentifie chaque appel MCP avec un token de service **par agent** (permet de savoir qui a fait quoi) ;
- écrit chaque appel dans `agent_actions` (agent, outil, entrée, sortie, durée, tokens si connus) ;
- transforme les actions sensibles en `approvals` en attente, exécutées seulement après validation humaine ;
- pousse les événements au dashboard en SSE (`GET /events/stream`).

## Modèle de données (première version)
| Table | Champs principaux |
|---|---|
| `clients` | id, name, sector (`airport` / `logistics` / `healthcare`), address, contact_name |
| `missions` | id, client_id, title, sector, start_date, end_date, positions, required_skills[], status |
| `candidates` | id, first_name, last_name, email, phone, city, skills[], certifications[], availability, cv_text, status |
| `applications` | id, candidate_id, mission_id, score (0–100), score_explanation, status, created_by (agent/humain) |
| `portal_accesses` | id, application_id, token_hash, expires_at, consent_at, consent_version |
| `slots` | id, starts_at, ends_at, recruiter, is_booked |
| `interviews` | id, application_id, slot_id, status, booked_via (`portal` / `agent`) |
| `agent_actions` | id, agent, tool, input_json, output_json, status, duration_ms, tokens, created_at |
| `approvals` | id, agent, action_type, payload_json, status (`pending` / `approved` / `rejected`), decided_by, decided_at |
| `robot_commands` | id, command (`greet` / `guide` / `announce` / `idle`), payload_json, text (composé par l'API), status (`pending` / `done` / `failed` / `expired` après 10 min), created_by, created_at, completed_at, approval_id. `greet` : par `interview_id` (entretien du jour à Paris, non annulé ; prénom lu en base, jamais stocké dans payload_json) — seul mode autorisé aux agents ; par `name` (2 mots, 25 car. max) réservé aux humains. **Conservation 24 h** : au-delà, les commandes terminées perdent payload_json (`{}`) et text (`[effacé]`), et les lignes `agent_actions` de l'outil `robot_command` leur contenu |

Statuts candidat : `new → screened → shortlisted → interview → placed / rejected`.

## Catalogue des outils MCP
Un serveur MCP par agent dans un seul process (`mcp-server/`) : `/<agent>/mcp`, chacun avec seulement
ses outils. Entrée : Bearer `MCP_TOKEN_<AGENT>` (le seul secret connu d'OpenClaw). Sortie vers l'API :
`AGENT_TOKEN_<AGENT>` + `X-Agent-Tool`. Réseaux Docker `data` / `api` / `agents` / `hooks` : OpenClaw ne joint que MCP et n8n (`hooks`).
Le texte écrit par un candidat est renvoyé dans `<untrusted_data field="...">` (échappé) ; les CV sont
pseudonymisés (ni nom, ni email, ni téléphone : « Candidat #id »).

| Outil | Route(s) API | Agent(s) | Sensible ? | État |
|---|---|---|---|---|
| `search_candidates(skill?, city?, status?, limit, offset)` | GET /candidates | Recruteur, Orchestrateur | non | fait |
| `get_candidate(candidate_id)` | GET /candidates/{id} | Recruteur, Orchestrateur, Suivi | non | fait |
| `score_application(candidate_id, mission_id, score, score_explanation)` | POST /applications, sinon GET + PATCH | Recruteur | non (note relue par un humain) | fait |
| `list_open_missions(sector?, limit, offset)` | GET /missions?status=open | Recruteur, Orchestrateur | non | fait |
| `list_clients(sector?, limit, offset)` | GET /clients | Orchestrateur | non | fait |
| `create_mission(...)` | POST /missions | Orchestrateur | non | fait |
| `list_free_slots(start, end, limit)` | GET /slots?free_only=true | Planificateur, Orchestrateur | non | fait |
| `book_interview(application_id, slot_id)` | POST /interviews → 202 | Planificateur | **oui → approval** | fait |
| `send_candidate_message(candidate_id, text)` | POST /candidates/{id}/messages → 202 | Suivi | **oui → approval** | fait |
| `propose_candidates_to_client(mission_id, candidate_ids)` | POST /missions/{id}/proposals → 202 | Orchestrateur | **oui → approval** | fait |
| `list_today_interviews()` | GET /slots?from&to (jour, Paris) + GET /interviews?status=scheduled + GET /applications/{id} | Orchestrateur | non (aucune identité renvoyée) | fait |
| `robot_command(command, interview_id?, destination?, text?)` | POST /robot/commands (201, announce → 202 ; greet par `name` → 403 pour un agent) | Orchestrateur | **announce seulement → approval** (greet/guide/idle directs, 20/h) | fait |

## Agents
| Agent | Rôle | Outils MCP | LLM |
|---|---|---|---|
| Orchestrateur | Comprend la demande, découpe, délègue, synthétise | lecture + `list_clients`, `create_mission`, `propose_candidates_to_client`, `robot_command`, `list_today_interviews` | puissant |
| Recruteur | Cherche et note les candidats, explique le score | `search_candidates`, `get_candidate`, `score_application`, `list_open_missions` | puissant (Ollama possible en local pour les CV) |
| Planificateur | Trouve et réserve des créneaux | `list_free_slots`, `book_interview` | léger |
| Suivi | Relances, dossiers, messages | `get_candidate`, `send_candidate_message` | léger |

> Délégation native OpenClaw (`sessions_spawn`, `subagents.allowAgents`). Config : `openclaw/config/openclaw.json` ;
> prompts : `openclaw/agents/*.md`, montés en lecture seule comme `AGENTS.md`.

## Workflows n8n (déterministes)
1. **CV reçu** (fait) : portail → API → webhook n8n (ids seulement) → hook OpenClaw `/hooks/cv-received` → Recruteur → MCP → API ;
   n8n relit la note dans l'API (compte `n8n` : une seule route GET) puis prévient le recruteur sur Telegram. Voir `n8n/README.md`.
2. **Relances quotidiennes** : chaque matin → candidatures sans réponse depuis 48 h → agent Suivi (avec validation).

## Démo cible (≈ 5 min) : voir `docs/demo-script.md`
