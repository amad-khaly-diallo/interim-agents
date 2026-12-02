import { QueryClient } from "@tanstack/react-query";
import { ApiError } from "./api/errors";
import { session } from "./auth/session";

export function createQueryClient(): QueryClient {
  const queryClient = new QueryClient({
    defaultOptions: {
      // "always": never pause while offline. A paused approval would otherwise be sent later,
      // without a new confirmation and on outdated data.
      mutations: { networkMode: "always" },
      queries: {
        networkMode: "always",
        staleTime: 30_000, // the event stream invalidates earlier when something changes
        retry: (failures, error) =>
          failures < 2 && error instanceof ApiError && (error.status === 0 || error.status >= 500),
      },
    },
  });
  // End of session (logout, 401, auth.expired): no candidate data may stay in memory.
  session.subscribe(() => {
    if (session.getToken() === null) queryClient.clear();
  });
  return queryClient;
}
