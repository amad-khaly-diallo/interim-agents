/**
 * Brain of the reception kiosk, outside React so that it can be tested with fake timers.
 *
 * - Commands arrive by the stream and by rereading `GET /kiosk/commands` (at every connection,
 *   and every 30 s while the stream is down). Both are merged and deduplicated by id.
 * - One command at a time, oldest first: shown, spoken, then reported `done` (or `failed`).
 * - The text leaves the screen ~15 s after it appeared: nothing stays displayed for the next
 *   visitor. It is not a cache: the commands are a queue the kiosk consumes, not server data to
 *   keep fresh, hence no TanStack Query here.
 */
import { ApiError } from "../api/errors";
import type { KioskCommand, ReportOutcome } from "../api/kiosk-client";
import type { StreamStatus } from "../api/kiosk-stream";
import type { SpeechOutcome } from "./speech";

export interface KioskView {
  connection: StreamStatus;
  /** Command on screen; null = welcome screen. */
  current: KioskCommand | null;
  speaking: boolean;
}

export interface KioskDeps {
  fetchPending: (signal: AbortSignal) => Promise<KioskCommand[]>;
  report: (id: number, status: "done" | "failed") => Promise<ReportOutcome>;
  speak: (text: string) => Promise<SpeechOutcome>;
  speechSupported: () => boolean;
  cancelSpeech: () => void;
  runStream: (options: {
    signal: AbortSignal;
    onCommand: (command: KioskCommand) => void;
    onStatus: (status: StreamStatus) => void;
    onUnauthorized: () => void;
  }) => Promise<void>;
  onUnauthorized: () => void;
}

/** How long a text stays on screen, from the moment it appears. */
export const DISPLAY_MS = 15_000;
/** At least this long after the end of speech, even for a long announcement. */
const MIN_AFTER_SPEECH_MS = 4_000;
/** After a speech failure, the text stays this long before the next command. */
export const FAILED_HOLD_MS = 5_000;
/** Pause between two commands, so that the first one can be read. */
export const BETWEEN_MS = 1_500;
/** Without speech: time to read before reporting `done`. */
export const readingTimeMs = (text: string) => Math.min(12_000, Math.max(4_000, text.length * 60));
/** Rereading while the stream is down. */
export const RESYNC_MS = 30_000;
const RESYNC_RETRY_MS = 5_000;
const REPORT_ATTEMPTS = 3;
const REPORT_RETRY_MS = 2_000;
const MAX_KNOWN_IDS = 1_000;

export class KioskController {
  private view: KioskView = { connection: "connecting", current: null, speaking: false };
  private readonly listeners = new Set<() => void>();
  private readonly queue: KioskCommand[] = [];
  /** Ids queued or already handled: the stream and the rereading overlap. */
  private readonly known = new Set<number>();
  private readonly controller = new AbortController();
  private readonly timers = new Set<ReturnType<typeof setTimeout>>();
  private clearTimer: ReturnType<typeof setTimeout> | undefined;
  private resyncTimer: ReturnType<typeof setTimeout> | undefined;
  private busy = false;

  constructor(private readonly deps: KioskDeps) {}

  getView = (): KioskView => this.view;

  subscribe = (listener: () => void): (() => void) => {
    this.listeners.add(listener);
    return () => this.listeners.delete(listener);
  };

  private get stopped() {
    return this.controller.signal.aborted;
  }

  private setView(patch: Partial<KioskView>) {
    if (this.stopped) return;
    this.view = { ...this.view, ...patch };
    this.listeners.forEach((listener) => listener());
  }

  start(): void {
    void this.deps.runStream({
      signal: this.controller.signal,
      onCommand: (command) => this.receive([command]),
      onStatus: (status) => {
        this.setView({ connection: status });
        // Opened first, reread second: no command can fall between the two.
        if (status === "live") void this.resync();
        else this.scheduleResync(RESYNC_MS);
      },
      onUnauthorized: () => this.deps.onUnauthorized(),
    });
  }

  stop(): void {
    this.controller.abort();
    this.timers.forEach(clearTimeout);
    this.timers.clear();
    clearTimeout(this.clearTimer);
    clearTimeout(this.resyncTimer);
    this.deps.cancelSpeech();
  }

  /** Adds unknown commands to the queue, oldest first. */
  receive(commands: KioskCommand[]): void {
    if (this.stopped) return;
    for (const command of commands) {
      if (this.known.has(command.id)) continue;
      this.known.add(command.id);
      this.queue.push(command);
    }
    while (this.known.size > MAX_KNOWN_IDS) {
      const oldest = this.known.values().next().value;
      if (oldest === undefined) break;
      this.known.delete(oldest);
    }
    this.queue.sort((a, b) => a.id - b.id);
    void this.pump();
  }

  private async resync(): Promise<void> {
    clearTimeout(this.resyncTimer);
    if (this.stopped) return;
    try {
      this.receive(await this.deps.fetchPending(this.controller.signal));
      if (this.view.connection !== "live") this.scheduleResync(RESYNC_MS);
    } catch (error) {
      if (this.stopped) return;
      if (error instanceof ApiError && error.status === 401) return; // session refused
      const retryAfter =
        error instanceof ApiError && error.retryAfterSeconds !== null
          ? error.retryAfterSeconds * 1_000
          : 0;
      this.scheduleResync(Math.max(RESYNC_RETRY_MS, retryAfter));
    }
  }

  private scheduleResync(ms: number) {
    if (this.stopped) return;
    clearTimeout(this.resyncTimer);
    this.resyncTimer = setTimeout(() => void this.resync(), ms);
  }

  private sleep(ms: number): Promise<void> {
    return new Promise((resolve) => {
      if (this.stopped) return resolve();
      const timer = setTimeout(() => {
        this.timers.delete(timer);
        resolve();
      }, ms);
      this.timers.add(timer);
    });
  }

  private async pump(): Promise<void> {
    if (this.busy || this.stopped) return;
    const next = this.queue.shift();
    if (next === undefined) return;
    this.busy = true;
    try {
      await this.handle(next);
    } finally {
      this.busy = false;
      void this.pump();
    }
  }

  private async handle(command: KioskCommand): Promise<void> {
    clearTimeout(this.clearTimer);
    if (command.command === "idle") {
      this.deps.cancelSpeech();
      this.setView({ current: null, speaking: false });
      await this.report(command.id, "done");
      return;
    }

    const shownAt = Date.now();
    const canSpeak = this.deps.speechSupported();
    this.setView({ current: command, speaking: canSpeak });
    let outcome: SpeechOutcome = "unsupported";
    if (canSpeak) outcome = await this.deps.speak(command.text);
    else await this.sleep(readingTimeMs(command.text));
    this.setView({ speaking: false });
    if (this.stopped) return;

    await this.report(command.id, outcome === "failed" ? "failed" : "done");

    const elapsed = Date.now() - shownAt;
    this.clearTimer = setTimeout(
      () => {
        if (this.view.current?.id === command.id) this.setView({ current: null });
      },
      Math.max(MIN_AFTER_SPEECH_MS, DISPLAY_MS - elapsed),
    );
    if (outcome === "failed") await this.sleep(FAILED_HOLD_MS);
    else if (this.queue.length > 0) await this.sleep(BETWEEN_MS);
  }

  /** A lost answer is retried; 409 / 404 come back as "ignored", 401 ends the session. */
  private async report(id: number, status: "done" | "failed"): Promise<void> {
    for (let attempt = 1; attempt <= REPORT_ATTEMPTS && !this.stopped; attempt += 1) {
      try {
        await this.deps.report(id, status);
        return;
      } catch (error) {
        const retryable =
          error instanceof ApiError &&
          (error.status === 0 || error.status === 429 || error.status >= 500);
        if (!retryable) return;
        const retryAfter = error.retryAfterSeconds !== null ? error.retryAfterSeconds * 1_000 : 0;
        await this.sleep(Math.max(REPORT_RETRY_MS, retryAfter));
      }
    }
    // Still pending on the server: it expires after 10 minutes, and its id is known here.
  }
}
