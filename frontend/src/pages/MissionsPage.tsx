import { useState } from "react";
import { Link, useParams } from "react-router";
import type { Schemas } from "../api/client";
import { formatCount } from "../api/pagination";
import {
  useApplications,
  useCandidates,
  useClients,
  useMission,
  useMissions,
  type Client,
  type Mission,
} from "../api/queries";
import { BookingInvitation } from "../components/BookingInvitation";
import { SearchField, SelectField } from "../components/fields";
import { PageHeader } from "../components/PageHeader";
import { ScoreDetails } from "../components/Score";
import { Empty, QueryStatus, TruncatedNotice } from "../components/states";
import { ApplicationStatusTag, MissionStatusTag } from "../components/StatusTag";
import { formatDay, normalize, parseId, plural } from "../lib/format";
import { authorLabel, MISSION_STATUSES, SECTORS } from "../lib/labels";

function MissionItem(props: { mission: Mission; client: Client | undefined; selected: boolean }) {
  const { mission, client, selected } = props;
  return (
    <li
      className={`relative border-b border-l-4 border-b-line px-4 py-3 last:border-b-0 hover:bg-accent-soft ${
        selected ? "border-l-accent bg-accent-soft" : "border-l-transparent"
      }`}
    >
      <div className="flex flex-wrap items-baseline justify-between gap-x-3">
        <Link
          to={`/missions/${mission.id}`}
          aria-current={selected ? "true" : undefined}
          className="min-w-0 font-semibold [overflow-wrap:anywhere] after:absolute after:inset-0"
        >
          {mission.title}
        </Link>
        <MissionStatusTag status={mission.status} />
      </div>
      <p className="text-sm">
        {client?.name ?? `Client n°${mission.client_id}`}, {SECTORS[mission.sector].toLowerCase()}
      </p>
      <p className="text-sm text-muted">
        {plural(mission.positions, "poste")}, du {formatDay(mission.start_date)} au{" "}
        {formatDay(mission.end_date)}
      </p>
    </li>
  );
}

function MissionApplications({ missionId }: { missionId: number }) {
  const applications = useApplications({ mission_id: missionId });
  const candidates = useCandidates();
  const names = new Map(
    candidates.data?.items.map(({ id, first_name, last_name }) => [
      id,
      `${first_name} ${last_name}`,
    ]),
  );
  return (
    <section aria-label="Candidatures de la mission" className="border-t border-line">
      <h3 className="px-4 pt-4 text-lg font-bold sm:px-5">
        Candidatures{applications.data && ` (${formatCount(applications.data)})`}
      </h3>
      <p className="px-4 text-sm text-muted sm:px-5">Du meilleur score au plus faible</p>
      <QueryStatus query={applications} />
      {applications.data?.items.length === 0 && <Empty>Aucune candidature pour l'instant.</Empty>}
      <ol className="mt-2">
        {applications.data?.items.map((application) => (
          <li key={application.id} className="space-y-1 border-t border-line px-4 py-3 sm:px-5">
            <div className="flex flex-wrap items-baseline justify-between gap-x-4">
              <Link to={`/candidates/${application.candidate_id}`} className="link">
                {names.get(application.candidate_id) ?? `Candidat n°${application.candidate_id}`}
              </Link>
              <ApplicationStatusTag status={application.status} />
            </div>
            <ScoreDetails score={application.score} explanation={application.score_explanation} />
            <p className="text-sm text-muted">Créée par {authorLabel(application.created_by)}</p>
            <BookingInvitation application={application} />
          </li>
        ))}
      </ol>
      {applications.data?.truncated && <TruncatedNotice shown={applications.data.items.length} />}
    </section>
  );
}

function MissionDetails({ id, clients }: { id: number; clients: Map<number, Client> }) {
  const query = useMission(id);
  const mission = query.data;
  const client = mission && clients.get(mission.client_id);
  const facts: [string, string][] = mission
    ? [
        ["Client", client?.name ?? `Client n°${mission.client_id}`],
        ["Contact", client?.contact_name ?? "Non renseigné"],
        ["Adresse", client?.address ?? "Non renseignée"],
        ["Secteur", SECTORS[mission.sector]],
        ["Dates", `Du ${formatDay(mission.start_date)} au ${formatDay(mission.end_date)}`],
        ["Postes", String(mission.positions)],
        ["Compétences", mission.required_skills.join(", ") || "Aucune exigence"],
        ["Origine", `Créée par ${authorLabel(mission.created_by)}`],
      ]
    : [];
  return (
    <section aria-label="Détail de la mission" className="panel self-start">
      <Link to="/missions" className="link inline-block px-4 pt-4 lg:hidden">
        Retour à la liste
      </Link>
      <QueryStatus query={query} />
      {mission && (
        <>
          <div className="p-4 sm:p-5">
            <div className="flex flex-wrap items-baseline justify-between gap-x-4">
              <h2 className="text-xl font-bold [overflow-wrap:anywhere]">{mission.title}</h2>
              <MissionStatusTag status={mission.status} />
            </div>
            <dl className="mt-4 grid grid-cols-[7rem_minmax(0,1fr)] gap-x-4 gap-y-1.5">
              {facts.map(([label, value]) => (
                <div key={label} className="contents">
                  <dt className="text-sm text-muted">{label}</dt>
                  <dd className="[overflow-wrap:anywhere]">{value}</dd>
                </div>
              ))}
            </dl>
          </div>
          <MissionApplications missionId={mission.id} />
        </>
      )}
    </section>
  );
}

export function MissionsPage() {
  const selectedId = parseId(useParams().missionId);
  const [search, setSearch] = useState("");
  const [status, setStatus] = useState<Schemas["MissionStatus"] | "">("");
  const [sector, setSector] = useState<Schemas["Sector"] | "">("");
  const missions = useMissions();
  const clientsQuery = useClients();
  const clients = new Map(clientsQuery.data?.items.map((client) => [client.id, client]));
  const needle = normalize(search);
  const found = missions.data?.items.filter(
    (mission) =>
      (status === "" || mission.status === status) &&
      (sector === "" || mission.sector === sector) &&
      normalize(`${mission.title} ${clients.get(mission.client_id)?.name ?? ""}`).includes(needle),
  );

  return (
    <>
      <PageHeader title="Missions">
        {missions.data && `${formatCount(missions.data)} au total`}
      </PageHeader>
      <div className={selectedId === null ? "" : "hidden lg:block"}>
        <div className="mb-4 grid max-w-3xl gap-3 sm:grid-cols-3">
          <SearchField label="Rechercher (titre, client)" value={search} onChange={setSearch} />
          <SelectField
            label="Statut"
            value={status}
            options={MISSION_STATUSES}
            allLabel="Tous les statuts"
            onChange={setStatus}
          />
          <SelectField
            label="Secteur"
            value={sector}
            options={SECTORS}
            allLabel="Tous les secteurs"
            onChange={setSector}
          />
        </div>
      </div>
      <div className="grid gap-4 lg:grid-cols-[minmax(0,2fr)_minmax(0,3fr)]">
        <section
          aria-label="Liste des missions"
          className={`panel self-start ${selectedId === null ? "" : "hidden lg:block"}`}
        >
          <QueryStatus query={missions} />
          {clientsQuery.isError && (
            <p role="alert" className="px-4 py-2 text-sm text-alert">
              Les noms des clients n'ont pas pu être chargés.
            </p>
          )}
          {found?.length === 0 && (
            <Empty>
              {missions.data?.items.length === 0
                ? "Aucune mission enregistrée."
                : "Aucune mission ne correspond à ces filtres."}
            </Empty>
          )}
          <ul>
            {found?.map((mission) => (
              <MissionItem
                key={mission.id}
                mission={mission}
                client={clients.get(mission.client_id)}
                selected={mission.id === selectedId}
              />
            ))}
          </ul>
          {missions.data?.truncated && <TruncatedNotice shown={missions.data.items.length} />}
        </section>
        {selectedId === null ? (
          <p className="hidden p-4 text-muted lg:block">
            Choisissez une mission pour voir son client et ses candidatures.
          </p>
        ) : (
          <MissionDetails key={selectedId} id={selectedId} clients={clients} />
        )}
      </div>
    </>
  );
}
