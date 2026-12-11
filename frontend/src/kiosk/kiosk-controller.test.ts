import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { ApiError } from "../api/errors";
import type { KioskCommand } from "../api/kiosk-client";
import type { StreamStatus } from "../api/kiosk-stream";
import { installSpeech } from "../test/speech";
import {
  DISPLAY_MS,
  FAILED_HOLD_MS,
  KioskController,
  readingTimeMs,
  RESYNC_MS,
  type KioskDeps,
} from "./kiosk-controller";
import { speak, speechTimeoutMs } from "./speech";

const command = (id: number, overrides: Partial<KioskCommand> = {}): KioskCommand => ({
  id,
  command: "announce",
  text: `Annonce ${id}`,
  destination: null,
  created_at: "2026-12-11T09:00:00Z",
  ...overrides,
});

/** Speech under the test's control: each sentence ends when the test says so. */
function setup(overrides: Partial<KioskDeps> = {}) {
  const sentences: { text: string; end: (outcome: "spoken" | "failed") => void }[] = [];
  const stream: {
    status?: (status: StreamStatus) => void;
    command?: (command: KioskCommand) => void;
  } = {};
  const deps: KioskDeps = {
    fetchPending: vi.fn(() => Promise.resolve<KioskCommand[]>([])),
    report: vi.fn(() => Promise.resolve("recorded" as const)),
    speak: (text) => new Promise((resolve) => sentences.push({ text, end: resolve })),
    speechSupported: () => true,
    cancelSpeech: vi.fn(),
    runStream: ({ onStatus, onCommand }) => {
      stream.status = onStatus;
      stream.command = onCommand;
      return new Promise(() => {});
    },
    onUnauthorized: vi.fn(),
    ...overrides,
  };
  const controller = new KioskController(deps);
  controller.start();
  return { controller, deps, sentences, stream };
}

const flush = () => vi.advanceTimersByTimeAsync(0);

describe("kiosk controller", () => {
  beforeEach(() => void vi.useFakeTimers());
  afterEach(() => void vi.useRealTimers());

  it("rereads once the stream is open, and handles each id once", async () => {
    const fetchPending = vi.fn(() => Promise.resolve([command(1), command(2)]));
    const { controller, deps, sentences, stream } = setup({ fetchPending });
    stream.status?.("connecting");
    expect(fetchPending).not.toHaveBeenCalled(); // the stream must be open first
    stream.status?.("live");
    await flush();
    expect(fetchPending).toHaveBeenCalledOnce();
    // The stream repeats what the rereading returned: each id is played once.
    stream.command?.(command(2));
    stream.command?.(command(3));
    stream.command?.(command(1));

    for (const expected of ["Annonce 1", "Annonce 2", "Annonce 3"]) {
      await vi.advanceTimersByTimeAsync(2_000);
      expect(sentences.at(-1)?.text).toBe(expected);
      sentences.at(-1)?.end("spoken");
    }
    await vi.advanceTimersByTimeAsync(2_000);
    expect(sentences).toHaveLength(3);
    expect(vi.mocked(deps.report).mock.calls).toEqual([
      [1, "done"],
      [2, "done"],
      [3, "done"],
    ]);
    controller.stop();
  });

  it("plays one command at a time and reports done after the speech only", async () => {
    const { controller, deps, sentences, stream } = setup();
    stream.command?.(command(1));
    stream.command?.(command(2));
    await flush();
    expect(sentences.map(({ text }) => text)).toEqual(["Annonce 1"]);
    expect(controller.getView()).toMatchObject({ current: command(1), speaking: true });
    await vi.advanceTimersByTimeAsync(60_000);
    expect(sentences).toHaveLength(1); // still speaking: the second one waits
    expect(deps.report).not.toHaveBeenCalled();

    sentences[0]?.end("spoken");
    await flush();
    expect(deps.report).toHaveBeenCalledExactlyOnceWith(1, "done");
    expect(controller.getView().speaking).toBe(false);
    await vi.advanceTimersByTimeAsync(2_000);
    expect(sentences.map(({ text }) => text)).toEqual(["Annonce 1", "Annonce 2"]);
    controller.stop();
  });

  it("reports a speech failure but keeps the text on screen for a while", async () => {
    const { controller, deps, sentences, stream } = setup();
    stream.command?.(command(1));
    stream.command?.(command(2));
    await flush();
    sentences[0]?.end("failed");
    await flush();
    expect(deps.report).toHaveBeenCalledWith(1, "failed");
    await vi.advanceTimersByTimeAsync(FAILED_HOLD_MS - 100);
    expect(controller.getView().current?.id).toBe(1);
    expect(sentences).toHaveLength(1);
    await vi.advanceTimersByTimeAsync(200);
    expect(sentences).toHaveLength(2);
    controller.stop();
  });

  it("clears the text about 15 s after it appeared", async () => {
    const { controller, sentences, stream } = setup();
    stream.command?.(command(1));
    await flush();
    await vi.advanceTimersByTimeAsync(3_000);
    sentences[0]?.end("spoken");
    await vi.advanceTimersByTimeAsync(DISPLAY_MS - 3_000 - 100);
    expect(controller.getView().current?.id).toBe(1);
    await vi.advanceTimersByTimeAsync(200);
    expect(controller.getView().current).toBeNull();
    controller.stop();
  });

  it("goes back to the welcome screen on idle", async () => {
    const { controller, deps, sentences, stream } = setup();
    stream.command?.(command(1));
    await flush();
    sentences[0]?.end("spoken");
    stream.command?.(command(2, { command: "idle", text: "" }));
    await vi.advanceTimersByTimeAsync(2_000);
    expect(controller.getView().current).toBeNull();
    expect(deps.report).toHaveBeenLastCalledWith(2, "done");
    expect(sentences).toHaveLength(1);
    controller.stop();
  });

  it("only displays when the browser cannot speak, then reports done", async () => {
    const { controller, deps, sentences, stream } = setup({ speechSupported: () => false });
    stream.command?.(command(1));
    await flush();
    expect(controller.getView()).toMatchObject({ current: command(1), speaking: false });
    await vi.advanceTimersByTimeAsync(readingTimeMs("Annonce 1") - 100);
    expect(deps.report).not.toHaveBeenCalled();
    await vi.advanceTimersByTimeAsync(200);
    expect(deps.report).toHaveBeenCalledWith(1, "done");
    expect(sentences).toHaveLength(0);
    controller.stop();
  });

  it("retries a lost report, and rereads periodically while the stream is down", async () => {
    const report = vi
      .fn<KioskDeps["report"]>()
      .mockRejectedValueOnce(new ApiError(0))
      .mockResolvedValue("ignored");
    const { controller, deps, sentences, stream } = setup({ report });
    stream.status?.("reconnecting");
    stream.command?.(command(1));
    await flush();
    sentences[0]?.end("spoken");
    await vi.advanceTimersByTimeAsync(2_500);
    expect(report).toHaveBeenCalledTimes(2);
    expect(deps.fetchPending).not.toHaveBeenCalled();
    await vi.advanceTimersByTimeAsync(RESYNC_MS);
    expect(deps.fetchPending).toHaveBeenCalledOnce();
    controller.stop();
  });
});

describe("speech", () => {
  beforeEach(() => void vi.useFakeTimers());
  afterEach(() => void vi.useRealTimers());

  it("speaks in French and resolves at the end of the sentence", async () => {
    const { spoken } = installSpeech("end");
    const outcome = speak("Bonjour");
    await vi.advanceTimersByTimeAsync(20);
    await expect(outcome).resolves.toBe("spoken");
    expect(spoken[0]).toMatchObject({ text: "Bonjour", lang: "fr-FR" });
    expect(spoken[0]?.voice).toMatchObject({ lang: "fr-FR" });
  });

  it("reports an error of the synthesis", async () => {
    installSpeech("error");
    const outcome = speak("Bonjour");
    await vi.advanceTimersByTimeAsync(20);
    await expect(outcome).resolves.toBe("failed");
  });

  it("does not wait forever when onend never comes", async () => {
    installSpeech("never");
    let outcome: string | null = null;
    void speak("Bonjour").then((value) => (outcome = value));
    await vi.advanceTimersByTimeAsync(speechTimeoutMs("Bonjour") - 1);
    expect(outcome).toBeNull();
    await vi.advanceTimersByTimeAsync(1);
    expect(outcome).toBe("spoken");
  });

  it("says when speech is not available", async () => {
    await expect(speak("Bonjour")).resolves.toBe("unsupported");
  });
});
