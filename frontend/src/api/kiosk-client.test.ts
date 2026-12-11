import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { session } from "../auth/session";
import { kioskSession } from "../kiosk/kiosk-session";
import { json, mockApi } from "../test/utils";
import {
  fetchPendingCommands,
  parseKioskEvent,
  reportCommandStatus,
  type KioskCommand,
} from "./kiosk-client";
import { runKioskStream } from "./kiosk-stream";
import { ApiError } from "./errors";

const TOKEN = "k".repeat(43);
const command = (overrides: Partial<KioskCommand> = {}): KioskCommand => ({
  id: 4,
  command: "greet",
  text: "Bonjour Léa, bienvenue chez I-Interim.",
  destination: null,
  created_at: "2026-12-11T09:00:00Z",
  ...overrides,
});

describe("kiosk session", () => {
  it("reads the token in the fragment, then removes it from the URL", () => {
    window.history.replaceState(null, "", `/kiosk#${TOKEN}`);
    kioskSession.readLink();
    expect(window.location.hash).toBe("");
    expect(window.location.pathname).toBe("/kiosk");
    expect(kioskSession.get()).toEqual({ token: TOKEN, ended: null });
    expect(sessionStorage.getItem("interim.kiosk.token")).toBe(TOKEN);
  });

  it("refuses a malformed fragment without keeping it", () => {
    window.history.replaceState(null, "", "/kiosk#court");
    kioskSession.readLink();
    expect(window.location.hash).toBe("");
    expect(kioskSession.get()).toEqual({ token: null, ended: "invalid" });
  });
});

describe("kiosk client", () => {
  beforeEach(() => {
    session.start("dashboard-jwt"); // a dashboard session in the same tab must never leak
    kioskSession.start(TOKEN);
  });

  it("sends X-Kiosk-Token only, never Authorization", async () => {
    const requests = mockApi({ "GET /kiosk/commands": () => json([command()]) });
    await expect(fetchPendingCommands()).resolves.toEqual([command()]);
    expect(requests[0]?.headers.get("X-Kiosk-Token")).toBe(TOKEN);
    expect(requests[0]?.headers.get("Authorization")).toBeNull();
    expect(requests[0]?.url).not.toContain(TOKEN);
  });

  it("drops the token on a 401", async () => {
    mockApi({ "GET /kiosk/commands": () => json({ detail: "Invalid" }, 401) });
    await expect(fetchPendingCommands()).rejects.toBeInstanceOf(ApiError);
    expect(kioskSession.get()).toEqual({ token: null, ended: "invalid" });
  });

  it("ignores a 409 (already handled or expired) in silence", async () => {
    const requests = mockApi({
      "POST /kiosk/commands/4/status": () => json({ detail: "no longer pending" }, 409),
    });
    await expect(reportCommandStatus(4, "done")).resolves.toBe("ignored");
    expect(await requests[0]?.json()).toEqual({ status: "done" });
    expect(requests[0]?.headers.get("Authorization")).toBeNull();
  });

  it("reports other failures", async () => {
    mockApi({ "POST /kiosk/commands/4/status": () => json({}, 500) });
    await expect(reportCommandStatus(4, "failed")).rejects.toMatchObject({ status: 500 });
  });

  it("checks every field of a stream event", () => {
    const event = (data: unknown) => JSON.stringify({ type: "x", at: "", data });
    expect(parseKioskEvent(event(command({ destination: "accueil" })))).toEqual(
      command({ destination: "accueil" }),
    );
    expect(parseKioskEvent(event({ ...command(), command: "dance" }))).toBeNull();
    expect(parseKioskEvent(event({ ...command(), id: "4" }))).toBeNull();
    expect(parseKioskEvent(event({ ...command(), destination: "toit" }))?.destination).toBeNull();
    expect(parseKioskEvent("not json")).toBeNull();
  });
});

describe("kiosk stream", () => {
  beforeEach(() => void vi.useFakeTimers());
  afterEach(() => void vi.useRealTimers());

  it("authenticates with X-Kiosk-Token, never replays, and stops on a 401", async () => {
    const created = `id: 9\nevent: robot_commands.created\ndata: ${JSON.stringify({
      type: "robot_commands.created",
      at: "",
      data: command({ id: 9 }),
    })}\n\nevent: robot_commands.updated\ndata: {}\n\n`;
    const answers = [
      () =>
        new Response(
          new ReadableStream({
            start(controller) {
              controller.enqueue(new TextEncoder().encode(created));
              controller.close();
            },
          }),
        ),
      () => json({}, 401),
    ];
    const requests = mockApi({ "GET /kiosk/stream": () => answers.shift()?.() ?? json({}, 500) });
    const onCommand = vi.fn();
    const onUnauthorized = vi.fn();
    const running = runKioskStream({
      token: TOKEN,
      signal: new AbortController().signal,
      onCommand,
      onStatus: () => {},
      onUnauthorized,
    });
    await vi.advanceTimersByTimeAsync(5_000);
    await running;
    expect(onCommand).toHaveBeenCalledExactlyOnceWith(command({ id: 9 }));
    expect(onUnauthorized).toHaveBeenCalledOnce();
    expect(requests).toHaveLength(2);
    for (const request of requests) {
      expect(request.headers.get("X-Kiosk-Token")).toBe(TOKEN);
      expect(request.headers.get("Authorization")).toBeNull();
      expect(request.headers.get("Last-Event-ID")).toBeNull();
    }
  });
});
