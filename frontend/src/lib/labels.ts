/** French labels. `Record<Enum, …>` makes the build fail when the API gains a new value. */
import type { Schemas } from "../api/http";

export const CANDIDATE_STATUSES: Record<Schemas["CandidateStatus"], string> = {
  new: "Nouveau",
  screened: "Évalué",
  shortlisted: "Présélectionné",
  interview: "Entretien",
  placed: "Placé",
  rejected: "Refusé",
};

export const APPLICATION_STATUSES: Record<Schemas["ApplicationStatus"], string> = {
  pending: "À étudier",
  shortlisted: "Présélectionnée",
  interview: "Entretien",
  accepted: "Acceptée",
  rejected: "Refusée",
};

export const MISSION_STATUSES: Record<Schemas["MissionStatus"], string> = {
  open: "Ouverte",
  draft: "Brouillon",
  filled: "Pourvue",
  closed: "Clôturée",
};

export const SECTORS: Record<Schemas["Sector"], string> = {
  airport: "Aéroportuaire",
  logistics: "Logistique",
  healthcare: "Santé",
};

export const APPROVAL_STATUSES: Record<Schemas["ApprovalStatus"], string> = {
  pending: "En attente",
  approved: "Validée",
  rejected: "Refusée",
  failed: "Échec d'exécution",
};

export const ACTION_TYPES: Record<Schemas["ApprovalActionType"], string> = {
  book_interview: "Réserver un entretien",
  send_candidate_message: "Envoyer un message au candidat",
  propose_candidates_to_client: "Proposer des candidats au client",
  accept_application: "Accepter une candidature",
  reject_application: "Refuser une candidature",
  robot_announce: "Faire une annonce par la borne",
};

/** What happens if the recruiter confirms. */
export const APPROVE_EFFECTS: Record<Schemas["ApprovalActionType"], string> = {
  book_interview: "L'entretien sera réservé et le créneau ne sera plus disponible.",
  send_candidate_message: "Le message ci-dessus sera envoyé au candidat tel quel.",
  propose_candidates_to_client: "Les candidats ci-dessus seront proposés au client.",
  accept_application: "La candidature passera au statut « Acceptée ».",
  reject_application: "La candidature passera au statut « Refusée ».",
  robot_announce: "La borne d'accueil prononcera le texte ci-dessus tel quel, à voix haute.",
};

/** Places of the agency where the robot can guide a visitor (`GuidePayload.destination`). */
export const DESTINATIONS: Record<Schemas["RobotDestination"], string> = {
  accueil: "l'accueil",
  salle_attente: "la salle d'attente",
  salle_entretien_1: "la salle d'entretien 1",
  salle_entretien_2: "la salle d'entretien 2",
  bureau_recrutement: "le bureau du recrutement",
};

export const ROBOT_COMMANDS: Record<Schemas["RobotCommandType"], string> = {
  greet: "Accueillir un visiteur",
  guide: "Guider vers un lieu",
  announce: "Faire une annonce",
  idle: "Revenir à l'écran d'accueil",
};

export const ROBOT_COMMAND_STATUSES: Record<Schemas["RobotCommandStatus"], string> = {
  pending: "En attente de la borne",
  done: "Exécutée",
  failed: "Échec sur la borne",
  expired: "Expirée (non traitée)",
};

export const ACTION_STATUSES: Record<Schemas["AgentActionStatus"], string> = {
  ok: "Réussie",
  error: "Erreur",
  pending_approval: "En attente de validation",
};

export const AGENTS: Record<string, string> = {
  orchestrator: "Orchestrateur",
  recruiter: "Recruteur",
  scheduler: "Planificateur",
  followup: "Suivi",
  n8n: "Automatisation (n8n)",
  unknown: "Agent non identifié",
};

/** MCP tools (mcp-server/). Other values ("GET /candidates") are shown as they are. */
const TOOLS: Record<string, string> = {
  search_candidates: "Recherche de candidats",
  get_candidate: "Lecture d'un candidat",
  score_application: "Évaluation d'une candidature",
  list_open_missions: "Liste des missions ouvertes",
  list_clients: "Liste des clients",
  create_mission: "Création d'une mission",
  list_free_slots: "Liste des créneaux libres",
  book_interview: "Demande d'entretien",
  send_candidate_message: "Demande d'envoi de message",
  propose_candidates_to_client: "Demande de proposition au client",
  robot_command: "Commande du robot",
};

function lookup(labels: Record<string, string>, value: string): string {
  return Object.hasOwn(labels, value) ? (labels[value] ?? value) : value;
}

export const agentLabel = (agent: string) => lookup(AGENTS, agent);
export const toolLabel = (tool: string) => lookup(TOOLS, tool);

/** `created_by`: "human", "portal" or "agent:<name>". */
export function authorLabel(createdBy: string): string {
  if (createdBy === "human") return "un recruteur";
  if (createdBy === "portal") return "le portail candidat";
  return createdBy.startsWith("agent:")
    ? `l'agent ${agentLabel(createdBy.slice("agent:".length))}`
    : createdBy;
}
