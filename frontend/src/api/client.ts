/**
 * HTTP client of the dashboard. Paths, parameters and responses are typed from the API's OpenAPI
 * document (`npm run gen:api`). The portal routes are left out on purpose: see portal-client.ts.
 */
import createClient, { type Middleware } from "openapi-fetch";
import { session } from "../auth/session";
import { ApiError } from "./errors";
import { networkError, TRANSPORT } from "./http";
import type { PortalPath } from "./portal-client";
import type { paths } from "./schema";

export { unwrap, type Schemas } from "./http";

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
  onError: networkError,
};

export const api = createClient<Omit<paths, PortalPath>>(TRANSPORT);
api.use(authAndErrors);
