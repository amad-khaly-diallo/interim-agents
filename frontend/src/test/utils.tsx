import { QueryClientProvider } from "@tanstack/react-query";
import { render } from "@testing-library/react";
import { MemoryRouter } from "react-router";
import { vi } from "vitest";
import { App } from "../App";
// Loaded now: the lazy routes of App then resolve at once, whatever the speed of the machine.
import "../DashboardApp";
import "../portal/PortalApp";
import "../kiosk/KioskApp";
import type { AgentAction, Application, Approval, Candidate } from "../api/queries";
import { createQueryClient } from "../query-client";

export const json = (body: unknown, status = 200, headers: Record<string, string> = {}) =>
  new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json", ...headers },
  });

type Handler = (request: Request, url: URL) => Response | Promise<Response>;

/**
 * Replaces the network. Keys are "METHOD /path"; an unknown list is empty, and the event streams
 * (dashboard, kiosk) stay open and silent unless a test handles them.
 */
export function mockApi(handlers: Record<string, Handler> = {}): Request[] {
  const requests: Request[] = [];
  vi.stubGlobal("fetch", async (input: RequestInfo | URL, init?: RequestInit) => {
    const request =
      input instanceof Request ? input : new Request(input, { headers: init?.headers });
    requests.push(request.clone());
    const url = new URL(request.url);
    const handler = handlers[`${request.method} ${url.pathname}`];
    if (handler) return handler(request, url);
    if (url.pathname === "/events/stream" || url.pathname === "/kiosk/stream") {
      return new Response(new ReadableStream(), { status: 200 });
    }
    return /\/\d+$/.test(url.pathname) ? json({ detail: "Not found" }, 404) : json([]);
  });
  return requests;
}

export function renderApp(path: string) {
  const queryClient = createQueryClient();
  render(
    <QueryClientProvider client={queryClient}>
      <MemoryRouter initialEntries={[path]}>
        <App />
      </MemoryRouter>
    </QueryClientProvider>,
  );
  return queryClient;
}

const NOW = "2026-12-01T09:00:00Z";

export const candidate = (overrides: Partial<Candidate> = {}): Candidate => ({
  id: 7,
  first_name: "Alice",
  last_name: "Martin",
  email: "alice.martin@example.com",
  phone: null,
  city: "Évry",
  skills: ["Cariste"],
  certifications: [],
  availability: null,
  cv_text: "CV",
  status: "new",
  created_at: NOW,
  updated_at: NOW,
  ...overrides,
});

export const application = (overrides: Partial<Application> = {}): Application => ({
  id: 3,
  candidate_id: 7,
  mission_id: 5,
  score: 40,
  score_explanation: "Profil partiel.",
  status: "pending",
  created_by: "agent:recruiter",
  booking_invited_at: null,
  booking_invited_by: null,
  booking_invitation_used_at: null,
  created_at: NOW,
  updated_at: NOW,
  ...overrides,
});

export const approval = (overrides: Partial<Approval> = {}): Approval => ({
  id: 12,
  agent: "followup",
  action_type: "send_candidate_message",
  payload_json: { candidate_id: 7, text: "Bonjour,\nêtes-vous disponible lundi ?" },
  summary: "Envoyer un message de 38 caractères à Candidat n°7 (Alice Martin).",
  status: "pending",
  decided_by: null,
  decided_at: null,
  decision_note: null,
  result_json: null,
  created_at: NOW,
  updated_at: NOW,
  ...overrides,
});

export const agentAction = (overrides: Partial<AgentAction> = {}): AgentAction => ({
  id: 99,
  agent: "followup",
  tool: "send_candidate_message",
  method: "POST",
  path: "/candidates/7/messages",
  input_json: { text: "Bonjour" },
  output_json: { approval_id: 12 },
  status_code: 202,
  status: "pending_approval",
  duration_ms: 1240,
  tokens: null,
  approval_id: 12,
  created_at: NOW,
  ...overrides,
});
