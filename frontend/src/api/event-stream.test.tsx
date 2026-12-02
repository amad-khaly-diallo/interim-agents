import { QueryClientProvider } from "@tanstack/react-query";
import { act, renderHook, waitFor } from "@testing-library/react";
import type { ReactNode } from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { session } from "../auth/session";
import { createQueryClient } from "../query-client";
import { json, mockApi } from "../test/utils";
import { backoffDelay, runEventStream, type StreamStatus } from "./event-stream";
import { BATCH_MS, resourcesFor, useEventStream } from "./use-event-stream";

const sse = (text: string, close: boolean) =>
  new Response(
    new ReadableStream({
      start(controller) {
        controller.enqueue(new TextEncoder().encode(text));
        if (close) controller.close();
      },
    }),
  );

describe("runEventStream", () => {
  beforeEach(() => void vi.useFakeTimers());
  afterEach(() => void vi.useRealTimers());

  it("reconnects with Last-Event-ID, then stops on a 401", async () => {
    const answers = [
      () => sse("retry: 10\n\nid: 8\nevent: missions.created\ndata: {}\n\n", true),
      () => json({ detail: "busy" }, 503),
      () => json({}, 401),
    ];
    const requests = mockApi({ "GET /events/stream": () => answers.shift()?.() ?? json({}, 500) });
    const statuses: StreamStatus[] = [];
    const onUnauthorized = vi.fn();
    const onMessage = vi.fn();
    const running = runEventStream({
      token: "jwt",
      signal: new AbortController().signal,
      onStatus: (status) => statuses.push(status),
      onUnauthorized,
      onMessage,
    });
    await vi.advanceTimersByTimeAsync(1_000);
    await running;
    expect(requests.map((request) => request.headers.get("Last-Event-ID"))).toEqual([
      null,
      "8",
      "8",
    ]);
    expect(requests[0]?.headers.get("Authorization")).toBe("Bearer jwt");
    expect(onMessage).toHaveBeenCalledTimes(1);
    expect(statuses).toEqual(["connecting", "live", "reconnecting", "reconnecting"]);
    expect(onUnauthorized).toHaveBeenCalledTimes(1);
  });

  it("stops when aborted during the wait", async () => {
    const requests = mockApi({ "GET /events/stream": () => json({}, 503) });
    const controller = new AbortController();
    const running = runEventStream({
      token: "jwt",
      signal: controller.signal,
      onStatus: () => {},
      onUnauthorized: () => {},
      onMessage: () => {},
    });
    await vi.advanceTimersByTimeAsync(10);
    controller.abort();
    await running;
    await vi.advanceTimersByTimeAsync(60_000);
    expect(requests).toHaveLength(1);
  });

  it("grows the delay up to a ceiling", () => {
    expect(backoffDelay(3000, 0, 1)).toBe(3000);
    expect(backoffDelay(3000, 2, 1)).toBe(12_000);
    expect(backoffDelay(3000, 50, 1)).toBe(30_000);
  });
});

describe("useEventStream", () => {
  function setup(stream: string) {
    mockApi({ "GET /events/stream": () => sse(stream, false) });
    session.start("jwt");
    const queryClient = createQueryClient();
    const invalidate = vi.spyOn(queryClient, "invalidateQueries");
    const wrapper = ({ children }: { children: ReactNode }) => (
      <QueryClientProvider client={queryClient}>{children}</QueryClientProvider>
    );
    return { invalidate, ...renderHook(() => useEventStream(), { wrapper }) };
  }

  it("groups a burst into one invalidation per resource", async () => {
    const burst = Array.from(
      { length: 30 },
      (_, i) => `id: ${i + 1}\nevent: agent_actions.created\ndata: {}\n\n`,
    ).join("");
    const { invalidate, result } = setup(`${burst}event: approvals.created\ndata: {}\n\n`);
    await waitFor(() => expect(result.current).toBe("live"));
    await new Promise((resolve) => setTimeout(resolve, BATCH_MS + 100));
    expect(invalidate.mock.calls).toEqual([
      [], // resynchronisation when the stream opens
      [{ queryKey: ["agent-actions"] }],
      [{ queryKey: ["approvals"] }],
    ]);
  });

  it("closes the stream when the page is hidden and reopens it when restored", async () => {
    const signals: (AbortSignal | null | undefined)[] = [];
    vi.stubGlobal("fetch", (_url: string, init?: RequestInit) => {
      signals.push(init?.signal);
      return Promise.resolve(sse("retry: 3000\n\n", false));
    });
    session.start("jwt");
    const queryClient = createQueryClient();
    renderHook(() => useEventStream(), {
      wrapper: ({ children }: { children: ReactNode }) => (
        <QueryClientProvider client={queryClient}>{children}</QueryClientProvider>
      ),
    });
    expect(signals).toHaveLength(1);
    act(() => void window.dispatchEvent(new Event("pagehide")));
    expect(signals[0]?.aborted).toBe(true);
    const restored = Object.assign(new Event("pageshow"), { persisted: true });
    act(() => void window.dispatchEvent(restored));
    await waitFor(() => expect(signals).toHaveLength(2));
    expect(signals[1]?.aborted).toBe(false);
  });

  it("closes the session on auth.expired", async () => {
    setup('event: auth.expired\ndata: {"type":"auth.expired"}\n\n');
    await waitFor(() => expect(session.getToken()).toBeNull());
  });

  it("ignores unknown event types", () => {
    expect(resourcesFor("constructor.x")).toEqual([]);
    expect(resourcesFor("interviews.created")).toContain("slots");
  });
});
