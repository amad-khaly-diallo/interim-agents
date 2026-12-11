/**
 * HTTP client of the reception kiosk. Its token only ever travels in `X-Kiosk-Token`: never
 * `Authorization`, never a URL. It never reads the dashboard session nor the portal one.
 */
import createClient, { type Middleware } from "openapi-fetch";
import { kioskSession } from "../kiosk/kiosk-session";
import { ApiError } from "./errors";
import { networkError, TRANSPORT, unwrap, type Schemas } from "./http";
import type { paths } from "./schema";

export type KioskPath = Extract<keyof paths, `/kiosk/${string}`>;
export type KioskCommand = Schemas["KioskCommandRead"];
export type RobotCommandType = Schemas["RobotCommandType"];
export type RobotDestination = Schemas["RobotDestination"];

export const KIOSK_TOKEN_HEADER = "X-Kiosk-Token";

const kioskTokenAndErrors: Middleware = {
  onRequest({ request }) {
    request.headers.delete("Authorization");
    const { token } = kioskSession.get();
    if (token !== null) request.headers.set(KIOSK_TOKEN_HEADER, token);
    return request;
  },
  async onResponse({ request, response }) {
    if (response.ok) return;
    const token = request.headers.get(KIOSK_TOKEN_HEADER);
    if (response.status === 401 && token !== null) kioskSession.refuse(token);
    throw await ApiError.fromResponse(response);
  },
  onError: networkError,
};

export const kioskApi = createClient<Pick<paths, KioskPath>>(TRANSPORT);
kioskApi.use(kioskTokenAndErrors);

/** Pending commands, oldest first (the source of truth: expiry applied by the API). */
export function fetchPendingCommands(signal?: AbortSignal): Promise<KioskCommand[]> {
  return unwrap(kioskApi.GET("/kiosk/commands", { signal }));
}

export type ReportOutcome = "recorded" | "ignored";

/** 409 (already handled or expired) and 404 (gone): nothing to do, ignored in silence. */
export async function reportCommandStatus(
  id: number,
  status: "done" | "failed",
): Promise<ReportOutcome> {
  try {
    await unwrap(
      kioskApi.POST("/kiosk/commands/{command_id}/status", {
        params: { path: { command_id: id } },
        body: { status },
      }),
    );
    return "recorded";
  } catch (error) {
    if (error instanceof ApiError && (error.status === 409 || error.status === 404)) {
      return "ignored";
    }
    throw error;
  }
}

const COMMANDS: readonly RobotCommandType[] = ["greet", "announce", "guide", "idle"];
const DESTINATIONS: readonly RobotDestination[] = [
  "accueil",
  "salle_attente",
  "salle_entretien_1",
  "salle_entretien_2",
  "bureau_recrutement",
];

const isCommand = (value: unknown): value is RobotCommandType =>
  COMMANDS.some((command) => command === value);
const isDestination = (value: unknown): value is RobotDestination =>
  DESTINATIONS.some((destination) => destination === value);

/**
 * `data` of a `robot_commands.created` event of `/kiosk/stream`:
 * `{type, at, data: {id, command, text, destination, created_at}}`. Untyped JSON: every field
 * is checked; anything else is dropped.
 */
export function parseKioskEvent(raw: string): KioskCommand | null {
  let body: unknown;
  try {
    body = JSON.parse(raw);
  } catch {
    return null;
  }
  if (typeof body !== "object" || body === null || !("data" in body)) return null;
  const data: unknown = body.data;
  if (typeof data !== "object" || data === null) return null;
  const { id, command, text, destination, created_at } = data as Record<string, unknown>;
  if (!Number.isInteger(id) || !isCommand(command) || typeof text !== "string") return null;
  if (typeof created_at !== "string") return null;
  return {
    id: id as number,
    command,
    text,
    destination: isDestination(destination) ? destination : null,
    created_at,
  };
}
