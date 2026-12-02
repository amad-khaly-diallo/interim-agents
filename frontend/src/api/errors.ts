/** Every failure of the API, with a French message the recruiter can act on. */
export class ApiError extends Error {
  /** HTTP status, or 0 when the API could not be reached. */
  readonly status: number;
  /** `detail` of the API (English, unverified text: display as plain text only). */
  readonly detail: string | null;
  readonly retryAfterSeconds: number | null;

  constructor(
    status: number,
    detail: string | null = null,
    retryAfterSeconds: number | null = null,
  ) {
    super(`API error ${status}`);
    this.name = "ApiError";
    this.status = status;
    this.detail = detail;
    this.retryAfterSeconds = retryAfterSeconds;
  }

  static async fromResponse(response: Response): Promise<ApiError> {
    let detail: string | null = null;
    try {
      const body: unknown = await response.json();
      // On a 422, `detail` is a list of validation errors that echoes the input: not displayed.
      if (typeof body === "object" && body !== null && "detail" in body) {
        detail = typeof body.detail === "string" ? body.detail : null;
      }
    } catch {
      // Not JSON (e.g. a proxy error page): the status is enough.
    }
    const retryAfter = response.headers.get("Retry-After");
    const seconds = retryAfter !== null && /^\d+$/.test(retryAfter) ? Number(retryAfter) : null;
    return new ApiError(response.status, detail, seconds);
  }
}

/** `detail` values of POST /approvals/{id}/approve|reject (backend/app/services/approvals.py). */
const CONFLICT_MESSAGES: Record<string, string> = {
  "Approval already decided": "Cette demande a déjà été traitée.",
  "Slot already booked": "Le créneau a été réservé entre-temps.",
  "Application is no longer bookable": "La candidature ne permet plus de réserver un entretien.",
  "Application already has a scheduled interview":
    "Un entretien est déjà programmé pour cette candidature.",
  "Application or slot no longer exists": "La candidature ou le créneau n'existe plus.",
  "Interview conflicts with existing data":
    "L'entretien est en conflit avec des données existantes.",
  "Application no longer exists": "La candidature n'existe plus.",
  "Application status changed meanwhile": "Le statut de la candidature a changé entre-temps.",
  "Candidate no longer exists": "Le candidat n'existe plus.",
  "Mission no longer exists": "La mission n'existe plus.",
  "Mission is no longer open": "La mission n'est plus ouverte.",
  "Applications changed meanwhile": "Les candidatures ont changé entre-temps.",
};

const FAILED_PREFIX = "Approval failed: ";

export function translateFailure(reason: string): string {
  return CONFLICT_MESSAGES[reason] ?? reason;
}

function conflictMessage(detail: string | null): string {
  if (detail === null) return "L'opération est en conflit avec l'état actuel des données.";
  if (detail.startsWith(FAILED_PREFIX)) {
    const reason = translateFailure(detail.slice(FAILED_PREFIX.length));
    return `La demande a été validée, mais l'action n'a pas pu être exécutée. ${reason}`;
  }
  return translateFailure(detail);
}

function rateLimitMessage(seconds: number | null): string {
  // Retry-After is only readable if the API lists it in Access-Control-Expose-Headers.
  if (seconds === null) return "Trop de tentatives. Réessayez dans quelques minutes.";
  if (seconds < 60) return `Trop de tentatives. Réessayez dans ${seconds} s.`;
  return `Trop de tentatives. Réessayez dans ${Math.ceil(seconds / 60)} min.`;
}

/** After a lost answer, the decision may or may not have been executed: never claim either. */
export function decisionErrorMessage(error: unknown): string {
  if (error instanceof ApiError && (error.status === 0 || error.status >= 500)) {
    return "Résultat inconnu : la réponse de l'API n'est pas arrivée. Vérifiez le statut de la demande avant de recommencer.";
  }
  return errorMessage(error);
}

export function errorMessage(error: unknown): string {
  if (!(error instanceof ApiError)) return "Une erreur inattendue est survenue.";
  switch (error.status) {
    case 0:
      return "L'API est injoignable. Vérifiez qu'elle est démarrée et votre connexion.";
    case 401:
      return "Votre session a expiré. Reconnectez-vous.";
    case 403:
      return "Vous n'avez pas accès à cette ressource.";
    case 404:
      return "Cet élément n'existe pas ou a été supprimé.";
    case 409:
      return conflictMessage(error.detail);
    case 422:
      return "L'API a refusé les données envoyées.";
    case 429:
      return rateLimitMessage(error.retryAfterSeconds);
    case 503:
      return "Le service est momentanément indisponible. Réessayez dans un instant.";
    default:
      return `L'API a répondu par une erreur (code ${error.status}).`;
  }
}
