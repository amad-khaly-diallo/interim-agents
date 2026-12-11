/**
 * Reception kiosk (robot, level 1): full screen, readable from 3 m, one accent colour.
 * Third bundle, separate from the dashboard and the candidate portal: its own session
 * (`X-Kiosk-Token`), its own client, no query cache.
 */
import { useEffect, useLayoutEffect, useState } from "react";
import { fetchPendingCommands, reportCommandStatus, type KioskCommand } from "../api/kiosk-client";
import { runKioskStream, type StreamStatus } from "../api/kiosk-stream";
import { DESTINATIONS } from "../lib/labels";
import { KioskController, type KioskView } from "./kiosk-controller";
import { kioskSession, useKioskSession } from "./kiosk-session";
import { RobotFace } from "./RobotFace";
import { cancelSpeech, speak, speechSupported, unlockSpeech } from "./speech";

const CONNECTION_LABELS: Record<StreamStatus, string> = {
  connecting: "Connexion…",
  live: "Connectée",
  reconnecting: "Reconnexion…",
};

function useKiosk(token: string): KioskView {
  const [view, setView] = useState<KioskView>({
    connection: "connecting",
    current: null,
    speaking: false,
  });

  useEffect(() => {
    const controller = new KioskController({
      fetchPending: (signal) => fetchPendingCommands(signal),
      report: reportCommandStatus,
      speak,
      speechSupported,
      cancelSpeech,
      runStream: (options) => runKioskStream({ token, ...options }),
      onUnauthorized: () => kioskSession.refuse(token),
    });
    const unsubscribe = controller.subscribe(() => setView(controller.getView()));
    controller.start();
    return () => {
      unsubscribe();
      controller.stop();
    };
  }, [token]);

  return view;
}

function ConnectionIndicator({ status }: { status: StreamStatus }) {
  return (
    <p role="status" className="flex items-center gap-2 text-base text-muted">
      <span
        aria-hidden="true"
        className={`size-3 rounded-full border-2 border-accent ${status === "live" ? "bg-accent" : ""}`}
      />
      {CONNECTION_LABELS[status]}
    </p>
  );
}

function Arrow() {
  return (
    <svg
      viewBox="0 0 48 48"
      className="size-[clamp(3rem,8vw,6rem)] shrink-0 text-accent"
      fill="none"
      stroke="currentColor"
      strokeWidth="5"
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
    >
      <path d="M6 24h34M28 11l13 13-13 13" />
    </svg>
  );
}

const BIG_TEXT =
  "max-w-[28ch] text-center text-[clamp(2rem,4.6vw,4.25rem)] leading-tight font-bold text-balance [overflow-wrap:anywhere]";

/** The text comes from the API: React text node only. */
function Message({ command }: { command: KioskCommand }) {
  const destination = command.destination ?? null;
  return (
    <div className="flex flex-col items-center gap-8">
      <p className={BIG_TEXT}>{command.text}</p>
      {command.command === "guide" && destination !== null && (
        <p className="flex items-center gap-5 rounded-2xl border-4 border-accent px-8 py-4 text-[clamp(1.5rem,3.4vw,3rem)] font-bold text-accent">
          <Arrow />
          <span>
            <span className="sr-only">Destination : </span>
            {capitalize(DESTINATIONS[destination])}
          </span>
        </p>
      )}
    </div>
  );
}

const capitalize = (text: string) => text.charAt(0).toUpperCase() + text.slice(1);

function Welcome() {
  return (
    <div className="flex flex-col items-center gap-4 text-center">
      <p className={BIG_TEXT}>Bienvenue chez I-Interim</p>
      <p className="text-[clamp(1.25rem,2.4vw,2rem)] text-muted">
        Un conseiller va vous accueillir dans un instant.
      </p>
    </div>
  );
}

function Shell({ children, aside }: { children: React.ReactNode; aside?: React.ReactNode }) {
  return (
    <div className="flex min-h-dvh flex-col bg-paper text-ink">
      <header className="flex items-center justify-between gap-4 px-6 py-4 sm:px-10">
        <p className="text-xl font-bold tracking-tight">
          I-Interim <span className="font-normal text-muted">· Borne d'accueil</span>
        </p>
        {aside}
      </header>
      <main className="flex flex-1 flex-col items-center justify-center gap-10 px-6 pb-12 sm:px-10">
        {children}
      </main>
    </div>
  );
}

function Running({ token }: { token: string }) {
  const { connection, current, speaking } = useKiosk(token);
  return (
    <Shell aside={<ConnectionIndicator status={connection} />}>
      <title>Borne d'accueil | I-Interim</title>
      <div className="h-[clamp(9rem,30vh,20rem)]">
        <RobotFace speaking={speaking} />
      </div>
      <section aria-live="polite" aria-label="Message de la borne" className="w-full">
        <div className="flex justify-center">
          {current === null ? <Welcome /> : <Message key={current.id} command={current} />}
        </div>
      </section>
    </Shell>
  );
}

function StartScreen({ onStart }: { onStart: () => void }) {
  const silent = !speechSupported();
  return (
    <Shell>
      <title>Démarrer la borne | I-Interim</title>
      <div className="h-[clamp(8rem,26vh,16rem)]">
        <RobotFace speaking={false} />
      </div>
      <h1 className="text-center text-[clamp(2rem,4vw,3.5rem)] font-bold">Borne d'accueil</h1>
      <button
        type="button"
        autoFocus
        className="btn btn-primary min-h-16 px-10 text-2xl"
        onClick={onStart}
      >
        Démarrer la borne
      </button>
      <p className="max-w-xl text-center text-lg text-muted">
        {silent
          ? "Ce navigateur ne sait pas parler : les messages seront seulement affichés."
          : "Le navigateur n'autorise la voix qu'après un premier geste : appuyez une fois pour lancer la borne."}
      </p>
    </Shell>
  );
}

function NotConfigured({ refused }: { refused: boolean }) {
  return (
    <Shell>
      <title>Borne non configurée | I-Interim</title>
      <div role="alert" className="max-w-2xl text-center">
        <h1 className="mb-4 text-[clamp(2rem,4vw,3.5rem)] font-bold">Borne non configurée</h1>
        <p className="text-xl text-muted">
          {refused
            ? "Le jeton de cette borne a été refusé par le service. "
            : "Aucun jeton n'est enregistré sur cet appareil. "}
          Ouvrez la borne avec le lien de configuration fourni par l'agence (adresse /kiosk suivie
          du jeton après le signe #).
        </p>
      </div>
    </Shell>
  );
}

export function KioskApp() {
  const { token, ended } = useKioskSession();
  const [started, setStarted] = useState(false);

  // Before the first paint. A link pasted in an already open tab only fires `hashchange`.
  useLayoutEffect(() => {
    kioskSession.readLink();
    window.addEventListener("hashchange", kioskSession.readLink);
    return () => window.removeEventListener("hashchange", kioskSession.readLink);
  }, []);

  if (token === null) return <NotConfigured refused={ended === "invalid"} />;
  if (!started) {
    return (
      <StartScreen
        onStart={() => {
          unlockSpeech(); // within the click: browsers require a gesture before speaking
          document.documentElement.requestFullscreen?.().catch(() => {});
          setStarted(true);
        }}
      />
    );
  }
  return <Running key={token} token={token} />;
}
