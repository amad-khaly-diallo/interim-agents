import type { ReactNode } from "react";
import { Link } from "react-router";
import { errorMessage } from "../api/errors";
import { formatCount, type Collection } from "../api/pagination";
import {
  useAgentActions,
  useCandidates,
  useMissions,
  usePendingApprovals,
  useScheduledInterviews,
} from "../api/queries";
import { PageHeader, SectionTitle } from "../components/PageHeader";
import { Empty, QueryStatus } from "../components/states";
import { ActionStatusTag } from "../components/StatusTag";
import { formatDateTime } from "../lib/format";
import { ACTION_TYPES, agentLabel, toolLabel } from "../lib/labels";

const URGENT_COUNT = 5;
const ACTIVITY_COUNT = 10;

interface CollectionQuery {
  data: Collection<unknown> | undefined;
  isError: boolean;
}

function Figure(props: { label: string; query: CollectionQuery; to?: string; strong?: boolean }) {
  const { label, query, to, strong } = props;
  const value = query.data ? formatCount(query.data) : query.isError ? "Indisponible" : "…";
  const highlighted = strong && query.data !== undefined && query.data.items.length > 0;
  return (
    <div className="flex flex-col-reverse justify-end bg-surface px-4 py-3 sm:px-5 sm:py-4">
      <dt>
        {to === undefined ? (
          <span className="text-muted">{label}</span>
        ) : (
          <Link to={to} className="link">
            {label}
          </Link>
        )}
      </dt>
      <dd
        className={`font-bold tracking-tight ${query.data ? "text-4xl" : "text-lg text-muted"} ${
          highlighted ? "text-accent" : ""
        }`}
      >
        {value}
      </dd>
    </div>
  );
}

function UrgentApprovals() {
  const pending = usePendingApprovals();
  return (
    <section aria-label="Validations urgentes">
      <SectionTitle aside={<AllLink to="/approvals">Toutes les validations</AllLink>}>
        À décider en priorité
      </SectionTitle>
      <div className="panel">
        <QueryStatus query={pending} />
        {pending.data?.items.length === 0 && <Empty>Aucune décision à prendre.</Empty>}
        <ul>
          {pending.data?.items.slice(0, URGENT_COUNT).map((approval) => (
            <li key={approval.id} className="border-b border-line px-4 py-3 last:border-b-0">
              <Link to={`/approvals/${approval.id}`} className="link">
                {ACTION_TYPES[approval.action_type]}
              </Link>
              <p className="text-sm [overflow-wrap:anywhere]">{approval.summary}</p>
              <p className="text-sm text-muted">
                Agent {agentLabel(approval.agent)}, en attente depuis le{" "}
                {formatDateTime(approval.created_at)}
              </p>
            </li>
          ))}
        </ul>
      </div>
    </section>
  );
}

function RecentActivity() {
  const actions = useAgentActions();
  return (
    <section aria-label="Activité récente">
      <SectionTitle aside={<AllLink to="/agents">Journal complet</AllLink>}>
        Activité récente des agents
      </SectionTitle>
      <div className="panel">
        <QueryStatus query={actions} />
        {actions.data?.length === 0 && <Empty>Aucune action d'agent pour l'instant.</Empty>}
        <ol>
          {actions.data?.slice(0, ACTIVITY_COUNT).map((action) => (
            <li
              key={action.id}
              className="flex flex-wrap items-baseline justify-between gap-x-4 border-b border-line px-4 py-2 last:border-b-0"
            >
              <p className="min-w-0 [overflow-wrap:anywhere]">
                <strong>{agentLabel(action.agent)}</strong> {toolLabel(action.tool)}
                <span className="block text-sm text-muted">
                  {formatDateTime(action.created_at)}
                </span>
              </p>
              <ActionStatusTag status={action.status} />
            </li>
          ))}
        </ol>
      </div>
    </section>
  );
}

function AllLink({ to, children }: { to: string; children: ReactNode }) {
  return (
    <Link to={to} className="link text-sm">
      {children}
    </Link>
  );
}

export function OverviewPage() {
  const pending = usePendingApprovals();
  const missions = useMissions("open");
  const candidates = useCandidates();
  const interviews = useScheduledInterviews();
  // The pending approvals report their own error in their panel.
  const failed = [missions, candidates, interviews].filter((query) => query.isError);
  return (
    <>
      <PageHeader title="Vue d'ensemble" />
      {failed.length > 0 && (
        <div role="alert" className="mb-4 border-l-4 border-alert bg-alert-soft px-4 py-3">
          <p>Certains chiffres n'ont pas pu être mis à jour. {errorMessage(failed[0]?.error)}</p>
          <button
            type="button"
            className="link"
            onClick={() => failed.forEach((query) => void query.refetch())}
          >
            Réessayer
          </button>
        </div>
      )}
      <dl className="mb-8 grid grid-cols-2 gap-px overflow-hidden rounded border border-line bg-line xl:grid-cols-4">
        <Figure label="Validations en attente" query={pending} to="/approvals" strong />
        <Figure label="Missions ouvertes" query={missions} to="/missions" />
        <Figure label="Candidats" query={candidates} to="/candidates" />
        <Figure label="Entretiens programmés" query={interviews} />
      </dl>
      <div className="grid gap-8 xl:grid-cols-2">
        <UrgentApprovals />
        <RecentActivity />
      </div>
    </>
  );
}
