/**
 * HTTP client of the public candidate portal. It never reads the dashboard session, and the
 * dashboard client never reads this one: their two headers cannot meet on a request.
 * The candidate's token only ever travels in `X-Portal-Token`.
 */
import createClient, { type Middleware } from "openapi-fetch";
import { portalSession } from "../portal/portal-session";
import { ApiError, isUnknownResult, rateLimitMessage } from "./errors";
import { networkError, TRANSPORT } from "./http";
import type { paths } from "./schema";

export type PortalPath = Extract<keyof paths, `/portal/${string}`>;

const TOKEN_HEADER = "X-Portal-Token";
const PUBLIC_PATHS: readonly string[] = [
  "/portal/missions",
  "/portal/applications",
] satisfies PortalPath[];

const portalTokenAndErrors: Middleware = {
  onRequest({ request, schemaPath }) {
    const { token } = portalSession.get();
    if (token !== null && !PUBLIC_PATHS.includes(schemaPath)) {
      request.headers.set(TOKEN_HEADER, token);
    }
    return request;
  },
  async onResponse({ request, response }) {
    if (response.ok) return;
    const token = request.headers.get(TOKEN_HEADER);
    if (response.status === 401 && token !== null) portalSession.refuse(token);
    throw await ApiError.fromResponse(response);
  },
  onError: networkError,
};

export const portalApi = createClient<Pick<paths, PortalPath>>(TRANSPORT);
portalApi.use(portalTokenAndErrors);

export const INVALID_LINK = "Ce lien est invalide ou expiré.";

/** `detail` of the 409 answers (backend/app/routers/portal.py). */
export const MISSION_NOT_OPEN = "This mission is not open to applications";
const CONFLICTS: Record<string, string> = {
  [MISSION_NOT_OPEN]: "Cette mission n'accepte plus de candidatures.",
  "This application cannot be submitted online: please contact the agency":
    "Cette candidature ne peut pas être déposée en ligne. Contactez l'agence.",
  "This slot is no longer available":
    "Ce créneau n'est plus disponible. Choisissez-en un autre dans la liste actualisée.",
  "An interview can no longer be booked for this application":
    "Il n'est plus possible de réserver un entretien pour cette candidature.",
};

/** Same failures as the dashboard, worded for a candidate. */
export function portalErrorMessage(error: Error): string {
  if (!(error instanceof ApiError)) return "Une erreur inattendue est survenue. Réessayez.";
  switch (error.status) {
    case 0:
      return "Le service est injoignable. Vérifiez votre connexion internet, puis réessayez.";
    case 401:
      return INVALID_LINK;
    case 403:
      return "La réservation d'un entretien n'est pas disponible pour cette candidature.";
    case 409:
      return (
        CONFLICTS[error.detail ?? ""] ?? "Cette action n'est plus possible. Contactez l'agence."
      );
    case 422:
      return "Certaines informations n'ont pas été acceptées. Vérifiez-les, puis réessayez.";
    case 429:
      return rateLimitMessage(error.retryAfterSeconds);
    default:
      return "Le service est momentanément indisponible. Réessayez dans quelques minutes.";
  }
}

export function submissionErrorMessage(error: Error): string {
  return isUnknownResult(error)
    ? "Résultat inconnu : la réponse du service n'est pas arrivée. Votre candidature a peut-être été enregistrée. Vous pouvez réessayer ; si ce nouvel envoi est refusé, contactez l'agence."
    : portalErrorMessage(error);
}

export function bookingErrorMessage(error: Error): string {
  return isUnknownResult(error)
    ? "Résultat inconnu : la réponse du service n'est pas arrivée. Vérifiez ci-dessous si votre rendez-vous est enregistré avant de recommencer."
    : portalErrorMessage(error);
}
