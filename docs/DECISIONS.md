# Décisions d'architecture

Format : date · décision · pourquoi · alternative écartée. 5 lignes max par décision.
Ces décisions servent aussi de réponses en entretien (« pourquoi avoir fait comme ça ? »).

## 2026-12-01 · Les agents passent par MCP → API, jamais par la base
Pourquoi : traçabilité de chaque action, moindre privilège par agent, validation humaine possible,
même API pour le dashboard et les agents. Écarté : accès SQL direct des agents (aucun contrôle).

## 2026-12-01 · n8n seulement pour le déterministe
Pourquoi : les non-développeurs de l'agence peuvent modifier ces flux ; les agents gardent ce qui
demande du raisonnement. Écarté : tout dans les agents (coût, imprévisibilité) ou tout dans n8n.

## 2026-12-01 · Dev en local Docker, démo sur un VPS
Pourquoi : démo accessible par URL et Telegram le jour J, indépendante du portable ; vidéo en secours.
OpenClaw jamais exposé sur Internet (Telegram en polling sortant), seul le dashboard est public, avec login.

## 2026-12-01 · Temps réel en SSE plutôt qu'en WebSocket
Pourquoi : flux serveur → navigateur uniquement (journal, validations), plus simple, natif dans FastAPI.

## 2026-12-01 · Développement piloté par un orchestrateur autonome
La session principale de Claude Code orchestre les sous-agents (skill `/orchestrate`) et décide seule,
sauf argent, comptes/secrets, changement de stack, action irréversible/publique ou blocage réel.
Commits locaux automatiques, push manuel. Même principe que le produit : autonomie + validation humaine ciblée.

## 2026-12-01 · Robot : couche de commandes d'abord, simulation physique en option
Pourquoi : pas de G1 physique ; la valeur pour l'entreprise est l'interface agents → robot,
réutilisable sur leur vrai robot. Niveaux : borne web (TTS) → nœud ROS2 → MuJoCo.

## 2026-12-01 · Les champs candidats sont bornés et nettoyés à l'entrée de l'API
Pourquoi : un CV énorme noie la consigne système de l'agent (et coûte cher), des caractères invisibles
cachent une injection à l'humain mais pas au LLM. Limites (CV 20 000 car., 30 compétences de 80 car.)
et suppression zero-width/bidi/contrôle dans les schémas Pydantic. Le texte reste lisible : l'injection
n'est pas « filtrée », elle est neutralisée côté agent (donnée, jamais instruction).

## 2026-12-01 · Les règles métier critiques sont dans la base, pas seulement dans le code
Pourquoi : deux réservations simultanées ou un agent qui contourne l'API ne doivent jamais créer de
double réservation. Verrous `SELECT … FOR UPDATE` + index uniques partiels (un créneau, un entretien
programmé par candidature). Statuts de candidature en machine à états ; `accepted` réservé à la
validation humaine. Écarté : contrôle applicatif seul (course possible entre lecture et écriture).

## 2026-12-01 · Une décision défavorable d'agent sur une personne passe par un humain
Refuser un candidat (`reject_application`), réserver, écrire à un candidat ou proposer à un client :
l'agent obtient 202 + une approval, l'humain valide. Pourquoi : recrutement = système à haut risque
(AI Act), art. 22 RGPD. Le résumé montré au validateur est construit par le serveur, jamais par l'agent.

## 2026-12-01 · Journal des agents en fail-open
Si l'écriture d'`agent_actions` échoue, l'action s'exécute quand même (log serveur). Choix de démo :
disponibilité > traçabilité. En production on inverserait (refus si le journal est indisponible).
