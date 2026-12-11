import { Link } from "react-router";
import { translateFailure } from "../api/errors";
import {
  useApplication,
  useApplications,
  useCandidate,
  useMission,
  useSlot,
  type Application,
  type Approval,
} from "../api/queries";
import { formatLongDateTime, formatTime } from "../lib/format";
import { APPLICATION_STATUSES, authorLabel } from "../lib/labels";
import { JsonBlock, PlainText } from "./PlainText";
import { ScoreDetails } from "./Score";

/** `payload_json` is untyped in the API: every field is checked before use. */
type Payload = Approval["payload_json"];

const isId = (value: unknown): value is number => Number.isInteger(value);

function readId(payload: Payload, field: string): number | null {
  const value = payload[field];
  return isId(value) ? value : null;
}

function readText(payload: Payload, field: string): string | null {
  const value = payload[field];
  return typeof value === "string" ? value : null;
}

function readIds(payload: Payload, field: string): number[] {
  const value = payload[field];
  return Array.isArray(value) ? value.filter(isId) : [];
}

function CandidateName({ id }: { id: number }) {
  const { data, isError } = useCandidate(id);
  return (
    <>
      <Link to={`/candidates/${id}`} className="link">
        {data ? `${data.first_name} ${data.last_name}` : `Candidat n°${id}`}
      </Link>
      {isError && <span className="text-sm text-muted"> (fiche indisponible)</span>}
    </>
  );
}

function CandidateEmail({ id }: { id: number }) {
  const { data } = useCandidate(id);
  return data ? <span className="text-sm text-muted">{data.email}</span> : null;
}

function MissionName({ id, title }: { id: number; title: string | null }) {
  const { data } = useMission(id);
  return (
    <>
      <Link to={`/missions/${id}`} className="link">
        Mission n°{id}
      </Link>
      {title !== null && <span className="[overflow-wrap:anywhere]"> : {title}</span>}
      {data && data.created_by !== "human" && (
        <span className="block text-sm text-muted">
          Titre saisi par {authorLabel(data.created_by)}
        </span>
      )}
    </>
  );
}

function SlotTime({ id }: { id: number }) {
  const { data, isError } = useSlot(id);
  if (!data) return <>{`Créneau n°${id}${isError ? " (indisponible)" : ""}`}</>;
  return (
    <>
      {formatLongDateTime(data.starts_at)} (fin à {formatTime(data.ends_at)}), avec {data.recruiter}
    </>
  );
}

function ApplicationScore({ id }: { id: number }) {
  const { data, isError } = useApplication(id);
  if (!data) {
    return (
      <span className="text-muted">{isError ? "Évaluation indisponible" : "Chargement…"}</span>
    );
  }
  return <ScoreDetails score={data.score} explanation={data.score_explanation} />;
}

function ProposedCandidates({ ids, missionId }: { ids: number[]; missionId: number }) {
  const { data, isError } = useApplications({ mission_id: missionId });
  const byCandidate = new Map<number, Application>(
    data?.items.map((application) => [application.candidate_id, application]),
  );
  return (
    <ul className="divide-y divide-line border-y border-line">
      {ids.map((id) => {
        const application = byCandidate.get(id);
        return (
          <li key={id} className="space-y-1 py-2">
            <CandidateName id={id} />
            {application && (
              <span className="text-sm text-muted">
                {" "}
                ({APPLICATION_STATUSES[application.status]})
              </span>
            )}
            {application ? (
              <ScoreDetails score={application.score} explanation={application.score_explanation} />
            ) : (
              <p className="text-sm text-muted">
                {isError
                  ? "Évaluation indisponible"
                  : data
                    ? "Aucune évaluation pour cette mission"
                    : "Chargement…"}
              </p>
            )}
          </li>
        );
      })}
    </ul>
  );
}

function Row({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <div className="grid gap-x-4 sm:grid-cols-[8rem_minmax(0,1fr)]">
      <dt className="text-sm text-muted sm:pt-0.5">{label}</dt>
      <dd className="min-w-0">{children}</dd>
    </div>
  );
}

/** What the agent wants to do, resolved from ids to readable facts. */
export function ApprovalPayload({ approval }: { approval: Approval }) {
  const payload = approval.payload_json;
  const candidateId = readId(payload, "candidate_id");
  const missionId = readId(payload, "mission_id");
  const slotId = readId(payload, "slot_id");
  const applicationId = readId(payload, "application_id");
  const candidateIds = readIds(payload, "candidate_ids");
  const text = readText(payload, "text");
  const isMessage = approval.action_type === "send_candidate_message";
  const isAnnounce = approval.action_type === "robot_announce";

  return (
    <div className="space-y-3">
      <dl className="space-y-2">
        {candidateId !== null && (
          <Row label={isMessage ? "Destinataire" : "Candidat"}>
            <CandidateName id={candidateId} /> {isMessage && <CandidateEmail id={candidateId} />}
          </Row>
        )}
        {missionId !== null && (
          <Row label="Mission">
            <MissionName id={missionId} title={readText(payload, "mission_title")} />
          </Row>
        )}
        {slotId !== null && (
          <Row label="Créneau">
            <SlotTime id={slotId} />
          </Row>
        )}
        {applicationId !== null && (
          <Row label="Évaluation">
            <ApplicationScore id={applicationId} />
          </Row>
        )}
        {isMessage && (
          <Row label="Texte complet">
            {text === null ? (
              <span className="text-muted">Texte non disponible</span>
            ) : (
              <PlainText text={text} className="border-l-4 border-accent bg-paper px-4 py-3" />
            )}
          </Row>
        )}
        {isAnnounce && (
          <Row label="Texte à prononcer">
            {text === null ? (
              <span className="text-muted">Texte non disponible</span>
            ) : (
              <>
                <PlainText
                  text={text}
                  className="border-l-4 border-accent bg-paper px-4 py-3 text-lg font-semibold"
                />
                <p className="mt-1 text-sm text-muted">
                  Lu à voix haute dans le hall d'accueil, tel quel ({text.length} caractères).
                  Relisez-le entièrement avant de valider.
                </p>
              </>
            )}
          </Row>
        )}
        {candidateIds.length > 0 && missionId !== null && (
          <Row label="Candidats">
            <ProposedCandidates ids={candidateIds} missionId={missionId} />
          </Row>
        )}
      </dl>
      <details className="text-sm">
        <summary className="w-fit text-muted hover:text-ink">Données brutes de la demande</summary>
        <div className="mt-2">
          <JsonBlock value={payload} />
        </div>
      </details>
    </div>
  );
}

/** Candidates of an approved proposal that the API left out of what is sent to the client. */
function excludedCandidates(result: Approval["result_json"]): number[] {
  const applications: unknown = result?.applications;
  if (!Array.isArray(applications)) return [];
  return applications.flatMap((item: unknown) => {
    if (typeof item !== "object" || item === null || !("candidate_id" in item)) return [];
    const missing = "outcome" in item && item.outcome === "candidate_not_found";
    const rejected = "status" in item && item.status === "rejected";
    return isId(item.candidate_id) && (missing || rejected) ? [item.candidate_id] : [];
  });
}

export function ApprovalResult({ approval }: { approval: Approval }) {
  const error = approval.result_json?.error;
  if (typeof error === "string") {
    return <p className="text-alert">Action non exécutée. {translateFailure(error)}</p>;
  }
  const excluded = excludedCandidates(approval.result_json);
  if (excluded.length > 0) {
    return (
      <p className="font-semibold text-alert">
        Non proposé(s) au client, refusé(s) ou supprimé(s) entre-temps :{" "}
        {excluded.map((id) => `candidat n°${id}`).join(", ")}.
      </p>
    );
  }
  return null;
}
