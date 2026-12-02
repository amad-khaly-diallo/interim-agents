/** What the two API clients (dashboard and candidate portal) share: transport, never credentials. */
import { ApiError } from "./errors";
import type { components } from "./schema";

export type Schemas = components["schemas"];

export const API_BASE_URL = (import.meta.env.VITE_API_BASE_URL || "http://localhost:8000").replace(
  /\/+$/,
  "",
);

export const TRANSPORT = {
  baseUrl: API_BASE_URL,
  fetch: (request: Request) => globalThis.fetch(request),
  credentials: "omit",
  cache: "no-store", // CVs, contact details and tokens must not stay in the disk cache
} as const;

export function networkError({ error }: { error: unknown }): Error {
  // Cancelled by TanStack Query: not a failure.
  if (error instanceof DOMException && error.name === "AbortError") return error;
  return new ApiError(0);
}

/** The clients throw on every HTTP error: what remains is a success, with a body. */
export async function unwrap<T>(result: Promise<{ data?: T; response: Response }>): Promise<T> {
  const { data, response } = await result;
  if (data === undefined) throw new ApiError(response.status);
  return data;
}
