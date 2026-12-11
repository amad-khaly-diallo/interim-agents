import { useId, useState } from "react";
import { Link } from "react-router";
import { ApiError, errorMessage, isUnknownResult } from "../api/errors";
import type { Schemas } from "../api/http";
import {
  ROBOT_COMMANDS_SHOWN,
  useApplication,
  useCandidate,
  useRobotCommands,
  useScheduledInterviews,
  useSendRobotCommand,
  useSlotsAround,
  type Interview,
  type RobotCommand,
  type RobotCommandInput,
  type Slot,
} from "../api/queries";
import { ConfirmPanel } from "../components/ConfirmPanel";
import { PageHeader, SectionTitle } from "../components/PageHeader";
import { PlainText } from "../components/PlainText";
import { Empty, QueryStatus } from "../components/states";
import { RobotCommandStatusTag } from "../components/StatusTag";
import { formatDateTime, formatTime, parisDay } from "../lib/format";
import { authorLabel, DESTINATIONS, ROBOT_COMMANDS } from "../lib/labels";

type Kind = Schemas["RobotCommandType"];
type Destination = Schemas["RobotDestination"];
type GreetBy = "name" | "interview";

// Same rules as backend/app/schemas/robot_command.py: checked here for a quick answer, the
// API stays the judge.
export const NAME_MAX = 25;
export const ANNOUNCE_MAX = 200;
const LETTER = "A-Za-z\u00c0-\u00d6\u00d8-\u00f6\u00f8-\u00ff\u0100-\u017f";
const WORD = `[${LETTER}]+(?:['\\-][${LETTER}]+)*`;
const FIRST_NAME = new RegExp(`^${WORD}(?: ${WORD})?$`);
const ANNOUNCE = new RegExp(`^[${LETTER}0-9 .,;:!?'\u2019"\u00ab\u00bb\\-()/%\u20ac&@]+$`);
export const ANNOUNCE_PUNCTUATION = ". , ; : ! ? ' ’ \" « » - ( ) / % € & @";

const NAME_RULE = `Prénom seul : 2 mots au plus, ${NAME_MAX} caractères, lettres latines, trait d'union ou apostrophe.`;
const ANNOUNCE_RULE = `Une seule ligne de ${ANNOUNCE_MAX} caractères au plus : lettres latines, chiffres, espaces et ponctuation ${ANNOUNCE_PUNCTUATION}`;

const KINDS = Object.keys(ROBOT_COMMANDS) as Kind[];
const DESTINATION_KEYS = Object.keys(DESTINATIONS) as Destination[];

interface Draft {
  kind: Kind;
  greetBy: GreetBy;
  name: string;
  interview: { id: number; label: string } | null;
  destination: Destination | "";
  text: string;
}

const EMPTY: Draft = {
  kind: "greet",
  greetBy: "name",
  name: "",
  interview: null,
  destination: "",
  text: "",
};

/** Ready to send, with what the confirmation must say. */
interface Prepared {
  body: RobotCommandInput;
  /** Greeting by interview: which one, in words. */
  interviewLabel: string | null;
}

/** What will be sent, or why it cannot be yet. */
function build(draft: Draft): Prepared | { problem: string } {
  switch (draft.kind) {
    case "greet": {
      if (draft.greetBy === "interview") {
        if (draft.interview === null) return { problem: "Choisissez l'entretien du jour." };
        return {
          body: { command: "greet", payload: { interview_id: draft.interview.id } },
          interviewLabel: draft.interview.label,
        };
      }
      const name = draft.name.trim().replace(/\u2019/g, "'");
      if (name === "") return { problem: "Indiquez le prénom du visiteur." };
      if (name.length > NAME_MAX || !FIRST_NAME.test(name)) return { problem: NAME_RULE };
      return { body: { command: "greet", payload: { name } }, interviewLabel: null };
    }
    case "guide":
      if (draft.destination === "") return { problem: "Choisissez un lieu." };
      return {
        body: { command: "guide", payload: { destination: draft.destination } },
        interviewLabel: null,
      };
    case "announce": {
      const text = draft.text.trim();
      if (text === "") return { problem: "Écrivez le texte de l'annonce." };
      if (!ANNOUNCE.test(text)) return { problem: `Caractère non accepté. ${ANNOUNCE_RULE}` };
      return { body: { command: "announce", payload: { text } }, interviewLabel: null };
    }
    case "idle":
      return { body: { command: "idle" }, interviewLabel: null };
  }
}

/** `detail` of the 422 answers about an interview (backend/app/services/robot_commands.py). */
const INTERVIEW_REFUSALS: Record<string, string> = {
  "This interview is cancelled":
    "Cet entretien a été annulé : la borne ne peut pas accueillir ce candidat.",
  "This interview is not scheduled today": "Cet entretien n'est pas prévu aujourd'hui.",
};

export function sendErrorMessage(error: Error, body: RobotCommandInput): string {
  if (isUnknownResult(error)) {
    return "Résultat inconnu : la réponse de l'API n'est pas arrivée. Vérifiez la liste des dernières commandes avant de recommencer.";
  }
  if (!(error instanceof ApiError)) return errorMessage(error);
  const byInterview = body.command === "greet" && body.payload.interview_id != null;
  if (error.status === 404 && byInterview) {
    return "Cet entretien n'existe pas ou a été supprimé. Actualisez la liste des entretiens du jour.";
  }
  if (error.status === 422) {
    const known = INTERVIEW_REFUSALS[error.detail ?? ""];
    if (known !== undefined) return known;
    switch (body.command) {
      case "greet":
        return byInterview
          ? "Cet entretien ne peut pas être utilisé pour accueillir le candidat."
          : `Le prénom n'a pas été accepté. ${NAME_RULE}`;
      case "announce":
        return `Le texte n'a pas été accepté. ${ANNOUNCE_RULE}`;
      case "guide":
        return "Le lieu choisi n'a pas été accepté.";
      case "idle":
        return "L'API a refusé la commande.";
    }
  }
  if (error.status === 429) {
    return "Quota de commandes de la borne atteint. Réessayez dans quelques minutes.";
  }
  return errorMessage(error);
}

function Preview({ prepared }: { prepared: Prepared }) {
  const { body, interviewLabel } = prepared;
  switch (body.command) {
    case "greet":
      return interviewLabel !== null ? (
        <p>
          La borne saluera par son prénom le candidat de l'entretien{" "}
          <strong>{interviewLabel}</strong> et l'invitera à s'installer.
        </p>
      ) : (
        <p>
          La borne saluera <strong>{body.payload.name}</strong> à voix haute et l'invitera à
          s'installer.
        </p>
      );
    case "guide":
      return (
        <p>
          La borne indiquera le chemin vers{" "}
          <strong>{DESTINATIONS[body.payload.destination]}</strong>.
        </p>
      );
    case "announce":
      return (
        <>
          <p className="mb-2">La borne prononcera ce texte à voix haute, tel quel :</p>
          <PlainText
            text={body.payload.text}
            className="border-l-4 border-accent bg-surface px-4 py-3 text-base"
          />
        </>
      );
    case "idle":
      return <p>La borne effacera le message en cours et reviendra à l'écran d'accueil.</p>;
  }
}

function ChoiceCard(props: {
  name: string;
  checked: boolean;
  onChange: () => void;
  children: React.ReactNode;
}) {
  return (
    <label
      className={`flex min-h-11 items-center gap-3 rounded border px-3 py-2 has-focus-visible:outline-2 has-focus-visible:outline-accent ${
        props.checked
          ? "border-accent bg-accent-soft font-semibold"
          : "border-line hover:border-control"
      }`}
    >
      <input
        type="radio"
        name={props.name}
        checked={props.checked}
        onChange={props.onChange}
        className="size-4 shrink-0 accent-accent"
      />
      <span className="min-w-0">{props.children}</span>
    </label>
  );
}

function CandidateLabel({ applicationId }: { applicationId: number }) {
  const application = useApplication(applicationId);
  if (!application.data) return <>{`candidature n°${applicationId}`}</>;
  return <CandidateName id={application.data.candidate_id} />;
}

function CandidateName({ id }: { id: number }) {
  const { data } = useCandidate(id);
  return <>{data ? `${data.first_name} ${data.last_name}` : `candidat n°${id}`}</>;
}

/** Scheduled interviews whose slot starts today (Europe/Paris), earliest first. */
function TodayInterviews(props: {
  selected: number | null;
  onSelect: (choice: { id: number; label: string }) => void;
  describedBy?: string;
}) {
  const [now] = useState(() => Date.now());
  const interviews = useScheduledInterviews();
  const slots = useSlotsAround(now);
  const today = parisDay(now);
  const byId = new Map<number, Slot>(slots.data?.items.map((slot) => [slot.id, slot]));
  const todays = (interviews.data?.items ?? [])
    .flatMap((interview): { interview: Interview; slot: Slot }[] => {
      const slot = byId.get(interview.slot_id);
      return slot && parisDay(slot.starts_at) === today ? [{ interview, slot }] : [];
    })
    .sort((a, b) => a.slot.starts_at.localeCompare(b.slot.starts_at));
  const loaded = interviews.data !== undefined && slots.data !== undefined;

  return (
    <fieldset aria-describedby={props.describedBy}>
      <legend className="mb-1 text-sm font-semibold">Entretien du jour</legend>
      <QueryStatus query={interviews} label="Chargement des entretiens…" />
      {!interviews.error && <QueryStatus query={slots} label="Chargement des créneaux…" />}
      {loaded && todays.length === 0 && (
        <p className="py-2 text-sm text-muted">Aucun entretien programmé aujourd'hui.</p>
      )}
      {todays.length > 0 && (
        <div className="grid gap-2">
          {todays.map(({ interview, slot }) => {
            const time = formatTime(slot.starts_at);
            return (
              <ChoiceCard
                key={interview.id}
                name="robot-interview"
                checked={props.selected === interview.id}
                onChange={() =>
                  props.onSelect({ id: interview.id, label: `de ${time} (n°${interview.id})` })
                }
              >
                {time} · <CandidateLabel applicationId={interview.application_id} />
                <span className="block text-sm font-normal text-muted">avec {slot.recruiter}</span>
              </ChoiceCard>
            );
          })}
        </div>
      )}
      <p className="mt-1 text-sm text-muted">
        La borne ne prononce que le prénom, lu par le serveur.
      </p>
    </fieldset>
  );
}

function CommandForm() {
  const [draft, setDraft] = useState<Draft>(EMPTY);
  const [confirming, setConfirming] = useState<Prepared | null>(null);
  const [problem, setProblem] = useState<string | null>(null);
  const [result, setResult] = useState<{ ok: boolean; message: string } | null>(null);
  const send = useSendRobotCommand();
  const ids = {
    name: useId(),
    nameHint: useId(),
    place: useId(),
    text: useId(),
    counter: useId(),
    problem: useId(),
  };
  const problemId = problem !== null ? ids.problem : undefined;

  const update = (patch: Partial<Draft>) => {
    setDraft((current) => ({ ...current, ...patch }));
    setProblem(null);
    setResult(null);
  };

  const prepare = (event: React.FormEvent) => {
    event.preventDefault();
    const built = build(draft);
    if ("problem" in built) {
      setProblem(built.problem);
      return;
    }
    setResult(null);
    setConfirming(built);
  };

  const confirm = ({ body }: Prepared) => {
    send.mutate(body, {
      onSuccess: () => {
        setConfirming(null);
        setDraft((current) => ({ ...EMPTY, kind: current.kind, greetBy: current.greetBy }));
        setResult({ ok: true, message: "Commande envoyée à la borne." });
      },
      onError: (error) => {
        setConfirming(null);
        setResult({ ok: false, message: sendErrorMessage(error, body) });
      },
    });
  };

  return (
    <form onSubmit={prepare} className="panel space-y-5 p-4 sm:p-5" noValidate>
      <fieldset disabled={confirming !== null} className="space-y-5">
        <fieldset>
          <legend className="mb-2 font-semibold">Que doit faire la borne ?</legend>
          <div className="grid gap-2 sm:grid-cols-2">
            {KINDS.map((kind) => (
              <ChoiceCard
                key={kind}
                name="robot-command"
                checked={draft.kind === kind}
                onChange={() => update({ kind })}
              >
                {ROBOT_COMMANDS[kind]}
              </ChoiceCard>
            ))}
          </div>
        </fieldset>

        {draft.kind === "greet" && (
          <>
            <fieldset>
              <legend className="mb-2 text-sm font-semibold">Accueillir par</legend>
              <div className="grid grid-cols-2 gap-2">
                <ChoiceCard
                  name="robot-greet-by"
                  checked={draft.greetBy === "name"}
                  onChange={() => update({ greetBy: "name" })}
                >
                  Prénom
                </ChoiceCard>
                <ChoiceCard
                  name="robot-greet-by"
                  checked={draft.greetBy === "interview"}
                  onChange={() => update({ greetBy: "interview" })}
                >
                  Entretien du jour
                </ChoiceCard>
              </div>
            </fieldset>
            {draft.greetBy === "name" ? (
              <div>
                <label htmlFor={ids.name} className="mb-1 block text-sm font-semibold">
                  Prénom du visiteur
                </label>
                <input
                  id={ids.name}
                  className="control"
                  value={draft.name}
                  maxLength={NAME_MAX}
                  autoComplete="off"
                  aria-invalid={problem !== null}
                  aria-describedby={[ids.nameHint, problemId].filter(Boolean).join(" ")}
                  onChange={(event) => update({ name: event.target.value })}
                />
                <p id={ids.nameHint} className="mt-1 text-sm text-muted">
                  Prénom seul, 2 mots max ({NAME_MAX} caractères) : il sera affiché et prononcé dans
                  le hall.
                </p>
              </div>
            ) : (
              <TodayInterviews
                selected={draft.interview?.id ?? null}
                onSelect={(interview) => update({ interview })}
                describedBy={problemId}
              />
            )}
          </>
        )}

        {draft.kind === "guide" && (
          <div>
            <label htmlFor={ids.place} className="mb-1 block text-sm font-semibold">
              Lieu
            </label>
            <select
              id={ids.place}
              className="control"
              value={draft.destination}
              aria-invalid={problem !== null}
              aria-describedby={problemId}
              onChange={(event) =>
                update({
                  destination: DESTINATION_KEYS.find((key) => key === event.target.value) ?? "",
                })
              }
            >
              <option value="">Choisir un lieu</option>
              {DESTINATION_KEYS.map((key) => (
                <option key={key} value={key}>
                  {DESTINATIONS[key].charAt(0).toUpperCase() + DESTINATIONS[key].slice(1)}
                </option>
              ))}
            </select>
          </div>
        )}

        {draft.kind === "announce" && (
          <div>
            <label htmlFor={ids.text} className="mb-1 block text-sm font-semibold">
              Texte de l'annonce
            </label>
            <textarea
              id={ids.text}
              className="control min-h-24 py-2"
              rows={3}
              value={draft.text}
              maxLength={ANNOUNCE_MAX}
              aria-invalid={problem !== null}
              aria-describedby={[ids.counter, problemId].filter(Boolean).join(" ")}
              // One line only (API rule): a line break becomes a space.
              onChange={(event) => update({ text: event.target.value.replace(/[\r\n\t]+/g, " ") })}
            />
            <p id={ids.counter} className="mt-1 text-sm text-muted">
              {draft.text.length} / {ANNOUNCE_MAX} caractères, une seule ligne
            </p>
            <p className="text-sm text-muted">
              Lettres, chiffres et ponctuation courante ({ANNOUNCE_PUNCTUATION}).
            </p>
          </div>
        )}

        {draft.kind === "idle" && (
          <p className="text-sm text-muted">
            Efface le message affiché et remet l'écran « Bienvenue chez I-Interim ».
          </p>
        )}

        {problem !== null && (
          <p id={ids.problem} role="alert" className="font-semibold text-alert">
            {problem}
          </p>
        )}

        {confirming === null && (
          <button type="submit" className="btn btn-primary">
            Préparer l'envoi
          </button>
        )}
      </fieldset>

      {confirming !== null && (
        <ConfirmPanel
          label="Envoyer à la borne"
          pending={send.isPending}
          onConfirm={() => confirm(confirming)}
          onCancel={() => setConfirming(null)}
          cancelLabel="Modifier"
        >
          <Preview prepared={confirming} />
          <p className="mt-2 text-sm text-muted">
            La borne exécute les commandes une à une ; une commande non traitée en 10 minutes
            expire.
          </p>
        </ConfirmPanel>
      )}

      {result !== null &&
        (result.ok ? (
          <p role="status" className="font-semibold text-accent">
            {result.message}
          </p>
        ) : (
          <p role="alert" className="border-l-4 border-alert bg-alert-soft px-4 py-3">
            {result.message}
          </p>
        ))}
    </form>
  );
}

/** Text replaced by the 24-hour purge (backend/app/services/robot_commands.py). */
const PURGED_TEXT = "[effacé]";

function CommandItem({ command }: { command: RobotCommand }) {
  return (
    <li className="space-y-1.5 px-4 py-3">
      <div className="flex flex-wrap items-baseline justify-between gap-x-4 gap-y-1">
        <p className="font-semibold">{ROBOT_COMMANDS[command.command]}</p>
        <RobotCommandStatusTag status={command.status} />
      </div>
      {command.text === PURGED_TEXT ? (
        <p className="text-sm text-muted italic">Texte effacé (conservé 24 h au plus).</p>
      ) : (
        <PlainText text={command.text} className="text-base" />
      )}
      <p className="text-sm text-muted">
        Par {authorLabel(command.created_by)}, le {formatDateTime(command.created_at)}
        {command.completed_at !== null && `, traitée à ${formatTime(command.completed_at)}`}
        {command.approval_id !== null && (
          <>
            {" · "}
            <Link to={`/approvals/${command.approval_id}`} className="link">
              Validation n°{command.approval_id}
            </Link>
          </>
        )}
      </p>
    </li>
  );
}

function RecentCommands() {
  const query = useRobotCommands();
  return (
    <section aria-labelledby="robot-recent">
      <SectionTitle aside={<span className="text-sm text-muted">Mise à jour en direct</span>}>
        <span id="robot-recent">Dernières commandes</span>
      </SectionTitle>
      <div className="panel">
        <QueryStatus query={query} label="Chargement des commandes…" />
        {query.data?.length === 0 && (
          <Empty>Aucune commande envoyée à la borne pour l'instant.</Empty>
        )}
        {query.data !== undefined && query.data.length > 0 && (
          <>
            <ul className="divide-y divide-line">
              {query.data.map((command) => (
                <CommandItem key={command.id} command={command} />
              ))}
            </ul>
            {query.data.length >= ROBOT_COMMANDS_SHOWN && (
              <p className="border-t border-line px-4 py-2 text-sm text-muted">
                Seules les {ROBOT_COMMANDS_SHOWN} commandes les plus récentes sont affichées.
              </p>
            )}
          </>
        )}
      </div>
    </section>
  );
}

export function RobotPage() {
  return (
    <>
      <PageHeader title="Borne d'accueil">Commandes envoyées au robot de l'agence</PageHeader>
      <div className="grid items-start gap-8 lg:grid-cols-[minmax(0,28rem)_minmax(0,1fr)]">
        <section aria-labelledby="robot-send">
          <SectionTitle>
            <span id="robot-send">Envoyer une commande</span>
          </SectionTitle>
          <CommandForm />
        </section>
        <RecentCommands />
      </div>
    </>
  );
}
