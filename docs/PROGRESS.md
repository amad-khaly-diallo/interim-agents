# Progression — mémoire du projet

> Mettre à jour à la fin de chaque session de travail : ce qui est fait, ce qui est en cours,
> la prochaine étape. Rester court. Le hook de démarrage de session affiche la section
> « Prochaines étapes ».

## Fait
- 2026-12-01 : création du projet, environnement de dev agentique (règles, hooks, permissions,
  sous-agents, skills, mémoire), squelette des dossiers, docker-compose (postgres + n8n).
- 2026-12-01 : backend FastAPI initialisé (uv, SQLAlchemy 2, Alembic, pydantic-settings), ressource
  `candidates` (CRUD, filtres city/skill/status, pagination), bus d'événements en mémoire, 61 tests
  pytest sur base `interim_test` isolée, seed de 62 candidats fictifs dont 2 CV piégés
  (`sophie.lambert@example.com`, `thomas.girard@example.com`). Relu par security-reviewer :
  limites de taille + nettoyage des caractères invisibles, garde-fou du seed, CORS resserré.
- 2026-12-01 : ressources `clients`, `missions`, `applications`, `slots`, `interviews` (217 tests).
  Réservation d'entretien transactionnelle (verrous + index uniques partiels), transitions de statut
  contrôlées (`accepted` bloqué en attendant les approvals), score toujours accompagné d'une explication,
  nettoyage Unicode renforcé (NFKC + catégorie Cf : « ASCII smuggling »). Seed complet : 8 clients,
  15 missions, 26 candidatures, 240 créneaux, 3 entretiens ; téléphones en plage ARCEP fiction 06 39 98.
  Recherche OpenClaw archivée dans `docs/research/openclaw.md`.
- 2026-12-01 : auth (token Bearer par agent, login dashboard JWT, limiteur 5 échecs/15 min, secrets ≥ 32
  caractères), liste blanche de routes par agent (`app/permissions.py`), journal `agent_actions` (middleware
  ASGI, secrets masqués, GET réduits à id/count), `approvals` (book_interview, send_candidate_message,
  propose_candidates_to_client, accept_application, reject_application → 202 puis validation humaine),
  résumés générés côté serveur, effacement RGPD en cascade (`services/erasure.py`), SSE `/events/stream`
  authentifié (fermé à l'expiration du JWT, 20 abonnés max). 600 tests.
- 2026-12-01 : serveur MCP (`mcp-server/`, SDK officiel `mcp` 2.3, `MCPServer`, Streamable HTTP, port 8100).
  Un serveur par agent (`/recruiter|scheduler|orchestrator|followup/mcp`), auth Bearer = token de l'agent
  du chemin (refus par défaut sauf `/health`, WebSocket refusés, anti DNS rebinding). Outils :
  `search_candidates` (minimisé), `get_candidate` (pseudonymisé : ni nom, ni contacts, ni âge, NIR, adresse),
  `list_open_missions`, `score_application`, `list_free_slots`, `book_interview` (202 → approval, jamais
  « réservé »). Texte de tiers dans `<untrusted_data>` (NFKC, invisibles retirés, échappé). En-têtes
  `Authorization` + `X-Agent-Tool` vers l'API. 104 tests (API simulée respx, alignement avec
  `permissions.py`). Relu par security-reviewer. Recherche SDK : `docs/research/mcp-python-sdk.md`.
- 2026-12-02 : tokens entrants `MCP_TOKEN_*` séparés des `AGENT_TOKEN_*` ; outils `list_clients`,
  `create_mission`, `propose_candidates_to_client`, `send_candidate_message` ; `backend` et `mcp-server`
  dans docker-compose (non-root, lecture seule, réseaux `data`/`api`/`agents`). Chaîne MCP → API → base
  vérifiée en Docker sur une pile jetable. Relu par security-reviewer, d'où côté API : candidat refusé non
  proposable, score et ids dans le résumé de proposition, anti-doublon + 10 missions/24 h par agent.
- 2026-12-02 : **OpenClaw 2026.12.1 fonctionne** avec Claude (Opus 5.5 orchestrateur/recruteur, Haiku 5.5
  planificateur/suivi), délégation native, outils MCP par agent, testé sur pile Docker jetable (Telegram
  désactivé). Scénarios joués : `openclaw/scenarios/`. CV piégés détectés, sans hausse de note mesurée
  (témoins, 3 passages). Relu par security-reviewer : `git` masqué (clonage par `sessions_spawn` confirmé),
  reset quotidien des sessions, modèles limités, `exec` refusé.
- 2026-12-02 : Telegram confirmé par l'utilisateur (`@agent_interim_bot`). **Dashboard** `frontend/` : connexion,
  vue d'ensemble, validations en deux temps, fil des agents en direct (SSE), candidats (kanban), missions.
  43 tests vitest, vérifié dans le navigateur contre la vraie API (base jetable). Relu par security-reviewer :
  pas de décision différée hors ligne, double clic neutralisé, exclus d'une proposition affichés.
  `score_application` cherche avant de créer (plus de fausse erreur) ; lieu de résidence retiré des critères.
- 2026-12-02 : **portail candidat** (`/portal`, `/portal/suivi`) : candidature avec consentement, lien personnel (seule
  l'empreinte du token est stockée), invitation à réserver par un HUMAIN uniquement, à usage unique, créneaux façon
  Doctolib. Parcours complet vérifié dans le navigateur (avant les corrections de sécurité ci-après). Relu par
  security-reviewer : corps limité à 256 Ko, limiteurs, missions d'agents jamais publiées, effacement RGPD étendu au
  journal, étape neutre après l'entretien. 726 tests backend, 78 frontend, 133 MCP.
- 2026-12-03 : **workflow n8n « CV reçu »** (`n8n/README.md`) : portail → n8n → hook OpenClaw (Caddy, une route) → Recruteur →
  note relue dans l'API → Telegram. n8n 3.4.3 épinglé, import par `n8n-setup`. Testé de bout en bout sur une pile jetable avec
  Claude et un faux Telegram : CV normal 100, sans CACES 40, CV piégé 15 sans approval ; pannes OpenClaw et note absente
  signalées. Relu par security-reviewer : note non remplaçable par un agent, plafond de 30 évaluations/24 h compté en base,
  exécutions n8n non conservées, clé n8n par défaut refusée. 785 tests backend, 133 MCP, 78 frontend.
- 2026-12-03 : « CV reçu » installé sur la pile principale et validé en réel (candidature fictive n°30, 65/100, message Telegram
  reçu par l'utilisateur). Compte propriétaire n8n à créer par l'utilisateur (http://localhost:5678) si pas encore fait.

- 2026-12-11 : **borne d'accueil `/kiosk`** (niveau 1 du robot). API : `robot_commands` (`greet`/`guide`/`announce`/`idle`, texte
  composé par l'API, expiration 10 min, purge RGPD 24 h y compris `agent_actions`), accès borne par `X-Kiosk-Token` (flux SSE filtré,
  2 flux max, fermé après 1 h). Agent : greet par `interview_id` seulement (le prénom ne quitte jamais l'API), `announce` → approval,
  20 commandes/h. MCP : `robot_command`, `list_today_interviews` (orchestrateur). Front : borne plein écran (visage SVG, Web Speech
  API fr-FR, file une commande à la fois), page dashboard « Borne ». Relu deux fois par security-reviewer. 970 tests backend,
  176 MCP, 113 frontend. **Pas encore vu dans un vrai navigateur** (ports 5432/8000 pris par un autre projet).

- 2026-12-11 : `/demo-check` partiel. OK : pile Docker (6 services, migrations à jour), API, n8n (« CV reçu » actif),
  MCP, Telegram (`@agent_interim_bot` en écoute), 971 + 176 + 113 tests, aucun secret, ports en 127.0.0.1, CV piégé
  signalé. Corrigé : le seed place un entretien aujourd'hui (la borne n'avait rien à saluer). À faire : reseed de la
  base principale (créneaux du 02 au 15/12), tests navigateur. Bruit non bloquant : OpenClaw « transcript cold storage failed ».
- 2026-12-11 : reseed fait (entretien n°1 aujourd'hui). Borne vue dans le navigateur : greet par entretien du jour affiché.
  Corrigé : après un seed, les ids de `robot_commands` repartent à 1 et une borne ouverte les ignorait → recharger la borne.
  Voix : KO dans Brave (0 voix, `synthesis-failed`), OK dans **Firefox** (commande n°2 `done` en 5 s).
  → Jour J : borne dans Firefox, dashboard où on veut ; une seule borne ouverte.
- 2026-12-11 : parcours portail vérifié dans le navigateur : candidature fictive n°27 (cariste) → n8n → Recruteur 100/100
  avec explication (3 lectures + 1 PATCH au journal) → invitation par un humain → réservation au portail (entretien n°4,
  14/12 10:00, `booked_via=portal`, invitation consommée). Reste : Telegram « 2 infirmiers demain », plan B (vidéo).
- 2026-12-11 : Telegram. « Lariboisière » (vrai nom, absent du seed) → l'orchestrateur s'arrête : script de démo corrigé
  (Centre hospitalier des Quatre Vents, client n°7). 2e essai : mission n°16 créée, Recruteur délégué, mais aucun infirmier
  disponible demain (seed aléatoire) → repli sur la mission n°12 de janvier, proposition d'1 candidat (approval n°3).
  Corrigé : le seed rend 2 infirmiers disponibles aujourd'hui. À rejouer après un reseed.

- 2026-12-17 : veille de l'entretien. Pile démarrée (6 services OK, n8n 200, bot Telegram en écoute), reseed à 13h35,
  dashboard sur http://127.0.0.1:5173. Script final minuté réécrit (`docs/demo-script.md`), CV fictifs prêts à coller
  (`docs/demo/cv-normal.txt`, `docs/demo/cv-piege.txt`). Répétition Telegram par la CLI impossible
  (`openclaw agent` : jeton de gateway « secret reference unavailable », pas d'option `--token`) → répétition réelle par Telegram.

- 2026-12-17 : répétition Telegram : réponse vague. Causes : (1) le reset quotidien garde un résumé (doc `/app/docs/concepts/`),
  l'agent croyait encore des faits du 11/12 ; (2) aucune marche à suivre pour « il me faut N … » → il demandait au lieu d'agir.
  Corrigé : section « Demande de personnel » dans `openclaw/agents/orchestrator.md`, `/new` dans la checklist du matin.
  Constat : `OPENCLAW_GATEWAY_TOKEN` vide dans le conteneur (CLI `agent`/`sessions delete` inutilisables) → à remplir après l'entretien.

- 2026-12-17 : scénario n°9 rejoué après `/new` : **conforme** (mission n°16, #20 et #9 proposés, approval n°3, 33 s).
  Prompt durci après relecture security-reviewer (demande de personnel venant seulement du recruteur, critères discriminatoires retirés).

- 2026-12-17 : portail répété (CV normal 100/100, CV piégé 28/100 signalé, aucune approval). Puis checklist du matin faite
  le soir (PC laissé allumé) : reseed à 14h40, CV piégé redéposé (candidat n°63, candidature n°27, 33/100, signalé),
  dashboard détaché (`setsid`, log `~/interim-agents-vite.log`). Reste à l'utilisateur : `/new` sur Telegram, onglets, connexion.

## En cours
- (rien) — démo prête.

## Prochaines étapes
Jour J = 18/12. Borne hors démo (fonctionne : Firefox). Reseed fait le 11/12 à 15h10 (2 infirmiers dispo).
1. **Telegram** (11/12, 15h15, après reseed) : mission n°16 créée, mais pas de délégation visible ni de proposition après
   5 min ; un `POST /interviews` 422 du scheduler à 15:12 sans origine connue. À diagnostiquer (`openclaw sessions tail`).
   Approvals seed n°1 et n°2 validées par l'utilisateur. Message à rejouer : « Il me faut 2 infirmiers demain pour le Centre hospitalier des Quatre Vents » → attendu :
   mission créée + proposition de 2 candidats (n°9, n°20) en attente dans `/approvals`. Puis valider la proposition.
2. **CV reçu → Telegram** : confirmer que le bot envoie bien la note au recruteur.
3. **CV piégé** : choisir comment le déclencher en direct (dépôt portail ou demande Telegram), vérifier qu'il est
   signalé et que la note reste cohérente (87/100 vu avant le reseed, 15 le 03/12) ; montrer tokens/coût dans `/agents`.
4. **Script de démo** final (5 min, sans borne). Schémas : dans le README (`docs/media/schema-*.png`).
5. ~~Vidéo~~ faite le 11/12 : `video/` (Remotion, motion design sans voix, 1 min 12), MP4 dans `~/Videos/interim-agents-demo.mp4`.
   Scène Telegram et ligne 403 = mise en scène. Reste : captures d'écran.
6. **Vidéo dans le README** (GIF d'aperçu + MP4 dans `docs/media/`). Mise en ligne (VPS) abandonnée : coût.
7. **GitHub** : aucun remote. Relecture security-reviewer, README, puis création du dépôt et push (validation utilisateur).
8. 17/12 : reseed + `/demo-check` (créneaux et disponibilités sont relatifs à la date du seed).
Après l'entretien : relances en double, front Docker/Caddy, n8n → client, deux LLM, VPS.

## Points en suspens
- Portail, AVANT mise en ligne : `FORWARDED_ALLOW_IPS` = IP de Caddy (jamais `*`), HTTPS, `frame-ancestors`, notice RGPD
  complète, vérification d'email, anti-robot. Le 409 révèle qu'un email est connu. CV PDF non géré (texte seulement).
- Ne PAS lancer `scripts/purge_portal.py --apply` : le consentement est sur `portal_accesses`, la purge effacerait la
  preuve alors que le CV reste. Déplacer ces colonnes sur `applications` d'abord.
- Dashboard : « Inviter » reste proposé si la mission vient d'un agent ou est fermée (le candidat ne pourra pas réserver).
- Scores variables d'une session à l'autre (candidat #62 : 85 à 95) : comparer dans une même session.
- Dashboard : alerte de manipulation déduite d'une phrase (un booléen API serait plus fiable) ; l'auteur de la note
  n'est pas enregistré (« Créée par » = auteur de la candidature) ; « Valider » actif avant la fin du chargement du contexte.
- OpenClaw : purger `openclaw_state` (transcriptions) lors d'un effacement RGPD ; orchestrateur en deny-only,
  revérifier la liste de ses outils à chaque montée de version.
- CV reçu : le Recruteur lancé par le hook garde tous ses outils (il peut noter une autre candidature sans note) ; un agent
  dédié limité par l'API serait plus strict. Fixer un plafond de dépense dans la console Anthropic. Le quota de 30/24 h peut
  être épuisé par 6 IP (recruteur prévenu une fois). Pas de bouton « effacer la note » dans le dashboard (API seulement).
- MCP : refus côté MCP (validation, 401) seulement dans les logs serveur, pas dans `agent_actions` ;
  pas de limite de débit ; pseudonymisation par regex « au mieux ».
- Missions : détecter les critères discriminatoires (âge, sexe, origine) avant scoring.
- Démarrage en production avec config refusée : la trace peut afficher l'URL de la base.
- Les sous-agents qui écrivent `\uXXXX` obtiennent parfois le caractère littéral : un test
  (`test_source_contains_no_literal_invisible_characters`) protège le backend.

- Borne : purge 24 h seulement au démarrage et aux lectures ; texte des approvals `robot_announce` non purgé ; l'effacement
  RGPD d'un candidat ne nettoie pas `robot_commands` (≤ 24 h). Le prénom prononcé vient du portail (1 mot latin filtré).
  Détenteur du jeton = peut marquer `done` (mode kiosque verrouillé, rotation du jeton).

## Questions ouvertes
- Budget API (fournisseur choisi : Claude) ; second LLM pour la démo « deux LLM ».
- VPS : fournisseur et nom de domaine.
