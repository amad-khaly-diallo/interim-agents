import { QueryClientProvider } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import { Navigate, NavLink, Outlet, Route, Routes } from "react-router";
import { PRIVATE } from "../api/portal-queries";
import { createQueryClient } from "../query-client";
import { ApplyPage } from "./ApplyPage";
import { portalSession } from "./portal-session";
import { TrackingPage } from "./TrackingPage";

const LINKS = [
  { to: "/portal", label: "Missions" },
  { to: "/portal/suivi", label: "Ma candidature" },
];

function PortalLayout() {
  return (
    <div className="flex min-h-dvh flex-col">
      <header className="border-b border-line bg-surface">
        <div className="mx-auto flex max-w-4xl flex-wrap items-center justify-between gap-x-6 px-4">
          <p className="pt-2 text-lg font-bold tracking-tight sm:pt-0">Interim Agents</p>
          <nav aria-label="Navigation du portail">
            <ul className="-ml-3 flex sm:ml-0">
              {LINKS.map(({ to, label }) => (
                <li key={to}>
                  <NavLink
                    to={to}
                    end
                    className={({ isActive }) =>
                      `flex min-h-11 items-center border-b-3 px-3 -outline-offset-2 sm:min-h-14 ${
                        isActive
                          ? "border-accent font-bold text-accent"
                          : "border-transparent hover:text-accent"
                      }`
                    }
                  >
                    {label}
                  </NavLink>
                </li>
              ))}
            </ul>
          </nav>
        </div>
      </header>
      <main className="mx-auto w-full max-w-4xl flex-1 px-4 py-6 sm:py-10">
        <Outlet />
      </main>
      <footer className="border-t border-line">
        <p className="mx-auto max-w-4xl px-4 py-4 text-sm text-muted">
          Site de démonstration : agence et missions fictives.
        </p>
      </footer>
    </div>
  );
}

/** Public candidate portal. Its own query cache: nothing is shared with the dashboard. */
export function PortalApp() {
  const [queryClient] = useState(createQueryClient);

  // New token, refused token or "Quitter cet appareil": nothing about the previous one remains.
  useEffect(
    () => portalSession.subscribe(() => queryClient.removeQueries({ queryKey: [PRIVATE] })),
    [queryClient],
  );

  return (
    <QueryClientProvider client={queryClient}>
      <Routes>
        <Route element={<PortalLayout />}>
          <Route index element={<ApplyPage />} />
          <Route path="suivi" element={<TrackingPage />} />
          <Route path="*" element={<Navigate to="/portal" replace />} />
        </Route>
      </Routes>
    </QueryClientProvider>
  );
}
