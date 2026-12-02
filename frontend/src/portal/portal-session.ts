/**
 * The candidate's access token: in memory and in sessionStorage (gone when the tab closes), under
 * its own key. Unrelated to the dashboard session. Never in a query string, a log or a query key.
 */
import { useSyncExternalStore } from "react";

const STORAGE_KEY = "interim.portal.token";
/** What the API issues (`secrets.token_urlsafe(32)`), with some margin. */
const TOKEN_FORMAT = /^[\w-]{20,200}$/;

interface PortalSession {
  token: string | null;
  /** Why there is no token any more. */
  ended: "invalid" | "left" | null;
  /** Changes with the token: identifies the cached data without containing the token. */
  generation: number;
}

/** Storage may be blocked by the browser: the token then only lives in memory. */
function storage(action: (store: Storage) => string | null | void): string | null {
  try {
    return action(sessionStorage) ?? null;
  } catch {
    return null;
  }
}

let current: PortalSession = {
  token: storage((store) => store.getItem(STORAGE_KEY)),
  ended: null,
  generation: 0,
};
const listeners = new Set<() => void>();

function set(token: string | null, ended: PortalSession["ended"]) {
  current = { token, ended, generation: current.generation + 1 };
  storage((store) =>
    token === null ? store.removeItem(STORAGE_KEY) : store.setItem(STORAGE_KEY, token),
  );
  listeners.forEach((listener) => listener());
}

export const portalSession = {
  get: (): PortalSession => current,

  start: (token: string) => set(token, null),

  leave: () => set(null, "left"),

  /** A late 401 about an older token must not drop the link opened since. */
  refuse(token: string) {
    if (current.token === token) set(null, "invalid");
  },

  /**
   * Personal link (`/portal/suivi#<token>`): a fragment is never sent to a server. It is removed
   * from the address bar and the history at once.
   */
  readLink: (): void => {
    const fragment = window.location.hash.slice(1);
    if (fragment === "") return;
    const { pathname, search } = window.location;
    window.history.replaceState(window.history.state, "", pathname + search);
    if (TOKEN_FORMAT.test(fragment)) set(fragment, null);
    // A malformed link must not erase a valid token: it could not be recovered.
    else if (current.token === null) set(null, "invalid");
  },

  subscribe: (listener: () => void): (() => void) => {
    listeners.add(listener);
    return () => listeners.delete(listener);
  },
};

export const personalLink = (token: string) => `${window.location.origin}/portal/suivi#${token}`;

export function usePortalSession(): PortalSession {
  return useSyncExternalStore(portalSession.subscribe, portalSession.get);
}
