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

## 2026-12-01 · Serveur MCP : un serveur par agent, SDK officiel v2
Un process, quatre `MCPServer` montés sur `/<agent>/mcp` : chaque agent ne voit que ses outils
(moindre privilège côté MCP, doublé par la liste blanche de l'API, alignement vérifié par un test).
SDK `mcp` 2.x (`FastMCP` renommé `MCPServer`, même SDK officiel). Écarté : un serveur unique filtré par
OpenClaw (`tools.allow` sur un outil MCP non documenté).

## 2026-12-01 · Ce que lit l'agent : pseudonymisé et encadré
`get_candidate` ne renvoie ni nom, ni email, ni téléphone (« Candidat #id ») ; le CV est nettoyé au mieux
(nom, contacts, date de naissance, âge, NIR, adresse). Tout texte venu d'un tiers est renvoyé dans
`<untrusted_data>` échappé (NFKC, invisibles retirés). Pourquoi : AI Act (pas de nom ni d'âge au
scoring), injection de prompt. Limite : regex « best effort », un humain relit chaque note.

## 2026-12-02 · Deux tokens par agent et trois réseaux Docker
`MCP_TOKEN_*` (OpenClaw → MCP) et `AGENT_TOKEN_*` (MCP → API), tous différents ; réseaux `data`, `api`,
`agents`. Pourquoi : si OpenClaw est compromis, il ne peut pas appeler l'API en direct et contourner la
pseudonymisation des outils ; il n'a ni le token ni la route réseau. Écarté : un token unique par agent.

## 2026-12-02 · `create_mission` : direct mais freiné côté serveur
Un agent crée une mission sans validation (rien n'est envoyé, un humain valide toute suite), mais l'API
refuse les doublons et plus de 10 missions par 24 h. Pourquoi : un CV piégé pourrait faire boucler l'agent ;
un prompt n'est pas un contrôle. Écarté : mission en brouillon à ouvrir à la main (casse la fluidité).

## 2026-12-02 · OpenClaw : délégation native, orchestrateur en liste d'interdictions
Un sous-agent hérite des interdictions de son appelant ; `delegateToolsTo` lève celles de l'orchestrateur mais
exige qu'il n'ait pas de liste `allow`. Spécialistes : liste d'autorisation stricte (`recruiter__*`…).
Source : /app/docs/tools/subagents/tool-policy.md dans l'image 2026.12.1 (version épinglée), vérifié en réel.

## 2026-12-02 · Claude Opus 5.5 pour raisonner, Haiku 5.5 pour exécuter
Orchestrateur et recruteur (jugement sur des personnes) : Opus. Planificateur et suivi (2 outils) : Haiku.
Pourquoi : coût, vitesse. `modelPolicy.allow` n'autorise que ces deux modèles (clé validée, effet non testé).

## 2026-12-02 · `git` masqué dans le conteneur OpenClaw
`sessions_spawn` accepte une URL de dépôt et l'a réellement clonée en test : le `AGENTS.md` d'un inconnu
pourrait devenir du contexte de confiance. Consigne de prompt + binaire remplacé. Un prompt n'est pas un contrôle.

## 2026-12-02 · Le dashboard protège la décision humaine, pas seulement les données
Confirmation en deux temps, pas d'envoi différé (`networkMode: "always"`), double clic ignoré, « résultat inconnu »
si la réponse se perd, candidats exclus affichés. Pourquoi : une validation humaine qu'on déclenche sans le savoir
n'en est pas une. Contenus des agents et CV : texte React uniquement, jamais de HTML ni de markdown.

## 2026-12-02 · Portail : lien secret sans compte, invitation humaine à usage unique
Token aléatoire de 256 bits dans le fragment de l'URL, envoyé en en-tête, stocké en SHA-256. Un agent peut présélectionner,
seul un humain ouvre la réservation (revérifié sous verrou). Écarté : compte + mot de passe (données en plus à protéger).

## 2026-12-02 · Rien de ce que fait un agent n'est public sans humain
Les missions créées par un agent fonctionnent en interne mais n'apparaissent jamais sur le portail. Pourquoi : un CV piégé
pourrait sinon publier un texte sur Internet. Le portail n'annonce aucune décision : un humain la communique.

## 2026-12-03 · n8n déclenche le Recruteur par une porte unique, sans écrire de prompt
Gateway OpenClaw laissée en loopback ; un Caddy dans la même pile réseau n'ouvre que `POST /hooks/cv-received`. Le transform
n'accepte que trois entiers : un jeton volé ne permet pas d'écrire une consigne. Source : /app/docs/gateway/config-hooks.md (2026.12.1).
Écarté : `bind: lan` (expose tout le plan de contrôle) et `/hooks/agent` (message libre).

## 2026-12-03 · n8n vérifie la note dans l'API au lieu de croire l'agent
Le hook répond « lancé », pas « fait ». n8n relit la candidature, puis envoie un texte fixe (ids et note, jamais de texte de CV).
Écarté : laisser OpenClaw envoyer la réponse du modèle sur Telegram (texte influençable par un CV piégé).

## 2026-12-03 · Un agent ne remplace jamais une note existante (409)
Pourquoi : l'évaluation est désormais déclenchée par un formulaire public ; un CV piégé ne doit pas réécrire la note des autres.
Un humain efface la note avant une réévaluation. Reste possible : noter une candidature qui n'a pas encore de note.

## 2026-12-11 · Borne d'accueil : jeton d'appareil, commandes fermées, prénom côté serveur
Pourquoi : la borne est un écran public. Jeton `X-Kiosk-Token` dédié (modèle du portail), flux SSE séparé qui ne voit que
ses commandes. Le texte prononcé est composé par l'API ; un agent salue par `interview_id`, jamais par un prénom (il ne
le connaît pas : données pseudonymisées) ; texte libre (`announce`) d'un agent = validation humaine.
Pas de rejeu `Last-Event-ID` : relecture de `GET /kiosk/commands` (source de vérité), pour ne jamais saluer deux fois.

## 2026-12-11 · Robot : arrêt après la borne web (décision utilisateur)
Objectif : un MVP le jour même. La borne `/kiosk` (niveau 1) reste ; le nœud ROS2 et la simulation MuJoCo
(niveaux 2 et 3) sont abandonnés. `robot/` n'est plus développé.
