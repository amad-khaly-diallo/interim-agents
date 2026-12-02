/**
 * Dashboard session: the JWT lives in sessionStorage (gone when the tab closes), never in a URL
 * nor in a log. Plain module rather than a React context, because the API client needs it too.
 */
import { useSyncExternalStore } from "react";

const STORAGE_KEY = "interim.token";

export type SessionEndReason = "expired" | "logout";

let endReason: SessionEndReason | null = null;
const listeners = new Set<() => void>();

function notify() {
  listeners.forEach((listener) => listener());
}

export const session = {
  getToken: (): string | null => sessionStorage.getItem(STORAGE_KEY),

  getEndReason: (): SessionEndReason | null => endReason,

  start(token: string) {
    endReason = null;
    sessionStorage.setItem(STORAGE_KEY, token);
    notify();
  },

  end(reason: SessionEndReason) {
    endReason = reason;
    sessionStorage.removeItem(STORAGE_KEY);
    notify();
  },

  /** A late 401 about an older token must not close a session opened since. */
  expire(token: string) {
    if (session.getToken() === token) session.end("expired");
  },

  subscribe: (listener: () => void): (() => void) => {
    listeners.add(listener);
    return () => listeners.delete(listener);
  },
};

export function useToken(): string | null {
  return useSyncExternalStore(session.subscribe, session.getToken);
}
