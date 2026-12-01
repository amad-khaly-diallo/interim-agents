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
| `slots` | id, starts_at, ends_at, recruiter, is_booked |
| `interviews` | id, application_id, slot_id, status, booked_via (`portal` / `agent`) |
| `agent_actions` | id, agent, tool, input_json, output_json, status, duration_ms, tokens, created_at |
| `approvals` | id, agent, action_type, payload_json, status (`pending` / `approved` / `rejected`), decided_by, decided_at |
| `robot_commands` | id, command (`greet` / `announce` / `guide`), payload_json, status, created_at |

Statuts candidat : `new → screened → shortlisted → interview → placed / rejected`.

## Catalogue des outils MCP (cible)
| Outil | Agent(s) | Sensible ? |
|---|---|---|
| `search_candidates(skills, city, available_on)` | Recruteur, Orchestrateur | non |
| `get_candidate(id)` | Recruteur, Suivi | non |
| `score_application(candidate_id, mission_id)` | Recruteur | non |
| `list_open_missions(sector?)` | tous | non |
| `create_mission(...)` | Orchestrateur | non |
| `list_free_slots(from, to)` | Planificateur | non |
| `book_interview(application_id, slot_id)` | Planificateur | **oui → approval** |
| `send_candidate_message(candidate_id, text)` | Suivi | **oui → approval** |
| `propose_candidates_to_client(mission_id, ids)` | Orchestrateur | **oui → approval** |
| `robot_command(command, payload)` | Orchestrateur | non |

## Agents
| Agent | Rôle | Outils MCP | LLM |
|---|---|---|---|
| Orchestrateur | Comprend la demande, découpe, délègue, synthétise | lecture + `create_mission`, `propose_candidates_to_client`, `robot_command` | puissant |
| Recruteur | Cherche et note les candidats, explique le score | `search_candidates`, `get_candidate`, `score_application`, `list_open_missions` | puissant (Ollama possible en local pour les CV) |
| Planificateur | Trouve et réserve des créneaux | `list_free_slots`, `book_interview` | léger |
| Suivi | Relances, dossiers, messages | `get_candidate`, `send_candidate_message` | léger |

> À vérifier dans la doc OpenClaw au démarrage de cette partie : façon native de déclarer plusieurs
> agents et de déléguer. Repli si besoin : l'orchestrateur délègue via un outil MCP `delegate_to`.

## Workflows n8n (déterministes)
1. **CV reçu** : formulaire du portail → webhook n8n → appel de l'agent Recruteur → résultat stocké → notification.
2. **Relances quotidiennes** : chaque matin → candidatures sans réponse depuis 48 h → agent Suivi (avec validation).

## Démo cible (≈ 5 min) : voir `docs/demo-script.md`
