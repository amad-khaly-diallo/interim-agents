/** Incremental parser of the `text/event-stream` format (WHATWG HTML, section 9.2). */
export interface SseMessage {
  event: string;
  data: string;
  /** Last id seen on the stream, "" if none. */
  lastEventId: string;
}

export class SseParser {
  /** Reconnection delay asked by the server (`retry:`), in ms. */
  retryMs: number | null = null;

  // Streaming decoder: keeps the first bytes of a character cut between two chunks.
  private readonly decoder = new TextDecoder("utf-8");
  private line = "";
  private skipLineFeed = false;
  private event = "";
  private data: string[] = [];
  private lastEventId = "";

  push(chunk: Uint8Array): SseMessage[] {
    const messages: SseMessage[] = [];
    let text = this.decoder.decode(chunk, { stream: true });
    if (text === "") return messages;
    // A CRLF cut between two chunks is one line ending, not two.
    if (this.skipLineFeed && text.startsWith("\n")) text = text.slice(1);
    this.skipLineFeed = text === "" ? false : text.endsWith("\r");

    const lines = text.split(/\r\n|\r|\n/);
    const last = lines.pop() ?? "";
    for (const part of lines) {
      const message = this.endLine(this.line + part);
      this.line = "";
      if (message) messages.push(message);
    }
    this.line += last;
    return messages;
  }

  private endLine(line: string): SseMessage | null {
    if (line === "") return this.dispatch();
    if (line.startsWith(":")) return null; // comment (heartbeat)

    const colon = line.indexOf(":");
    const field = colon === -1 ? line : line.slice(0, colon);
    const value = colon === -1 ? "" : line.slice(colon + 1).replace(/^ /, "");
    if (field === "event") this.event = value;
    else if (field === "data") this.data.push(value);
    else if (field === "id" && !value.includes("\0")) this.lastEventId = value;
    else if (field === "retry" && /^\d+$/.test(value)) this.retryMs = Number(value);
    return null;
  }

  private dispatch(): SseMessage | null {
    const message =
      this.data.length === 0
        ? null
        : {
            event: this.event || "message",
            data: this.data.join("\n"),
            lastEventId: this.lastEventId,
          };
    this.event = "";
    this.data = [];
    return message;
  }
}
