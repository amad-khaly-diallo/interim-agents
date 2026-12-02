import { useMemo, useState } from "react";
import { Link, useNavigate, useParams } from "react-router";
import type { Schemas } from "../api/client";
import { formatCount } from "../api/pagination";
import { useApplications, useCandidates, type Application, type Candidate } from "../api/queries";
import { CandidateDetails } from "../components/CandidateDetails";
import { Drawer } from "../components/Drawer";
import { SearchField, SelectField } from "../components/fields";
import { PageHeader } from "../components/PageHeader";
import { ManipulationBadge, reportsManipulation, Score } from "../components/Score";
import { Empty, QueryStatus, TruncatedNotice } from "../components/states";
import { normalize, parseId } from "../lib/format";
import { CANDIDATE_STATUSES } from "../lib/labels";

type Status = Schemas["CandidateStatus"];

const COLUMN_STEP = 25;
const STATUSES = Object.keys(CANDIDATE_STATUSES) as Status[];

interface Evaluation {
  bestScore: number | null;
  /** The explanation that reports a manipulation, if any application has one. */
  alert: string | null;
}

/** One candidate may have several applications: best score, and any reported manipulation. */
function evaluationsByCandidate(applications: Application[]): Map<number, Evaluation> {
  const result = new Map<number, Evaluation>();
  for (const { candidate_id, score, score_explanation } of applications) {
    const current = result.get(candidate_id) ?? { bestScore: null, alert: null };
    if (score !== null) current.bestScore = Math.max(score, current.bestScore ?? 0);
    if (reportsManipulation(score_explanation)) current.alert = score_explanation;
    result.set(candidate_id, current);
  }
  return result;
}

function matches(candidate: Candidate, search: string): boolean {
  const haystack = [
    candidate.first_name,
    candidate.last_name,
    candidate.city ?? "",
    ...candidate.skills,
    ...candidate.certifications,
  ].join(" ");
  const text = normalize(haystack);
  return normalize(search)
    .split(/\s+/)
    .every((word) => text.includes(word));
}

function CandidateCard({
  candidate,
  evaluation,
}: {
  candidate: Candidate;
  evaluation: Evaluation | undefined;
}) {
  return (
    <li className="relative border-b border-line px-3 py-2.5 last:border-b-0 hover:bg-accent-soft">
      <div className="flex items-baseline justify-between gap-2">
        {/* The link covers the whole card. */}
        <Link
          to={`/candidates/${candidate.id}`}
          className="min-w-0 font-semibold [overflow-wrap:anywhere] after:absolute after:inset-0"
        >
          {candidate.first_name} {candidate.last_name}
        </Link>
        {evaluation?.bestScore != null && <Score value={evaluation.bestScore} />}
      </div>
      <p className="text-sm text-muted">{candidate.city ?? "Ville non renseignée"}</p>
      <p className="line-clamp-2 text-sm [overflow-wrap:anywhere]">{candidate.skills.join(", ")}</p>
      {evaluation?.alert != null && (
        <div className="mt-1.5">
          <ManipulationBadge explanation={evaluation.alert} />
        </div>
      )}
    </li>
  );
}

function Column(props: {
  status: Status;
  candidates: Candidate[];
  truncated: boolean;
  evaluations: Map<number, Evaluation>;
  /** Small screens show one column at a time. */
  selected: boolean;
}) {
  const { status, candidates, truncated, evaluations, selected } = props;
  const [limit, setLimit] = useState(COLUMN_STEP);
  return (
    <section
      aria-label={CANDIDATE_STATUSES[status]}
      className={`panel min-w-0 self-start ${selected ? "" : "hidden md:block"}`}
    >
      <h2 className="flex justify-between border-b-2 border-ink px-3 py-2 font-bold">
        {CANDIDATE_STATUSES[status]}
        <span className="font-mono">{formatCount({ items: candidates, truncated })}</span>
      </h2>
      {candidates.length === 0 && <p className="p-3 text-sm text-muted">Aucun candidat</p>}
      <ul>
        {candidates.slice(0, limit).map((candidate) => (
          <CandidateCard
            key={candidate.id}
            candidate={candidate}
            evaluation={evaluations.get(candidate.id)}
          />
        ))}
      </ul>
      {candidates.length > limit && (
        <button
          type="button"
          className="link p-3 text-sm"
          onClick={() => setLimit(limit + COLUMN_STEP)}
        >
          Afficher plus ({candidates.length - limit} restants)
        </button>
      )}
    </section>
  );
}

export function CandidatesPage() {
  const navigate = useNavigate();
  const selectedId = parseId(useParams().candidateId);
  const [search, setSearch] = useState("");
  const [status, setStatus] = useState<Status>("new");
  const candidates = useCandidates();
  const applications = useApplications();
  const evaluations = useMemo(
    () => evaluationsByCandidate(applications.data?.items ?? []),
    [applications.data],
  );
  const truncated = candidates.data?.truncated ?? false;
  const found = candidates.data?.items.filter((candidate) => matches(candidate, search));

  return (
    <>
      <PageHeader title="Candidats">
        {candidates.data && `${formatCount(candidates.data)} au total`}
      </PageHeader>
      <div className="mb-4 grid max-w-xl gap-3">
        <SearchField
          label="Rechercher (nom, ville, compétence, certification)"
          value={search}
          onChange={setSearch}
        />
        <SelectField
          label="Étape affichée"
          value={status}
          options={CANDIDATE_STATUSES}
          onChange={(next) => next !== "" && setStatus(next)}
          className="md:hidden"
        />
      </div>
      <QueryStatus query={candidates} />
      {applications.isError && (
        <p role="alert" className="mb-3 text-alert">
          Les scores et les alertes de manipulation n'ont pas pu être chargés.
        </p>
      )}
      {candidates.data?.truncated && <TruncatedNotice shown={candidates.data.items.length} />}
      {applications.data?.truncated && (
        <p className="mb-3 text-sm text-muted">
          Toutes les candidatures n'ont pas été lues : ouvrez une fiche pour ses scores exacts.
        </p>
      )}
      {candidates.data?.items.length === 0 && (
        <div className="panel">
          <Empty>Aucun candidat enregistré.</Empty>
        </div>
      )}
      {found?.length === 0 && candidates.data?.items.length !== 0 && (
        <div className="panel">
          <Empty>Aucun candidat ne correspond à cette recherche.</Empty>
        </div>
      )}
      {found && found.length > 0 && (
        <div className="grid gap-2 md:grid-cols-[repeat(6,minmax(11rem,1fr))] md:overflow-x-auto md:p-1">
          {STATUSES.map((column) => (
            <Column
              key={column}
              status={column}
              candidates={found.filter((candidate) => candidate.status === column)}
              truncated={truncated}
              evaluations={evaluations}
              selected={column === status}
            />
          ))}
        </div>
      )}
      {selectedId !== null && (
        <Drawer label="Fiche candidat" onClose={() => void navigate("/candidates")}>
          <CandidateDetails key={selectedId} id={selectedId} />
        </Drawer>
      )}
    </>
  );
}
