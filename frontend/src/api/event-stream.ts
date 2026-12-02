/**
 * `GET /events/stream` read with fetch(): the browser's EventSource cannot send an Authorization
 * header, and the token must never be in a URL. Reconnects until aborted or refused (401).
 */
import { API_BASE_URL } from "./client";
import { SseParser, type SseMessage } from "./sse";

export type StreamStatus = "connecting" | "live" | "reconnecting";

const DEFAULT_RETRY_MS = 3_000;
const MAX_RETRY_MS = 30_000;
/** The API sends a heartbeat every 15 s: three missed ones mean a dead connection. */
const SILENCE_MS = 45_000;

interface StreamOptions {
  token: string;
  signal: AbortSignal;
  onMessage: (message: SseMessage) => void;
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

export async function runEventStream(options: StreamOptions): Promise<void> {
  const { token, signal, onMessage, onStatus, onUnauthorized } = options;
  let lastEventId = "";
  let retryMs = DEFAULT_RETRY_MS;
  let failures = 0;

  onStatus("connecting");
  while (!signal.aborted) {
    const attempt = new AbortController();
    const abortAttempt = () => attempt.abort();
    signal.addEventListener("abort", abortAttempt);
    let watchdog = setTimeout(abortAttempt, SILENCE_MS);
    try {
      const headers: Record<string, string> = {
        Accept: "text/event-stream",
        Authorization: `Bearer ${token}`,
      };
      if (lastEventId !== "") headers["Last-Event-ID"] = lastEventId;
      const response = await globalThis.fetch(`${API_BASE_URL}/events/stream`, {
        headers,
        signal: attempt.signal,
        cache: "no-store",
        credentials: "omit",
      });
      if (response.status === 401) {
        onUnauthorized();
        return;
      }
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
    await wait(backoffDelay(retryMs, failures), signal);
    failures += 1;
  }
}
