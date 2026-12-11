/**
 * `GET /events/stream` of the dashboard: the JWT travels in `Authorization`, never in a URL.
 * Reconnects (with `Last-Event-ID`) until aborted or refused (401). Loop in sse-stream.ts.
 */
import type { SseMessage } from "./sse";
import { runSseStream, type StreamStatus } from "./sse-stream";

export { backoffDelay, type StreamStatus } from "./sse-stream";

interface StreamOptions {
  token: string;
  signal: AbortSignal;
  onMessage: (message: SseMessage) => void;
  onStatus: (status: StreamStatus) => void;
  onUnauthorized: () => void;
}

export function runEventStream({ token, ...options }: StreamOptions): Promise<void> {
  return runSseStream({
    ...options,
    path: "/events/stream",
    headers: { Authorization: `Bearer ${token}` },
    resume: true,
  });
}
