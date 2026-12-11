import { screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";
import type { KioskCommand } from "../api/kiosk-client";
import { installSpeech } from "../test/speech";
import { json, mockApi, renderApp } from "../test/utils";
import { kioskSession } from "./kiosk-session";

const TOKEN = "k".repeat(43);

const greet: KioskCommand = {
  id: 4,
  command: "greet",
  text: "Bonjour <b>Léa</b>, bienvenue chez I-Interim.",
  destination: null,
  created_at: "2026-12-11T09:00:00Z",
};
const guide: KioskCommand = {
  id: 5,
  command: "guide",
  text: "Suivez-moi, je vous accompagne vers la salle d'attente.",
  destination: "salle_attente",
  created_at: "2026-12-11T09:01:00Z",
};

async function openKiosk(handlers: Parameters<typeof mockApi>[0]) {
  const requests = mockApi(handlers);
  window.history.replaceState(null, "", `/kiosk#${TOKEN}`);
  const user = userEvent.setup();
  renderApp("/kiosk");
  await user.click(await screen.findByRole("button", { name: "Démarrer la borne" }));
  return requests;
}

const statusPosts = (requests: Request[]) =>
  requests.filter(({ method, url }) => method === "POST" && url.includes("/kiosk/commands/"));

describe("kiosk page", () => {
  it("says the kiosk is not configured without a token", async () => {
    mockApi({});
    renderApp("/kiosk");
    expect(await screen.findByRole("heading", { name: "Borne non configurée" })).toBeVisible();
    expect(screen.queryByRole("button", { name: "Démarrer la borne" })).not.toBeInTheDocument();
  });

  it("shows, speaks, then reports each command, one at a time", async () => {
    const { spoken } = installSpeech("end");
    const requests = await openKiosk({
      "GET /kiosk/commands": () => json([greet, guide]),
      "POST /kiosk/commands/4/status": () => json({ id: 4, status: "done", completed_at: null }),
      // Already handled elsewhere: ignored in silence.
      "POST /kiosk/commands/5/status": () => json({ detail: "no longer pending" }, 409),
    });
    expect(window.location.hash).toBe("");
    expect(sessionStorage.getItem("interim.kiosk.token")).toBe(TOKEN);

    // Plain text: the markup of the API is shown as it is, never interpreted.
    expect(await screen.findByText(greet.text)).toBeVisible();
    expect(document.querySelector("b")).toBeNull();
    await waitFor(() => expect(statusPosts(requests)).toHaveLength(1));
    expect(await statusPosts(requests)[0]?.json()).toEqual({ status: "done" });

    expect(await screen.findByText(guide.text, {}, { timeout: 3_000 })).toBeVisible();
    expect(screen.getByText("La salle d'attente")).toBeVisible();
    await waitFor(() => expect(statusPosts(requests)).toHaveLength(2));
    expect(spoken.map(({ text }) => text)).toEqual([greet.text, guide.text]);
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();

    for (const request of requests) {
      expect(request.headers.get("Authorization")).toBeNull();
      expect(request.url).not.toContain(TOKEN);
      if (request.url.includes("/kiosk/")) {
        expect(request.headers.get("X-Kiosk-Token")).toBe(TOKEN);
      }
    }
    // Stream first, then the rereading.
    const paths = requests.map(({ url }) => new URL(url).pathname);
    expect(paths.indexOf("/kiosk/stream")).toBeLessThan(paths.indexOf("/kiosk/commands"));
  });

  it("reconnects after the hourly stream.reconnect and rereads the pending commands", async () => {
    const { spoken } = installSpeech("end");
    const reconnect = 'retry: 10\n\nevent: stream.reconnect\ndata: {"type":"stream.reconnect"}\n\n';
    const streams = [
      () =>
        new Response(
          new ReadableStream({
            start(controller) {
              controller.enqueue(new TextEncoder().encode(reconnect));
              controller.close(); // the API closes the stream after 1 h
            },
          }),
        ),
      () => new Response(new ReadableStream()), // stays open
    ];
    // A command created while the kiosk was reconnecting: only the rereading knows it.
    const pending = [[], [greet]];
    const requests = await openKiosk({
      "GET /kiosk/stream": () => streams.shift()?.() ?? json({}, 500),
      "GET /kiosk/commands": () => json(pending.shift() ?? [greet]),
      "POST /kiosk/commands/4/status": () => json({ id: 4, status: "done", completed_at: null }),
    });
    expect(await screen.findByText(greet.text)).toBeVisible();
    expect(screen.getByRole("status")).toHaveTextContent("Connectée");
    const paths = requests
      .filter(({ method }) => method === "GET")
      .map(({ url }) => new URL(url).pathname);
    expect(paths).toEqual(["/kiosk/stream", "/kiosk/commands", "/kiosk/stream", "/kiosk/commands"]);
    expect(requests.every((request) => request.headers.get("Last-Event-ID") === null)).toBe(true);
    await waitFor(() => expect(statusPosts(requests)).toHaveLength(1));
    expect(spoken).toHaveLength(1);
  });

  it("shows the not configured screen when the token is refused", async () => {
    installSpeech("end");
    await openKiosk({
      "GET /kiosk/stream": () => json({ detail: "Invalid" }, 401),
      "GET /kiosk/commands": () => json({ detail: "Invalid" }, 401),
    });
    expect(await screen.findByRole("heading", { name: "Borne non configurée" })).toBeVisible();
    expect(screen.getByText(/a été refusé/)).toBeVisible();
    expect(kioskSession.get().token).toBeNull();
    expect(sessionStorage.getItem("interim.kiosk.token")).toBeNull();
  });
});
