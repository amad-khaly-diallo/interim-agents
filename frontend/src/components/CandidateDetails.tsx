import { Link } from "react-router";
import { useApplications, useCandidate, useMissions } from "../api/queries";
import { formatDateTime, formatDay } from "../lib/format";
import { authorLabel, CANDIDATE_STATUSES } from "../lib/labels";
import { BookingInvitation } from "./BookingInvitation";
import { CandidateText } from "./PlainText";
import { ScoreDetails } from "./Score";
import { Empty, QueryStatus, TruncatedNotice } from "./states";
import { ApplicationStatusTag } from "./StatusTag";

function CandidateApplications({ candidateId }: { candidateId: number }) {
  const applications = useApplications({ candidate_id: candidateId });
  const missions = useMissions();
  const titles = new Map(missions.data?.items.map((mission) => [mission.id, mission.title]));
  return (
    <section aria-label="Candidatures" className="mt-6">
      <h3 className="mb-2 text-lg font-bold">Candidatures</h3>
      <div className="panel">
        <QueryStatus query={applications} />
        {applications.data?.items.length === 0 && <Empty>Aucune candidature.</Empty>}
        <ul>
          {applications.data?.items.map((application) => (
            <li
              key={application.id}
              className="space-y-1.5 border-b border-line px-4 py-3 last:border-b-0"
            >
              <div className="flex flex-wrap items-baseline justify-between gap-x-4">
                <Link to={`/missions/${application.mission_id}`} className="link">
                  {titles.get(application.mission_id) ?? `Mission n°${application.mission_id}`}
                </Link>
                <ApplicationStatusTag status={application.status} />
              </div>
              <ScoreDetails score={application.score} explanation={application.score_explanation} />
              <p className="text-sm text-muted">
                Créée par {authorLabel(application.created_by)} le{" "}
                {formatDateTime(application.created_at)}
              </p>
              <BookingInvitation application={application} />
            </li>
          ))}
        </ul>
        {applications.data?.truncated && <TruncatedNotice shown={applications.data.items.length} />}
      </div>
    </section>
  );
}

export function CandidateDetails({ id }: { id: number }) {
  const candidate = useCandidate(id);
  const data = candidate.data;
  const facts: [string, string][] = data
    ? [
        ["Étape", CANDIDATE_STATUSES[data.status]],
        ["Ville", data.city ?? "Non renseignée"],
        ["Disponibilité", data.availability ? formatDay(data.availability) : "Non renseignée"],
        ["Email", data.email],
        ["Téléphone", data.phone ?? "Non renseigné"],
        ["Compétences", data.skills.join(", ") || "Aucune"],
        ["Certifications", data.certifications.join(", ") || "Aucune"],
      ]
    : [];
  return (
    <>
      <QueryStatus query={candidate} />
      {data && (
        <>
          <p className="text-sm text-muted">Candidat n°{data.id}</p>
          <h2 className="text-xl font-bold [overflow-wrap:anywhere]">
            {data.first_name} {data.last_name}
          </h2>
          <dl className="mt-4 grid grid-cols-[7.5rem_minmax(0,1fr)] gap-x-4 gap-y-1.5">
            {facts.map(([label, value]) => (
              <div key={label} className="contents">
                <dt className="text-sm text-muted">{label}</dt>
                <dd className="[overflow-wrap:anywhere]">{value}</dd>
              </div>
            ))}
          </dl>
          <CandidateApplications candidateId={data.id} />
          <section aria-label="CV" className="mt-6">
            <h3 className="mb-2 text-lg font-bold">CV</h3>
            <CandidateText text={data.cv_text} />
          </section>
        </>
      )}
    </>
  );
}
