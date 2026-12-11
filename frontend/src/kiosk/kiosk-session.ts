/**
 * The kiosk's shared token: in memory and in sessionStorage (gone when the tab closes), under its
 * own key. Unrelated to the dashboard session and to the candidate portal.
 * Never in a query string, a log or a query key.
 */
import { useSyncExternalStore } from "react";

const STORAGE_KEY = "interim.kiosk.token";
/** KIOSK_TOKEN: 32 characters at least (backend/app/config.py), printable ASCII for a header. */
const TOKEN_FORMAT = /^[\x21-\x7e]{32,512}$/;

export interface KioskSession {
  token: string | null;
  /** Why there is no token: refused by the API (401) or malformed link. */
  ended: "invalid" | null;
}

function storage(action: (store: Storage) => string | null | void): string | null {
  try {
    return action(sessionStorage) ?? null;
  } catch {
    return null; // storage blocked: the token only lives in memory
  }
}

let current: KioskSession = { token: storage((store) => store.getItem(STORAGE_KEY)), ended: null };
const listeners = new Set<() => void>();

function set(token: string | null, ended: KioskSession["ended"]) {
  current = { token, ended };
  storage((store) =>
    token === null ? store.removeItem(STORAGE_KEY) : store.setItem(STORAGE_KEY, token),
  );
  listeners.forEach((listener) => listener());
}

function decode(fragment: string): string | null {
  try {
    return decodeURIComponent(fragment);
  } catch {
    return null;
  }
}

export const kioskSession = {
  get: (): KioskSession => current,

  start: (token: string) => set(token, null),

  clear: () => set(null, null),

  /** A late 401 about an older token must not drop the one configured since. */
  refuse(token: string) {
    if (current.token === token) set(null, "invalid");
  },

  /**
   * `/kiosk#<token>`: a fragment is never sent to a server. It is removed from the address bar
   * and the history at once.
   */
  readLink: (): void => {
    const fragment = window.location.hash.slice(1);
    if (fragment === "") return;
    const { pathname, search } = window.location;
    window.history.replaceState(window.history.state, "", pathname + search);
    const token = decode(fragment);
    if (token !== null && TOKEN_FORMAT.test(token)) set(token, null);
    else if (current.token === null) set(null, "invalid");
  },

  subscribe: (listener: () => void): (() => void) => {
    listeners.add(listener);
    return () => listeners.delete(listener);
  },
};

export function useKioskSession(): KioskSession {
  return useSyncExternalStore(kioskSession.subscribe, kioskSession.get);
}
