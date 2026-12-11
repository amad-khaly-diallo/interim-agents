/**
 * `GET /kiosk/stream`: new commands only (`robot_commands.created`), token in `X-Kiosk-Token`.
 * The API never replays (`Last-Event-ID` ignored): at every (re)connection the caller rereads
 * `GET /kiosk/commands` once the stream is open ("live"), and drops the ids it already has.
 */
import { KIOSK_TOKEN_HEADER, parseKioskEvent, type KioskCommand } from "./kiosk-client";
import { runSseStream, type StreamStatus } from "./sse-stream";

export type { StreamStatus } from "./sse-stream";

const CREATED = "robot_commands.created";

interface KioskStreamOptions {
  token: string;
  signal: AbortSignal;
  onCommand: (command: KioskCommand) => void;
  onStatus: (status: StreamStatus) => void;
  onUnauthorized: () => void;
}

export function runKioskStream({ token, onCommand, ...options }: KioskStreamOptions) {
  return runSseStream({
    ...options,
    path: "/kiosk/stream",
    headers: { [KIOSK_TOKEN_HEADER]: token },
    resume: false,
    onMessage: ({ event, data }) => {
      if (event !== CREATED) return;
      const command = parseKioskEvent(data);
      if (command !== null) onCommand(command);
    },
  });
}
