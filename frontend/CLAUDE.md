# frontend/ — dashboard web, portail candidat, borne d'accueil

## Stack

Vite + React + TypeScript (strict) + Tailwind + TanStack Query + React Router. Tests : vitest + Testing Library.

## Pages

| Route         | Contenu                                                                                  |
| ------------- | ---------------------------------------------------------------------------------------- |
| `/`           | Vue d'ensemble : chiffres clés, activité récente des agents                              |
| `/candidates` | Pipeline kanban (new → screened → shortlisted → interview → placed), score + explication |
| `/missions`   | Besoins clients et candidats proposés                                                    |
| `/agents`     | Fil en direct (SSE) des actions de chaque agent, tokens, durée, erreurs                  |
| `/approvals`  | Actions en attente : Valider / Refuser, avec le détail de ce que l'agent veut faire      |
| `/portal`     | Portail candidat public : dépôt de CV, puis réservation de créneau façon Doctolib        |
| `/kiosk`      | Borne d'accueil du robot : affiche et prononce les messages (Web Speech API)             |

`/approvals/:id`, `/candidates/:id` et `/missions/:id` ouvrent un élément précis.
**Pas encore faits** : `/portal` et `/kiosk`.

## Structure

```
src/api/         client.ts (openapi-fetch + auth + erreurs), schema.d.ts (généré), queries.ts (tous les hooks),
                 pagination.ts, errors.ts (messages français), sse.ts (parseur), event-stream.ts (connexion),
                 use-event-stream.ts (événement -> queries à invalider)
src/auth/        session.ts (JWT en sessionStorage), RequireAuth.tsx
src/lib/         labels.ts (libellés français), format.ts (dates Europe/Paris, durées)
src/components/  éléments partagés ; src/pages/ : un fichier par route ; src/test/ : outils de test
```

## Règles

- Un seul client API typé (`src/api/`) ; aucun `fetch` dans les composants (bloqué par ESLint).
- Types de l'API générés : après un changement du backend, `npm run gen:api` (API démarrée).
- Données serveur via TanStack Query ; l'état local reste local.
- Temps réel : `useEventStream()`, monté une seule fois (`AppLayout`), lit `/events/stream` avec `fetch()`
  (pas `EventSource` : il ne sait pas envoyer `Authorization`). Nouveau type d'événement = une ligne dans `INVALIDATIONS`.
- Le contenu de l'API (CV, messages, explications, titres) n'est pas fiable : texte React uniquement, ni HTML,
  ni markdown, ni lien. `dangerouslySetInnerHTML` est bloqué par ESLint ; CSP ajoutée au build.
- Listes : l'API plafonne à 200 et ne donne pas de total. `fetchCollection` lit 5 pages au plus ;
  afficher les nombres avec `formatCount` (« 1000+ » si incomplet).
- Interface en français, une seule couleur d'accent, `alert` réservé aux erreurs et alertes. Un statut = forme + texte.
- Chaque page gère : chargement, vide, erreur (`components/states.tsx`).
- Accessibilité : contrastes, labels, navigation clavier.

## Choix

- TypeScript 5.9 : `openapi-typescript` 7 n'accepte pas TypeScript 6 ou 7.
- Pas de `eslint-plugin-jsx-a11y` : pas encore compatible avec ESLint 10.
- Polices embarquées dans le build (Fontsource), aucune ressource externe.
- Port 5173 imposé (`strictPort`) : c'est la seule origine autorisée par le CORS de l'API.
- HTTP/1.1 : 6 connexions par hôte, et chaque onglet garde un flux ouvert. Au-delà de 5 onglets, l'API
  semble bloquée ; HTTP/2 (Caddy sur le VPS) lève la limite.

## Commandes

```bash
npm install
npm run dev      # http://localhost:5173 ; VITE_API_BASE_URL (défaut http://localhost:8000)
npm run lint     # ESLint + Prettier
npm run test
npm run build    # vérification des types puis dist/
npm run gen:api
```
