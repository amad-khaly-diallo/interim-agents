import { useId, useState } from "react";
import { Link } from "react-router";
import type { AgentAction } from "../api/queries";
import { formatDay, formatDuration, formatInteger, formatTimeWithSeconds } from "../lib/format";
import { agentLabel, toolLabel } from "../lib/labels";
import { JsonBlock } from "./PlainText";
import { ActionStatusTag } from "./StatusTag";

/** One line of the agent journal, with its input and output behind a disclosure button. */
export function ActionRow({ action }: { action: AgentAction }) {
  const [open, setOpen] = useState(false);
  const detailsId = useId();
  return (
    <li className="border-b border-line px-4 py-2.5 last:border-b-0">
      <div className="grid gap-x-4 gap-y-1 md:grid-cols-[7.5rem_9rem_minmax(0,1fr)_13rem_9rem] md:items-baseline">
        <time dateTime={action.created_at} className="font-mono text-sm text-muted">
          {formatTimeWithSeconds(action.created_at)}
          <span className="ml-2 md:ml-0 md:block md:text-xs">{formatDay(action.created_at)}</span>
        </time>
        <span className="font-semibold">{agentLabel(action.agent)}</span>
        <div className="min-w-0">
          <button
            type="button"
            aria-expanded={open}
            aria-controls={detailsId}
            onClick={() => setOpen(!open)}
            className="flex max-w-full items-baseline gap-2 text-left [overflow-wrap:anywhere] hover:text-accent"
          >
            <span aria-hidden="true" className={`inline-block text-xs ${open ? "rotate-90" : ""}`}>
              ▶
            </span>
            {toolLabel(action.tool)}
          </button>
        </div>
        <div className="flex flex-wrap items-baseline gap-x-3">
          <ActionStatusTag status={action.status} />
          {action.approval_id !== null && (
            <Link to={`/approvals/${action.approval_id}`} className="link text-sm">
              Validation n°{action.approval_id}
            </Link>
          )}
        </div>
        <span className="font-mono text-sm text-muted md:text-right">
          {formatDuration(action.duration_ms)}
          {action.tokens !== null && (
            <span className="ml-3 md:ml-0 md:block">{formatInteger(action.tokens)} tokens</span>
          )}
        </span>
      </div>
      <div id={detailsId} hidden={!open} className="mt-3">
        {open && (
          <>
            <p className="mb-3 font-mono text-sm [overflow-wrap:anywhere] text-muted">
              Action n°{action.id} : {action.method} {action.path}, code {action.status_code}
            </p>
            <div className="grid gap-4 lg:grid-cols-2">
              <section aria-label="Entrée" className="min-w-0">
                <h2 className="mb-1 text-sm font-semibold">Entrée</h2>
                <JsonBlock value={action.input_json} />
              </section>
              <section aria-label="Sortie" className="min-w-0">
                <h2 className="mb-1 text-sm font-semibold">Sortie</h2>
                <JsonBlock value={action.output_json} />
              </section>
            </div>
          </>
        )}
      </div>
    </li>
  );
}
