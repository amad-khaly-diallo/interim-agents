import { useEffect, useId, useRef, useState } from "react";
import { useDecideApproval, type Approval, type Decision } from "../api/queries";
import { formatDateTime } from "../lib/format";
import { ACTION_TYPES, agentLabel, APPROVE_EFFECTS } from "../lib/labels";
import { ApprovalPayload, ApprovalResult } from "./ApprovalPayload";
import { ApprovalStatusTag } from "./StatusTag";

const NOTE_MAX_LENGTH = 500; // DECISION_NOTE_MAX_LENGTH in the API

export interface DecisionOutcome {
  approvalId: number;
  decision: Decision;
  error: Error | null;
  /** The request as executed by the API (null on failure). */
  result: Approval | null;
}

type OnOutcome = (outcome: DecisionOutcome) => void;

function DecisionForm({ approval, onOutcome }: { approval: Approval; onOutcome: OnOutcome }) {
  const [note, setNote] = useState("");
  const [asked, setAsked] = useState<Decision | null>(null);
  const noteId = useId();
  const confirmation = useRef<HTMLDivElement>(null);
  const decide = useDecideApproval(approval, {
    onDecided: (decision, result) =>
      onOutcome({ approvalId: approval.id, decision, error: null, result }),
    onFailed: (decision, error) =>
      onOutcome({ approvalId: approval.id, decision, error, result: null }),
  });

  // Focus the question, not its "Confirmer" button: pressing Enter twice must not decide.
  // No scroll either: "Confirmer" must not slide under the pointer of a double click.
  useEffect(() => {
    if (asked !== null) confirmation.current?.focus({ preventScroll: true });
  }, [asked]);

  return (
    <div className="space-y-3 border-t border-line pt-4">
      <div className="max-w-2xl">
        <label htmlFor={noteId} className="mb-1 block text-sm font-semibold">
          Note (facultative)
        </label>
        <textarea
          id={noteId}
          rows={2}
          maxLength={NOTE_MAX_LENGTH}
          className="control py-2"
          value={note}
          disabled={decide.isPending}
          onChange={(event) => setNote(event.target.value)}
        />
      </div>
      {asked === null ? (
        <div className="flex flex-wrap gap-3">
          <button type="button" className="btn btn-primary" onClick={() => setAsked("approve")}>
            Valider
          </button>
          <button type="button" className="btn btn-secondary" onClick={() => setAsked("reject")}>
            Refuser
          </button>
        </div>
      ) : (
        <div
          ref={confirmation}
          role="group"
          tabIndex={-1}
          aria-label={asked === "approve" ? "Confirmer la validation" : "Confirmer le refus"}
          className="max-w-2xl border-l-4 border-accent bg-accent-soft px-4 py-3"
        >
          <p className="mb-3">
            {asked === "approve"
              ? APPROVE_EFFECTS[approval.action_type]
              : "La demande de l'agent sera refusée : rien ne sera exécuté."}{" "}
            Cette décision est définitive.
          </p>
          <div className="flex flex-wrap gap-3">
            <button
              type="button"
              className="btn btn-primary"
              disabled={decide.isPending}
              onClick={(event) => {
                if (event.detail > 1) return; // second click of a double click on "Valider"
                decide.mutate({ decision: asked, note });
              }}
            >
              {decide.isPending
                ? "Envoi…"
                : asked === "approve"
                  ? "Confirmer la validation"
                  : "Confirmer le refus"}
            </button>
            <button
              type="button"
              className="btn btn-secondary"
              disabled={decide.isPending}
              onClick={() => setAsked(null)}
            >
              Annuler
            </button>
          </div>
        </div>
      )}
    </div>
  );
}

function DecisionInfo({ approval }: { approval: Approval }) {
  return (
    <div className="space-y-1 border-t border-line pt-3 text-sm">
      <ApprovalResult approval={approval} />
      {approval.decided_at !== null && (
        <p>
          Décision du {formatDateTime(approval.decided_at)}
          {approval.decided_by !== null && ` par ${approval.decided_by}`}
        </p>
      )}
      {approval.decision_note !== null && (
        <p className="break-words whitespace-pre-wrap">Note : {approval.decision_note}</p>
      )}
    </div>
  );
}

export function ApprovalCard({
  approval,
  onOutcome,
}: {
  approval: Approval;
  onOutcome: OnOutcome;
}) {
  const titleId = useId();
  return (
    <article aria-labelledby={titleId} className="panel space-y-4 p-4 sm:p-5">
      <header>
        <div className="flex flex-wrap items-baseline justify-between gap-x-4">
          <h3 id={titleId} className="text-lg font-bold">
            {ACTION_TYPES[approval.action_type]}
          </h3>
          <ApprovalStatusTag status={approval.status} />
        </div>
        <p className="text-sm text-muted">
          Demande n°{approval.id} de l'agent {agentLabel(approval.agent)}, le{" "}
          {formatDateTime(approval.created_at)}
        </p>
      </header>
      <p className="max-w-4xl [overflow-wrap:anywhere]">{approval.summary}</p>
      <ApprovalPayload approval={approval} />
      {approval.status === "pending" ? (
        <DecisionForm approval={approval} onOutcome={onOutcome} />
      ) : (
        <DecisionInfo approval={approval} />
      )}
    </article>
  );
}
