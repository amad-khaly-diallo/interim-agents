import { describe, expect, it, vi } from "vitest";
import { session } from "../auth/session";
import { json, mockApi } from "../test/utils";
import { api, unwrap } from "./client";
import { ApiError, errorMessage } from "./errors";
import { fetchCollection, formatCount } from "./pagination";

const listCandidates = () => unwrap(api.GET("/candidates"));

async function failure(promise: Promise<unknown>): Promise<ApiError> {
  const error: unknown = await promise.then(
    () => null,
    (reason: unknown) => reason,
  );
  if (!(error instanceof ApiError)) throw new Error("expected an ApiError");
  return error;
}

describe("API client", () => {
  it("sends the token in the Authorization header, never in the URL", async () => {
    session.start("secret-jwt");
    const requests = mockApi();
    await listCandidates();
    expect(requests[0]?.headers.get("Authorization")).toBe("Bearer secret-jwt");
    expect(requests[0]?.url).not.toContain("secret-jwt");
  });

  it("closes the session on a 401", async () => {
    session.start("old");
    mockApi({ "GET /candidates": () => json({ detail: "Invalid" }, 401) });
    expect((await failure(listCandidates())).status).toBe(401);
    expect(session.getToken()).toBeNull();
    expect(session.getEndReason()).toBe("expired");
  });

  it("ignores a late 401 about a previous token", async () => {
    session.start("old");
    mockApi({
      "GET /candidates": () => {
        session.start("new");
        return json({}, 401);
      },
    });
    await failure(listCandidates());
    expect(session.getToken()).toBe("new");
  });

  it.each([
    [429, { "Retry-After": "840" }, "Réessayez dans 14 min."],
    [429, {}, "dans quelques minutes"],
    [503, {}, "momentanément indisponible"],
    [500, {}, "code 500"],
  ])("explains a %i in French", async (status, headers, expected) => {
    mockApi({ "GET /candidates": () => json({ detail: "x" }, status, headers) });
    expect(errorMessage(await failure(listCandidates()))).toContain(expected);
  });

  it("explains an unreachable API", async () => {
    vi.stubGlobal("fetch", () => Promise.reject(new TypeError("Failed to fetch")));
    expect(errorMessage(await failure(listCandidates()))).toContain("injoignable");
  });
});

describe("fetchCollection", () => {
  const server = (total: number) => (page: { limit: number; offset: number }) =>
    Promise.resolve(
      Array.from({ length: total }, (_, index) => ({ id: index })).slice(
        page.offset,
        page.offset + page.limit,
      ),
    );

  it("gives an exact count when everything was read", async () => {
    expect(formatCount(await fetchCollection(server(200)))).toBe("200");
    expect(formatCount(await fetchCollection(server(450)))).toBe("450");
  });

  it("never presents a truncated count as exact", async () => {
    expect(formatCount(await fetchCollection(server(5000)))).toBe("1000+");
  });
});
