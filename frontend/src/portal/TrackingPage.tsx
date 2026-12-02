import { useEffect, useLayoutEffect, useRef, useState } from "react";
import { Link } from "react-router";
import { bookingErrorMessage, INVALID_LINK, portalErrorMessage } from "../api/portal-client";
import { usePortalApplication, type PortalApplication } from "../api/portal-queries";
import { QueryStatus } from "../components/states";
import { formatDay, formatLongDateTime, formatTime } from "../lib/format";
import { LeaveDevice, PersonalLink } from "./PersonalLink";
import { portalSession, usePortalSession } from "./portal-session";
import { SlotPicker } from "./SlotPicker";

/**
 * Neutral on purpose: the API hides internal decisions behind `received` and `closed`. These
 * sentences must stay true whatever the agency decided.
 */
const STAGES: Record<PortalApplication["stage"], { title: string; text: string }> = {
  received: {
    title: "Candidature reçue",
    text: "Votre candidature est bien enregistrée. Si l'agence vous propose un entretien, vous pourrez choisir votre créneau sur cette page.",
  },
  invited: {
    title: "Invitation à un entretien",
    text: "L'agence souhaite échanger avec vous sur cette mission.",
  },
  booked: {
    title: "Entretien réservé",
    text: "En cas d'empêchement, contactez l'agence.",
  },
  closed: {
    title: "Suivi en ligne terminé",
    text: "Il n'y a plus d'étape à effectuer sur cette page. Pour toute question sur votre candidature, contactez l'agence.",
  },
};

function NoLink({ ended }: { ended: "invalid" | "left" | null }) {
  return (
    <>
      <h1 className="text-2xl font-bold tracking-tight">Suivre ma candidature</h1>
      {ended === "invalid" ? (
        <p role="alert" className="mt-4 border-l-4 border-alert bg-alert-soft px-4 py-3">
          {INVALID_LINK}
        </p>
      ) : (
        <>
          <p role="status" className="mt-4">
            {ended === "left" && "Votre lien a été effacé de cet appareil."}
          </p>
          <p>
            Ouvrez le lien personnel reçu à la fin de votre candidature. L'agence ne peut pas le
            renvoyer.
          </p>
        </>
      )}
      <Link to="/portal" className="link mt-2 inline-flex min-h-11 items-center">
        Voir les missions ouvertes
      </Link>
    </>
  );
}

function Application({ token }: { token: string }) {
  const application = usePortalApplication();
  const [booking, setBooking] = useState<"booked" | Error | null>(null);
  const stageTitle = useRef<HTMLHeadingElement>(null);
  const data = application.data;

  // The slots have just left the screen: bring the candidate to the confirmed appointment.
  useEffect(() => {
    if (booking !== "booked") return;
    stageTitle.current?.focus();
  }, [booking]);

  return (
    <>
      <h1 className="text-2xl font-bold tracking-tight [overflow-wrap:anywhere]">
        {data ? `Bonjour ${data.first_name}` : "Suivre ma candidature"}
      </h1>
      <QueryStatus query={application} describe={portalErrorMessage} />
      {data && (
        <>
          <p className="[overflow-wrap:anywhere]">
            Mission : <strong>{data.mission.title}</strong>, du {formatDay(data.mission.start_date)}{" "}
            au {formatDay(data.mission.end_date)}
          </p>
          <section aria-label="État de ma candidature" className="panel mt-5 p-4 sm:p-6">
            <div aria-live="polite">
              <h2 ref={stageTitle} tabIndex={-1} className="text-xl font-bold">
                {STAGES[data.stage].title}
              </h2>
              {data.interview && (
                <p className="my-3 border-l-4 border-accent bg-accent-soft px-4 py-3 text-lg">
                  <strong className="inline-block first-letter:uppercase">
                    {formatLongDateTime(data.interview.starts_at)}
                  </strong>
                  <span className="block text-base">
                    Fin prévue à {formatTime(data.interview.ends_at)} (heure de Paris)
                  </span>
                </p>
              )}
              <p className="max-w-2xl">{STAGES[data.stage].text}</p>
            </div>
            {booking instanceof Error && (
              <p role="alert" className="mt-4 border-l-4 border-alert bg-alert-soft px-4 py-3">
                {bookingErrorMessage(booking)}
              </p>
            )}
            {data.can_book && (
              <SlotPicker
                onChoose={() => setBooking(null)}
                onBooked={() => setBooking("booked")}
                onFailed={setBooking}
              />
            )}
            {!data.can_book && data.stage === "invited" && (
              <p className="mt-4">La réservation en ligne n'est pas disponible pour le moment.</p>
            )}
            {!data.can_book && (
              <button
                type="button"
                className="btn btn-secondary mt-4"
                disabled={application.isFetching}
                onClick={() => void application.refetch()}
              >
                {application.isFetching ? "Actualisation…" : "Actualiser"}
              </button>
            )}
          </section>
        </>
      )}
      <section aria-label="Mon lien" className="mt-8 max-w-2xl space-y-4">
        <details>
          <summary className="link flex min-h-11 items-center">
            Retrouver mon lien personnel
          </summary>
          <p className="mb-3">
            Conservez-le pour revenir sur cette page. Il ne peut pas être récupéré et ne doit pas
            être partagé.
          </p>
          <PersonalLink token={token} />
        </details>
        <LeaveDevice />
      </section>
    </>
  );
}

export function TrackingPage() {
  const { token, ended, generation } = usePortalSession();

  // Before the first paint. A link pasted in an already open tab only fires `hashchange`.
  useLayoutEffect(() => {
    portalSession.readLink();
    window.addEventListener("hashchange", portalSession.readLink);
    return () => window.removeEventListener("hashchange", portalSession.readLink);
  }, []);

  return (
    <>
      <title>Suivre ma candidature | Interim Agents</title>
      {token === null ? <NoLink ended={ended} /> : <Application key={generation} token={token} />}
    </>
  );
}
