# robot/ — robot d'accueil (à faire en dernier)

Objectif : une **couche de commandes** entre les agents et un robot d'accueil, réutilisable sur un vrai Unitree G1.

## Niveaux
1. **Borne web** (`frontend` route `/kiosk`) : lit les `robot_commands` via SSE, affiche et prononce le message.
2. **Nœud ROS2** (Docker, image ROS 2 officielle) : souscrit aux commandes (`/reception/command`),
   publie l'état (`/reception/status`). Un pont HTTP ↔ ROS2 relie l'API au nœud.
3. **Simulation** (option) : modèle G1 dans le simulateur MuJoCo d'Unitree.

## Commandes de haut niveau
`greet(name)`, `announce(text)`, `guide(destination)`, `idle()`.
Les agents ne pilotent jamais les moteurs : seulement ces commandes, validées par l'API.

Vérifier la doc à jour (SDK Unitree, ROS 2) avec `docs-researcher` avant de commencer.
