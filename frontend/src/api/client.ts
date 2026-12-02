/**
 * The only HTTP client of the dashboard. Paths, parameters and responses are typed from the
 * API's OpenAPI document (`npm run gen:api`).
 */
import createClient, { type Middleware } from "openapi-fetch";
import { session } from "../auth/session";
import { ApiError } from "./errors";
import type { components, paths } from "./schema";

export type Schemas = components["schemas"];

export const API_BASE_URL = (import.meta.env.VITE_API_BASE_URL || "http://localhost:8000").replace(
  /\/+$/,
  "",
);

const BEARER = "Bearer ";

const authAndErrors: Middleware = {
  onRequest({ request, schemaPath }) {
    const token = session.getToken();
    if (token !== null && schemaPath !== "/auth/login") {
      request.headers.set("Authorization", BEARER + token);
    }
    return request;
  },
  async onResponse({ request, response }) {
    if (response.ok) return;
    const authorization = request.headers.get("Authorization");
    // A 401 on the login form (no token sent) is a wrong password, not an expired session.
    if (response.status === 401 && authorization !== null) {
      session.expire(authorization.slice(BEARER.length));
    }
    throw await ApiError.fromResponse(response);
  },
  onError({ error }) {
    // Cancelled by TanStack Query: not a failure.
    if (error instanceof DOMException && error.name === "AbortError") return error;
    return new ApiError(0);
  },
};

export const api = createClient<paths>({
  baseUrl: API_BASE_URL,
  fetch: (request) => globalThis.fetch(request),
  credentials: "omit",
  cache: "no-store", // CVs and contact details must not stay in the disk cache after logout
});
api.use(authAndErrors);

/** The middleware throws on every HTTP error: what remains is a success, with a body. */
export async function unwrap<T>(result: Promise<{ data?: T; response: Response }>): Promise<T> {
  const { data, response } = await result;
  if (data === undefined) throw new ApiError(response.status);
  return data;
}
