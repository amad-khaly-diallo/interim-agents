import { describe, expect, it } from "vitest";
import { SseParser, type SseMessage } from "./sse";

const encode = (text: string) => new TextEncoder().encode(text);

function parse(chunks: Uint8Array[]): SseMessage[] {
  const parser = new SseParser();
  return chunks.flatMap((chunk) => parser.push(chunk));
}

const STREAM =
  "retry: 3000\n\n: heartbeat\n\n" +
  'id: 41\nevent: approvals.created\ndata: {"city":"Évry 🚚"}\n\n' +
  "id: 42\nevent: missions.updated\ndata: a\ndata: b\n\n";
const EXPECTED: SseMessage[] = [
  { event: "approvals.created", data: '{"city":"Évry 🚚"}', lastEventId: "41" },
  { event: "missions.updated", data: "a\nb", lastEventId: "42" },
];

describe("SseParser", () => {
  it.each([
    ["LF", STREAM],
    ["CRLF", STREAM.replaceAll("\n", "\r\n")],
    ["CR", STREAM.replaceAll("\n", "\r")],
  ])("gives the same messages wherever the stream is cut (%s)", (_name, text) => {
    const bytes = encode(text);
    // Every possible cut in two, including inside "É", the emoji and a CRLF.
    for (let cut = 0; cut <= bytes.length; cut++) {
      expect(parse([bytes.slice(0, cut), bytes.slice(cut)])).toEqual(EXPECTED);
    }
    expect(parse([...bytes].map((byte) => Uint8Array.of(byte)))).toEqual(EXPECTED);
  });

  it("reads retry and ignores comments, unknown fields and events without data", () => {
    const parser = new SseParser();
    expect(parser.push(encode(": heartbeat\n\nretry: 1500\nfoo: bar\nevent: x\n\n"))).toEqual([]);
    expect(parser.retryMs).toBe(1500);
    parser.push(encode("retry: soon\n\n"));
    expect(parser.retryMs).toBe(1500);
  });

  it("keeps the last id for events without one, and does not leak the event name", () => {
    expect(parse([encode("id: 5\nevent: a.b\ndata:x\n\ndata:  y\n\n")])).toEqual([
      { event: "a.b", data: "x", lastEventId: "5" },
      { event: "message", data: " y", lastEventId: "5" },
    ]);
  });

  it("never delivers an unfinished event", () => {
    expect(parse([encode("event: a\ndata: 1\n")])).toEqual([]);
  });
});
