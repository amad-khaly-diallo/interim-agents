import { useQueryClient } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import { session, useToken } from "../auth/session";
import { runEventStream, type StreamStatus } from "./event-stream";
import type { Resource } from "./queries";

/**
 * Event type prefix (`events.publish` in backend/app) -> queries to refetch. Includes side
 * effects the API does not announce: deleting a candidate also scrubs approvals and the journal.
 */
const INVALIDATIONS: Record<string, readonly Resource[]> = {
  candidates: ["candidates", "approvals", "agent-actions"],
  candidate_messages: ["approvals"],
  clients: ["clients"],
  missions: ["missions", "applications"],
  applications: ["applications"],
  interviews: ["interviews", "applications", "slots"],
  slots: ["slots"],
  approvals: ["approvals"],
  agent_actions: ["agent-actions"],
  robot_commands: ["robot-commands"],
};

export function resourcesFor(eventType: string): readonly Resource[] {
  const prefix = eventType.split(".", 1)[0] ?? "";
  return Object.hasOwn(INVALIDATIONS, prefix) ? (INVALIDATIONS[prefix] ?? []) : [];
}

/** An agent run produces bursts of events: at most one refetch per resource per window. */
export const BATCH_MS = 400;

/**
 * Keeps the query cache fresh while the dashboard is open. Mount it once (AppLayout).
 * The content of the events is never displayed: they only say what to refetch.
 */
export function useEventStream(): StreamStatus {
  const queryClient = useQueryClient();
  const token = useToken();
  const [status, setStatus] = useState<StreamStatus>("connecting");

  const [generation, setGeneration] = useState(0);

  // A page kept in the back/forward cache would keep its stream open, and browsers allow only 6
  // HTTP/1.1 connections per host: a few reloads would block every request. Close it on the way
  // out, reopen it if the page is restored.
  useEffect(() => {
    const restart = (event: PageTransitionEvent) => {
      if (event.persisted) setGeneration((current) => current + 1);
    };
    window.addEventListener("pageshow", restart);
    return () => window.removeEventListener("pageshow", restart);
  }, []);

  useEffect(() => {
    if (token === null) return;
    const controller = new AbortController();
    const close = () => controller.abort();
    window.addEventListener("pagehide", close);
    const pending = new Set<Resource>();
    let timer: ReturnType<typeof setTimeout> | undefined;

    const flush = () => {
      timer = undefined;
      for (const resource of pending) void queryClient.invalidateQueries({ queryKey: [resource] });
      pending.clear();
    };

    void runEventStream({
      token,
      signal: controller.signal,
      onStatus: (next) => {
        if (controller.signal.aborted) return;
        setStatus(next);
        // The API only remembers its last 200 events: resynchronise at every (re)connection.
        if (next === "live") void queryClient.invalidateQueries();
      },
      onUnauthorized: () => session.expire(token),
      onMessage: ({ event }) => {
        if (event === "auth.expired") {
          session.expire(token);
          return;
        }
        resourcesFor(event).forEach((resource) => pending.add(resource));
        if (pending.size > 0) timer ??= setTimeout(flush, BATCH_MS);
      },
    });

    return () => {
      close();
      window.removeEventListener("pagehide", close);
      clearTimeout(timer);
    };
  }, [queryClient, token, generation]);

  return status;
}
