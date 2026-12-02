import { useState } from "react";
import { useAgentActions, type AgentActionStatus } from "../api/queries";
import { ActionRow } from "../components/ActionRow";
import { SelectField } from "../components/fields";
import { PageHeader } from "../components/PageHeader";
import { Empty, LoadMore, QueryStatus } from "../components/states";
import { ACTION_STATUSES, AGENTS } from "../lib/labels";

export function AgentsPage() {
  const [agent, setAgent] = useState("");
  const [status, setStatus] = useState<AgentActionStatus | "">("");
  const actions = useAgentActions({ agent: agent || undefined, status: status || undefined });

  return (
    <>
      <PageHeader title="Agents">
        Chaque appel d'un agent à l'API, le plus récent en premier
      </PageHeader>
      <div className="mb-4 grid max-w-xl gap-3 sm:grid-cols-2">
        <SelectField
          label="Agent"
          value={agent}
          options={AGENTS}
          allLabel="Tous les agents"
          onChange={setAgent}
        />
        <SelectField
          label="Statut"
          value={status}
          options={ACTION_STATUSES}
          allLabel="Tous les statuts"
          onChange={setStatus}
        />
      </div>
      <section aria-label="Journal des actions" className="panel">
        <QueryStatus query={actions} />
        {actions.data?.length === 0 && (
          <Empty>
            {agent || status
              ? "Aucune action ne correspond à ces filtres."
              : "Aucune action pour l'instant. Elles apparaîtront ici dès qu'un agent travaillera."}
          </Empty>
        )}
        {actions.data && actions.data.length > 0 && (
          <ol>
            {actions.data.map((action) => (
              <ActionRow key={action.id} action={action} />
            ))}
          </ol>
        )}
        <LoadMore query={actions} />
      </section>
    </>
  );
}
