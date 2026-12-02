import { useEffect, useRef, useState } from "react";
import { Link, useNavigate, useSearchParams } from "react-router";
import { ApiError } from "../api/errors";
import { MISSION_NOT_OPEN, portalErrorMessage, submissionErrorMessage } from "../api/portal-client";
import {
  usePortalMissions,
  useSubmitApplication,
  type PortalAccess,
  type PortalMission,
} from "../api/portal-queries";
import { Empty, QueryStatus, TruncatedNotice } from "../components/states";
import { formatDay, parseId, plural } from "../lib/format";
import { SECTORS } from "../lib/labels";
import {
  EMPTY_FORM,
  refusedFields,
  toRequest,
  validate,
  type FormErrors,
  type FormValues,
} from "./application-form";
import { ApplicationForm } from "./ApplicationForm";
import { LeaveDevice, PersonalLink } from "./PersonalLink";
import { portalSession } from "./portal-session";

function MissionFacts({ mission }: { mission: PortalMission }) {
  return (
    <>
      <p>
        {SECTORS[mission.sector]}, {plural(mission.positions, "poste")}
      </p>
      <p>
        Du {formatDay(mission.start_date)} au {formatDay(mission.end_date)}
      </p>
      <p className="text-muted [overflow-wrap:anywhere]">
        {mission.required_skills.length === 0
          ? "Aucune compétence exigée"
          : `Compétences : ${mission.required_skills.join(", ")}`}
      </p>
    </>
  );
}

function MissionList({ missions }: { missions: PortalMission[] }) {
  return (
    <ul className="panel">
      {missions.map((mission) => (
        <li
          key={mission.id}
          className="flex flex-col gap-3 border-b border-line p-4 last:border-b-0 sm:flex-row sm:items-center sm:justify-between sm:p-5"
        >
          <div className="min-w-0">
            <h2 className="text-lg font-bold [overflow-wrap:anywhere]">{mission.title}</h2>
            <MissionFacts mission={mission} />
          </div>
          <Link
            to={`/portal?mission=${mission.id}`}
            aria-label={`Postuler : ${mission.title}`}
            className="btn btn-primary shrink-0"
          >
            Postuler
          </Link>
        </li>
      ))}
    </ul>
  );
}

function Confirmation({ access }: { access: PortalAccess }) {
  const navigate = useNavigate();
  const title = useRef<HTMLHeadingElement>(null);
  useEffect(() => {
    title.current?.focus();
    window.scrollTo(0, 0);
  }, []);
  return (
    <div className="max-w-2xl space-y-5">
      <title>Candidature envoyée | Interim Agents</title>
      <h1 ref={title} tabIndex={-1} className="text-2xl font-bold tracking-tight">
        Votre candidature est envoyée
      </h1>
      <div className="border-l-4 border-accent bg-accent-soft px-4 py-3">
        <p className="font-bold">Conservez ce lien dès maintenant.</p>
        <ul className="list-disc pl-5">
          <li>Il est le seul moyen de suivre votre candidature en ligne.</li>
          <li>Il ne peut pas être récupéré si vous le perdez.</li>
          <li>Ne le partagez pas : il donne accès à votre candidature.</li>
        </ul>
      </div>
      <PersonalLink token={access.access_token} />
      <p>Lien valable jusqu'au {formatDay(access.expires_at)}.</p>
      <button
        type="button"
        className="btn btn-secondary"
        // The token is already in the session: no need to put it in the address bar.
        onClick={() => void navigate("/portal/suivi")}
      >
        Suivre ma candidature
      </button>
      <div className="space-y-2 border-t border-line pt-5">
        <p>Sur un appareil partagé, copiez votre lien puis effacez-le d'ici.</p>
        <LeaveDevice />
      </div>
    </div>
  );
}

/** The form values live here: they survive a change of mission and the browser's back button. */
export function ApplyPage() {
  const [params] = useSearchParams();
  const missionId = parseId(params.get("mission") ?? undefined);
  const missions = usePortalMissions();
  const [values, setValues] = useState<FormValues>(EMPTY_FORM);
  const [errors, setErrors] = useState<FormErrors>({});
  const [attempt, setAttempt] = useState(0); // each refusal moves the focus to the first error
  const [access, setAccess] = useState<PortalAccess | null>(null);
  // A second request would be refused (email already known) and hide the link of the first one.
  const sending = useRef(false);

  const submission = useSubmitApplication({
    onSubmitted: (created) => {
      // At once: a reload of this page must not lose a token that cannot be recovered.
      portalSession.start(created.access_token);
      setAccess(created);
      setValues(EMPTY_FORM);
    },
    onFailed: (error) => {
      sending.current = false;
      if (!(error instanceof ApiError)) return;
      setErrors(refusedFields(error.invalidFields));
      setAttempt((current) => current + 1);
      if (error.detail === MISSION_NOT_OPEN) void missions.refetch();
    },
  });

  const mission = missions.data?.items.find(({ id }) => id === missionId);
  const showForm = mission !== undefined;
  const previous = useRef(showForm);
  const title = useRef<HTMLHeadingElement>(null);
  // Same page for the router, another screen for the candidate: move the focus like a browser.
  useEffect(() => {
    if (previous.current === showForm) return;
    previous.current = showForm;
    title.current?.focus();
    window.scrollTo(0, 0);
  }, [showForm]);

  const submit = () => {
    if (sending.current || mission === undefined) return;
    const found = validate(values);
    setErrors(found);
    setAttempt((current) => current + 1);
    if (Object.keys(found).length > 0 || !values.consent) return;
    sending.current = true;
    submission.mutate(toRequest(values, mission.id, values.consent));
  };

  if (access !== null) return <Confirmation access={access} />;

  return (
    <>
      <title>Missions ouvertes | Interim Agents</title>
      <h1 ref={title} tabIndex={-1} className="text-2xl font-bold tracking-tight sm:text-3xl">
        {mission ? "Déposer ma candidature" : "Nos missions ouvertes"}
      </h1>
      {mission ? (
        <>
          <section aria-label="Mission choisie" className="panel mt-5 p-4 sm:p-5">
            <h2 className="text-lg font-bold [overflow-wrap:anywhere]">{mission.title}</h2>
            <MissionFacts mission={mission} />
            <Link to="/portal" className="link inline-flex min-h-11 items-center">
              Changer de mission
            </Link>
          </section>
          <ApplicationForm
            values={values}
            errors={errors}
            attempt={attempt}
            sending={submission.isPending}
            failure={submission.error && submissionErrorMessage(submission.error)}
            onChange={(change) => {
              setValues((current) => ({ ...current, ...change }));
              // A field being corrected is not wrong any more; it is checked again when sending.
              setErrors((current) =>
                Object.fromEntries(Object.entries(current).filter(([name]) => !(name in change))),
              );
            }}
            onSubmit={submit}
          />
        </>
      ) : (
        <>
          <p className="mt-1 mb-5 max-w-2xl">
            Choisissez une mission, puis envoyez votre candidature en quelques minutes, sans créer
            de compte.
          </p>
          {missionId !== null && missions.data && (
            <p role="alert" className="mb-5 border-l-4 border-accent bg-accent-soft px-4 py-3">
              Cette mission n'accepte plus de candidatures. Choisissez-en une autre : les
              informations déjà saisies sont conservées.
            </p>
          )}
          <QueryStatus query={missions} describe={portalErrorMessage} />
          {missions.data?.items.length === 0 && (
            <div className="panel">
              <Empty>Aucune mission ouverte pour le moment. Revenez bientôt.</Empty>
            </div>
          )}
          {missions.data && missions.data.items.length > 0 && (
            <MissionList missions={missions.data.items} />
          )}
          {missions.data?.truncated && <TruncatedNotice shown={missions.data.items.length} />}
        </>
      )}
    </>
  );
}
