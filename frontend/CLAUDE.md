# frontend/ — dashboard web, portail candidat, borne d'accueil

## Stack

Vite + React + TypeScript (strict) + Tailwind + TanStack Query + React Router. Tests : vitest + Testing Library.

## Pages

| Route           | Contenu                                                                                       |
| --------------- | --------------------------------------------------------------------------------------------- |
| `/`             | Vue d'ensemble : chiffres clés, activité récente des agents                                   |
| `/candidates`   | Pipeline kanban (new → screened → shortlisted → interview → placed), score + explication      |
| `/missions`     | Besoins clients et candidats proposés                                                         |
| `/agents`       | Fil en direct (SSE) des actions de chaque agent, tokens, durée, erreurs                       |
| `/approvals`    | Actions en attente : Valider / Refuser, avec le détail de ce que l'agent veut faire           |
| `/robot`        | Pilotage de la borne (« Borne ») : accueillir, guider, annoncer, repos ; dernières commandes  |
| `/portal`       | Portail candidat public : missions ouvertes, puis candidature (`?mission=<id>`)               |
| `/portal/suivi` | Suivi par lien personnel (`#<token>`) et réservation de créneau façon Doctolib                |
| `/kiosk`        | Borne d'accueil plein écran (`#<jeton>`) : affiche et prononce les commandes (Web Speech API) |

`/approvals/:id`, `/candidates/:id` et `/missions/:id` ouvrent un élément précis.

## Structure

```
src/App.tsx      trois bundles séparés (lazy) : DashboardApp.tsx, portal/PortalApp.tsx, kiosk/KioskApp.tsx
src/api/         http.ts (transport commun), client.ts + queries.ts (dashboard),
                 portal-client.ts + portal-queries.ts (portail public),
                 kiosk-client.ts + kiosk-stream.ts (borne), schema.d.ts (généré),
                 pagination.ts, errors.ts (messages français), sse.ts (parseur),
                 sse-stream.ts (boucle de reconnexion, sans identifiants), event-stream.ts (flux du dashboard),
                 use-event-stream.ts (événement -> queries à invalider)
src/auth/        session.ts (JWT en sessionStorage), RequireAuth.tsx
src/portal/      portail public : session du token, pages, formulaire, choix du créneau
src/kiosk/       borne : session du jeton, kiosk-controller.ts (file d'attente, hors React),
                 speech.ts (synthèse vocale), RobotFace.tsx (visage SVG animé en CSS)
src/lib/         labels.ts (libellés français), format.ts (dates Europe/Paris, durées)
src/components/  éléments partagés ; src/pages/ : un fichier par route ; src/test/ : outils de test
```

## Règles

- API typée dans `src/api/` uniquement ; aucun `fetch` dans les composants (bloqué par ESLint).
- Trois clients, trois sessions : le dashboard envoie `Authorization`, le portail `X-Portal-Token`, la borne
  `X-Kiosk-Token`, jamais un autre. Imports croisés bloqués par ESLint, chemins croisés bloqués par les types.
- Token candidat : lu dans le fragment de l'URL puis effacé de l'URL, gardé en mémoire + sessionStorage
  (`interim.portal.token`). Jamais dans une query string, une clé de cache ou un log.
- Jeton de la borne : même modèle (`/kiosk#<jeton>`, clé `interim.kiosk.token`) ; 401 = « Borne non configurée ».
- Borne : flux `/kiosk/stream` ouvert d'abord, PUIS relecture de `GET /kiosk/commands` (pas de rejeu côté API),
  dédoublonnage par id, de même après `stream.reconnect` (l'API ferme le flux au bout d'1 h) ;
  une commande à la fois, `done` après la parole (ou `failed`), 409 ignoré ; texte effacé après ~15 s. Pas de cache TanStack Query : c'est une file consommée, pas des données à garder.
- `/robot` : accueil par prénom (2 mots, 25 caractères) ou par entretien du jour (le serveur lit le prénom) ;
  mêmes règles de caractères que l'API vérifiées avant l'envoi. Purge à 24 h : texte « [effacé] ».
- Textes du suivi : neutres, ils doivent rester vrais quelle que soit la décision interne
  (`received` et `closed` peuvent cacher un refus). Pas de SSE sur le portail : relecture au retour sur l'onglet.
- Action sensible = deux temps avec `ConfirmPanel` ; réponse perdue = « Résultat inconnu », jamais un succès ni un échec.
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
- Borne : synthèse vocale native (`speechSynthesis`), voix `fr-FR` si présente ; bouton « Démarrer la borne »
  car les navigateurs exigent un geste avant de parler. Animation en CSS seul, coupée par `prefers-reduced-motion`.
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
