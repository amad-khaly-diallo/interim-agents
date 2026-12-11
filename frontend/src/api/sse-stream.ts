/**
 * Reconnecting `text/event-stream` reader shared by the dashboard (`/events/stream`) and the
 * reception kiosk (`/kiosk/stream`). Transport only: each caller brings its own credentials,
 * so the two headers never meet. Read with fetch(): EventSource cannot send a header, and a
 * token must never travel in a URL.
 */
import { API_BASE_URL } from "./http";
import { SseParser, type SseMessage } from "./sse";

export type StreamStatus = "connecting" | "live" | "reconnecting";

const DEFAULT_RETRY_MS = 3_000;
const MAX_RETRY_MS = 30_000;
/** The API sends a heartbeat every 15 s: three missed ones mean a dead connection. */
const SILENCE_MS = 45_000;

export interface SseStreamOptions {
  path: "/events/stream" | "/kiosk/stream";
  /** Credentials of the caller, read at every attempt. */
  headers: Record<string, string>;
  /** Send `Last-Event-ID` on reconnection (the dashboard does; the kiosk stream never replays). */
  resume: boolean;
  signal: AbortSignal;
  onMessage: (message: SseMessage) => void;
  /** "live" is reported once the response is accepted, before the first event is read. */
  onStatus: (status: StreamStatus) => void;
  onUnauthorized: () => void;
}

/** Exponential backoff with jitter, so that several tabs do not reconnect at the same time. */
export function backoffDelay(retryMs: number, failures: number, random = Math.random()): number {
  const delay = Math.min(MAX_RETRY_MS, retryMs * 2 ** Math.min(failures, 10));
  return delay * (0.75 + random * 0.25);
}

function wait(ms: number, signal: AbortSignal): Promise<void> {
  return new Promise((resolve) => {
    if (signal.aborted) return resolve();
    const done = () => {
      clearTimeout(timer);
      signal.removeEventListener("abort", done);
      resolve();
    };
    const timer = setTimeout(done, ms);
    signal.addEventListener("abort", done);
  });
}

/** `Retry-After` of a 429, in ms (null if absent or not in seconds). */
function retryAfterMs(response: Response): number | null {
  if (response.status !== 429) return null;
  const value = response.headers.get("Retry-After");
  return value !== null && /^\d+$/.test(value) ? Number(value) * 1_000 : null;
}

/** Reconnects until aborted or refused (401). */
export async function runSseStream(options: SseStreamOptions): Promise<void> {
  const { path, headers, resume, signal, onMessage, onStatus, onUnauthorized } = options;
  let lastEventId = "";
  let retryMs = DEFAULT_RETRY_MS;
  let failures = 0;

  onStatus("connecting");
  while (!signal.aborted) {
    const attempt = new AbortController();
    const abortAttempt = () => attempt.abort();
    signal.addEventListener("abort", abortAttempt);
    let watchdog = setTimeout(abortAttempt, SILENCE_MS);
    let imposedDelay: number | null = null;
    try {
      const requestHeaders: Record<string, string> = { ...headers, Accept: "text/event-stream" };
      if (resume && lastEventId !== "") requestHeaders["Last-Event-ID"] = lastEventId;
      const response = await globalThis.fetch(`${API_BASE_URL}${path}`, {
        headers: requestHeaders,
        signal: attempt.signal,
        cache: "no-store",
        credentials: "omit",
      });
      if (response.status === 401) {
        onUnauthorized();
        return;
      }
      imposedDelay = retryAfterMs(response);
      if (response.ok && response.body !== null) {
        const reader = response.body.getReader();
        const parser = new SseParser();
        onStatus("live");
        for (;;) {
          const { done, value } = await reader.read();
          if (done) break;
          failures = 0; // the connection works: the next cut starts from the shortest delay
          clearTimeout(watchdog);
          watchdog = setTimeout(abortAttempt, SILENCE_MS);
          for (const message of parser.push(value)) {
            if (signal.aborted) return;
            // After an API restart ids start again at 1: always keep the last one received.
            if (message.lastEventId !== "") lastEventId = message.lastEventId;
            onMessage(message);
          }
          retryMs = parser.retryMs ?? retryMs;
        }
      }
    } catch {
      // Network cut, silence or unmount: handled below.
    } finally {
      clearTimeout(watchdog);
      signal.removeEventListener("abort", abortAttempt);
      attempt.abort(); // releases the connection whatever the way out
    }
    if (signal.aborted) return;
    onStatus("reconnecting");
    const delay = backoffDelay(retryMs, failures);
    await wait(imposedDelay === null ? delay : Math.max(imposedDelay, delay), signal);
    failures += 1;
  }
}
