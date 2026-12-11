import { useEffect, useRef } from "react";
import { NavLink, Outlet, useLocation } from "react-router";
import type { StreamStatus } from "../api/event-stream";
import { formatCount } from "../api/pagination";
import { usePendingApprovals } from "../api/queries";
import { useEventStream } from "../api/use-event-stream";
import { session } from "../auth/session";

const STREAM_LABELS: Record<StreamStatus, string> = {
  connecting: "Connexion…",
  live: "En direct",
  reconnecting: "Reconnexion…",
};

function LiveIndicator({ status }: { status: StreamStatus }) {
  return (
    <p role="status" className="flex items-center gap-2 text-sm">
      <span
        aria-hidden="true"
        className={`size-2.5 rounded-full border-2 border-accent ${status === "live" ? "bg-accent" : ""}`}
      />
      {STREAM_LABELS[status]}
    </p>
  );
}

function PendingCount() {
  const { data } = usePendingApprovals();
  if (!data || data.items.length === 0) return null;
  return (
    <span className="rounded-full bg-accent px-2 text-sm font-bold text-white">
      {formatCount(data)}
      <span className="sr-only"> en attente</span>
    </span>
  );
}

const LINKS = [
  { to: "/", label: "Vue d'ensemble" },
  { to: "/approvals", label: "Validations" },
  { to: "/agents", label: "Agents" },
  { to: "/candidates", label: "Candidats" },
  { to: "/missions", label: "Missions" },
  { to: "/robot", label: "Borne" },
];

export function AppLayout() {
  const streamStatus = useEventStream();
  const section = useLocation().pathname.split("/")[1];
  const main = useRef<HTMLElement>(null);
  const previousSection = useRef(section);

  // Client-side navigation does not move focus: bring it to the new page, as a browser would.
  useEffect(() => {
    if (previousSection.current === section) return;
    previousSection.current = section;
    main.current?.focus();
    window.scrollTo(0, 0);
  }, [section]);

  return (
    <div className="min-h-dvh lg:grid lg:grid-cols-[13.5rem_minmax(0,1fr)]">
      <a
        href="#main"
        className="sr-only focus:not-sr-only focus:absolute focus:z-10 focus:bg-surface focus:p-3"
      >
        Aller au contenu
      </a>
      <header className="border-b border-line bg-surface lg:sticky lg:top-0 lg:flex lg:h-dvh lg:flex-col lg:border-r lg:border-b-0">
        <div className="flex items-center justify-between gap-4 px-4 pt-3 lg:block lg:pt-5">
          <p className="text-lg font-bold tracking-tight">Interim Agents</p>
          <div className="lg:hidden">
            <LiveIndicator status={streamStatus} />
          </div>
        </div>
        <nav aria-label="Navigation principale" className="overflow-x-auto lg:mt-5">
          <ul className="flex px-2 lg:block">
            {LINKS.map(({ to, label }) => (
              <li key={to}>
                <NavLink
                  to={to}
                  end={to === "/"}
                  className={({ isActive }) =>
                    `flex min-h-11 items-center justify-between gap-2 border-b-3 px-2 whitespace-nowrap -outline-offset-2 lg:min-h-10 lg:border-b-0 lg:border-l-3 lg:px-3 ${
                      isActive
                        ? "border-accent font-bold text-accent"
                        : "border-transparent hover:text-accent"
                    }`
                  }
                >
                  {label}
                  {to === "/approvals" && <PendingCount />}
                </NavLink>
              </li>
            ))}
          </ul>
        </nav>
        <div className="hidden border-t border-line p-4 lg:mt-auto lg:block">
          <LiveIndicator status={streamStatus} />
          <button type="button" className="link mt-3" onClick={() => session.end("logout")}>
            Se déconnecter
          </button>
        </div>
      </header>
      <main
        id="main"
        ref={main}
        tabIndex={-1}
        className="mx-auto w-full max-w-[100rem] px-4 py-5 lg:px-8 lg:py-7"
      >
        <Outlet />
        <button type="button" className="link mt-8 lg:hidden" onClick={() => session.end("logout")}>
          Se déconnecter
        </button>
      </main>
    </div>
  );
}
