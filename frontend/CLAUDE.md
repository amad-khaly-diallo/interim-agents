# frontend/ — dashboard web, portail candidat, borne d'accueil

## Stack
Vite + React + TypeScript (strict) + Tailwind + TanStack Query + React Router. Tests : vitest + Testing Library.

## Pages
| Route | Contenu |
|---|---|
| `/` | Vue d'ensemble : chiffres clés, activité récente des agents |
| `/candidates` | Pipeline kanban (new → screened → shortlisted → interview → placed), score + explication |
| `/missions` | Besoins clients et candidats proposés |
| `/agents` | Fil en direct (SSE) des actions de chaque agent, tokens, durée, erreurs |
| `/approvals` | Actions en attente : Valider / Refuser, avec le détail de ce que l'agent veut faire |
| `/portal` | Portail candidat public : dépôt de CV, puis réservation de créneau façon Doctolib |
| `/kiosk` | Borne d'accueil du robot : affiche et prononce les messages (Web Speech API) |

## Règles
- Un seul client API typé (`src/api/`) ; aucun `fetch` dispersé dans les composants.
- Données serveur via TanStack Query ; l'état local reste local.
- Temps réel : un hook `useEventStream()` (EventSource sur `/events/stream`) qui invalide les queries.
- Interface en français, sobre et lisible (c'est ce que verra le recruteur en premier).
- Chaque page gère : chargement, vide, erreur.
- Accessibilité : contrastes, labels, navigation clavier.

## Commandes
```bash
npm install
npm run dev      # http://localhost:5173
npm run test
npm run build
```
