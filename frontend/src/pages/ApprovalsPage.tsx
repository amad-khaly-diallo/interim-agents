import { useState } from "react";
import { Link, useParams } from "react-router";
import { decisionErrorMessage } from "../api/errors";
import { formatCount } from "../api/pagination";
import {
  useApproval,
  useApprovalHistory,
  usePendingApprovals,
  type ApprovalStatus,
} from "../api/queries";
import { ApprovalCard, type DecisionOutcome } from "../components/ApprovalCard";
import { ApprovalResult } from "../components/ApprovalPayload";
import { SelectField } from "../components/fields";
import { PageHeader, SectionTitle } from "../components/PageHeader";
import { Empty, LoadMore, QueryStatus, TruncatedNotice } from "../components/states";
import { ApprovalStatusTag } from "../components/StatusTag";
import { formatDateTime, parseId } from "../lib/format";
import { ACTION_TYPES, agentLabel, APPROVAL_STATUSES } from "../lib/labels";

const DECIDED_STATUSES = {
  approved: APPROVAL_STATUSES.approved,
  rejected: APPROVAL_STATUSES.rejected,
  failed: APPROVAL_STATUSES.failed,
};

type OnOutcome = (outcome: DecisionOutcome) => void;

/** Kept by the page: the card leaves the pending list as soon as the request is decided. */
function OutcomeNotice({ outcome, onClose }: { outcome: DecisionOutcome; onClose: () => void }) {
  const { approvalId, decision, error, result } = outcome;
  return (
    <div
      role={error ? "alert" : "status"}
      className={`mb-5 flex flex-wrap items-baseline justify-between gap-x-6 gap-y-1 border-l-4 px-4 py-3 ${
        error ? "border-alert bg-alert-soft" : "border-accent bg-accent-soft"
      }`}
    >
      <div>
        <p>
          <strong>Demande n°{approvalId}</strong>{" "}
          {error
            ? decisionErrorMessage(error)
            : decision === "approve"
              ? "validée et exécutée."
              : "refusée."}
        </p>
        {result && <ApprovalResult approval={result} />}
      </div>
      <button type="button" className="link text-sm" onClick={onClose}>
        Masquer
      </button>
    </div>
  );
}

function PendingList({ onOutcome }: { onOutcome: OnOutcome }) {
  const pending = usePendingApprovals();
  return (
    <section aria-label="Validations en attente" className="mb-10">
      <SectionTitle
        aside={<span className="text-sm text-muted">De la plus ancienne à la plus récente</span>}
      >
        En attente{pending.data && ` (${formatCount(pending.data)})`}
      </SectionTitle>
      <QueryStatus query={pending} />
      {pending.data?.items.length === 0 && (
        <div className="panel">
          <Empty>Aucune demande en attente. Les agents n'ont besoin d'aucune décision.</Empty>
        </div>
      )}
      <div className="space-y-4">
        {pending.data?.items.map((approval) => (
          <ApprovalCard key={approval.id} approval={approval} onOutcome={onOutcome} />
        ))}
      </div>
      {pending.data?.truncated && <TruncatedNotice shown={pending.data.items.length} />}
    </section>
  );
}

function History() {
  const [status, setStatus] = useState<Exclude<ApprovalStatus, "pending"> | "">("");
  const history = useApprovalHistory(status || undefined);
  return (
    <section aria-label="Historique des validations">
      <SectionTitle>Historique</SectionTitle>
      <SelectField
        label="Décision"
        value={status}
        options={DECIDED_STATUSES}
        allLabel="Toutes les décisions"
        onChange={setStatus}
        className="mb-3 max-w-64"
      />
      <div className="panel">
        <QueryStatus query={history} />
        {history.data?.length === 0 && !history.hasNextPage && <Empty>Aucune décision.</Empty>}
        <ul>
          {history.data?.map((approval) => (
            <li
              key={approval.id}
              className="grid gap-x-4 gap-y-1 border-b border-line px-4 py-3 last:border-b-0 md:grid-cols-[11rem_minmax(0,1fr)_9rem] md:items-baseline"
            >
              <ApprovalStatusTag status={approval.status} />
              <div className="min-w-0">
                <Link to={`/approvals/${approval.id}`} className="link">
                  {ACTION_TYPES[approval.action_type]} (n°{approval.id})
                </Link>
                <p className="text-sm [overflow-wrap:anywhere]">{approval.summary}</p>
                <p className="text-sm text-muted">Agent {agentLabel(approval.agent)}</p>
              </div>
              <time
                dateTime={approval.decided_at ?? approval.created_at}
                className="text-sm text-muted md:text-right"
              >
                {formatDateTime(approval.decided_at ?? approval.created_at)}
              </time>
            </li>
          ))}
        </ul>
        <LoadMore query={history} />
      </div>
    </section>
  );
}

function SingleApproval({ id, onOutcome }: { id: number; onOutcome: OnOutcome }) {
  const approval = useApproval(id);
  return (
    <>
      <QueryStatus query={approval} />
      {approval.data && <ApprovalCard approval={approval.data} onOutcome={onOutcome} />}
    </>
  );
}

export function ApprovalsPage() {
  const { approvalId } = useParams();
  const id = parseId(approvalId);
  const [outcome, setOutcome] = useState<DecisionOutcome | null>(null);

  return (
    <>
      <PageHeader title="Validations">
        {approvalId === undefined ? (
          "Rien n'est exécuté sans votre accord"
        ) : (
          <Link to="/approvals" className="link">
            Toutes les validations
          </Link>
        )}
      </PageHeader>
      {outcome && <OutcomeNotice outcome={outcome} onClose={() => setOutcome(null)} />}
      {approvalId === undefined ? (
        <>
          <PendingList onOutcome={setOutcome} />
          <History />
        </>
      ) : id === null ? (
        <Empty>Cette demande n'existe pas.</Empty>
      ) : (
        <SingleApproval key={id} id={id} onOutcome={setOutcome} />
      )}
    </>
  );
}
