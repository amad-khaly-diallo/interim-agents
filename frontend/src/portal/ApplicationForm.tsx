import {
  useEffect,
  useId,
  useRef,
  useState,
  type InputHTMLAttributes,
  type ReactNode,
  type TextareaHTMLAttributes,
} from "react";
import {
  allTags,
  CV_MAX_LENGTH,
  CvFileError,
  readCvFile,
  textLength,
  type FieldName,
  type FormErrors,
  type FormValues,
  type TagValue,
} from "./application-form";
import { formatInteger } from "../lib/format";

function FieldError({ id, message }: { id: string; message: string | undefined }) {
  if (message === undefined) return null;
  return (
    <p id={id} className="mt-1 font-semibold text-alert">
      {message}
    </p>
  );
}

/** What ties a control to its hint and its error, and lets the form find the first error. */
function describedBy(id: string, hint: boolean, error: string | undefined) {
  const ids = [hint && `${id}-hint`, error !== undefined && `${id}-error`].filter(Boolean);
  return {
    id,
    "aria-invalid": error !== undefined,
    "aria-describedby": ids.length > 0 ? ids.join(" ") : undefined,
  };
}

function Label(props: { id: string; optional?: boolean; children: ReactNode }) {
  return (
    <label htmlFor={props.id} className="mb-1 block font-semibold">
      {props.children}
      {props.optional && <span className="font-normal text-muted"> (facultatif)</span>}
    </label>
  );
}

interface TextFieldProps extends InputHTMLAttributes<HTMLInputElement> {
  label: string;
  error: string | undefined;
  onText: (text: string) => void;
}

function TextField({ label, error, onText, required, ...input }: TextFieldProps) {
  const id = useId();
  return (
    <div>
      <Label id={id} optional={!required}>
        {label}
      </Label>
      <input
        {...input}
        {...describedBy(id, false, error)}
        required={required}
        className="control"
        onChange={(event) => onText(event.target.value)}
      />
      <FieldError id={`${id}-error`} message={error} />
    </div>
  );
}

interface TagFieldProps {
  label: string;
  example: string;
  value: TagValue;
  error: string | undefined;
  onChange: (value: TagValue) => void;
}

function TagField({ label, example, value, error, onChange }: TagFieldProps) {
  const id = useId();
  const input = useRef<HTMLInputElement>(null);
  const add = () => {
    onChange({ items: allTags(value), draft: "" });
    input.current?.focus();
  };
  return (
    <div>
      <Label id={id} optional>
        {label}
      </Label>
      <p id={`${id}-hint`} className="mb-1 text-sm text-muted">
        Exemple : {example}
      </p>
      <div className="flex gap-2">
        <input
          {...describedBy(id, true, error)}
          ref={input}
          type="text"
          autoComplete="off"
          enterKeyHint="done"
          className="control"
          value={value.draft}
          onChange={(event) => onChange({ ...value, draft: event.target.value })}
          onKeyDown={(event) => {
            // Enter adds the word; with an empty field it submits the form, as everywhere else.
            if (event.key !== "Enter" || value.draft.trim() === "") return;
            event.preventDefault();
            if (!event.nativeEvent.isComposing) add();
          }}
        />
        <button
          type="button"
          className="btn btn-secondary"
          aria-label={`Ajouter à : ${label.toLowerCase()}`}
          onClick={add}
        >
          Ajouter
        </button>
      </div>
      <FieldError id={`${id}-error`} message={error} />
      {value.items.length > 0 && (
        <ul aria-label={label} className="mt-2 flex flex-wrap gap-2">
          {value.items.map((item) => (
            <li
              key={item}
              className="flex max-w-full items-center rounded border border-line bg-accent-soft pl-3"
            >
              <span className="min-w-0 [overflow-wrap:anywhere]">{item}</span>
              <button
                type="button"
                className="grid size-11 shrink-0 place-items-center"
                aria-label={`Retirer ${item}`}
                onClick={() => {
                  onChange({ ...value, items: value.items.filter((other) => other !== item) });
                  input.current?.focus();
                }}
              >
                <svg
                  viewBox="0 0 16 16"
                  className="size-4"
                  stroke="currentColor"
                  aria-hidden="true"
                >
                  <path d="m4 4 8 8M12 4l-8 8" strokeWidth="1.75" strokeLinecap="round" />
                </svg>
              </button>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}

function CvTextArea(
  props: TextareaHTMLAttributes<HTMLTextAreaElement> & { id: string; length: number },
) {
  const { length, ...textarea } = props;
  const over = length > CV_MAX_LENGTH;
  return (
    <>
      {/* No maxLength: the browser would silently cut a pasted CV. */}
      <textarea {...textarea} rows={12} className="control py-2" />
      <p
        id={`${props.id}-hint`}
        className={`text-sm ${over ? "font-semibold text-alert" : "text-muted"}`}
      >
        {formatInteger(length)} / {formatInteger(CV_MAX_LENGTH)} caractères
      </p>
    </>
  );
}

function CvField(props: {
  value: string;
  error: string | undefined;
  onChange: (text: string) => void;
}) {
  const id = useId();
  const fileId = useId();
  const [loaded, setLoaded] = useState("");
  const [fileError, setFileError] = useState<string>();

  const load = async (file: File) => {
    setLoaded("");
    setFileError(undefined);
    try {
      props.onChange(await readCvFile(file));
      setLoaded(
        `Le texte de « ${file.name} » est dans la zone ci-dessous. Vous pouvez le corriger.`,
      );
    } catch (error) {
      setFileError(error instanceof CvFileError ? error.message : "Ce fichier n'a pas pu être lu.");
    }
  };

  return (
    <div className="space-y-4">
      <div>
        <Label id={fileId} optional>
          Charger un fichier texte (.txt)
        </Label>
        <p id={`${fileId}-hint`} className="mb-1 text-sm text-muted">
          Son texte remplace celui de la zone ci-dessous. Le fichier reste sur votre appareil.
        </p>
        <input
          {...describedBy(fileId, true, undefined)}
          type="file"
          accept=".txt,text/plain"
          className="control py-1.5 file:mr-3 file:min-h-8 file:rounded file:border-0 file:bg-accent-soft file:px-3 file:font-semibold file:text-accent"
          onChange={(event) => {
            const file = event.target.files?.[0];
            event.target.value = ""; // choosing the same file again must work
            if (file) void load(file);
          }}
        />
        <p role="status" className="mt-1 [overflow-wrap:anywhere]">
          {loaded}
        </p>
        {fileError !== undefined && (
          <p role="alert" className="mt-1 font-semibold text-alert">
            {fileError}
          </p>
        )}
      </div>
      <div>
        <Label id={id}>Texte de votre CV</Label>
        <CvTextArea
          {...describedBy(id, true, props.error)}
          required
          value={props.value}
          length={textLength(props.value)}
          onChange={(event) => props.onChange(event.target.value)}
        />
        <FieldError id={`${id}-error`} message={props.error} />
      </div>
    </div>
  );
}

function Section({ title, children }: { title: string; children: ReactNode }) {
  return (
    <fieldset className="space-y-4">
      <legend className="mb-3 text-lg font-bold">{title}</legend>
      {children}
    </fieldset>
  );
}

export function ApplicationForm(props: {
  values: FormValues;
  errors: FormErrors;
  attempt: number;
  sending: boolean;
  failure: string | null;
  onChange: (change: Partial<FormValues>) => void;
  onSubmit: () => void;
}) {
  const { values, errors, attempt, sending, failure, onChange, onSubmit } = props;
  const form = useRef<HTMLFormElement>(null);
  const consentId = useId();

  useEffect(() => {
    if (attempt === 0) return;
    form.current?.querySelector<HTMLElement>('[aria-invalid="true"]')?.focus();
  }, [attempt]);

  const text = (name: Exclude<FieldName, "skills" | "certifications" | "consent">) => ({
    name,
    value: values[name],
    error: errors[name],
    onText: (value: string) => onChange({ [name]: value }),
  });

  return (
    <form
      ref={form}
      noValidate
      method="post" // never the fields in the URL, even if the script failed
      aria-label="Candidature"
      className="mt-8 max-w-2xl space-y-8"
      onSubmit={(event) => {
        event.preventDefault();
        onSubmit();
      }}
    >
      <Section title="Vous">
        <div className="grid gap-4 sm:grid-cols-2">
          <TextField label="Prénom" required autoComplete="given-name" {...text("first_name")} />
          <TextField label="Nom" required autoComplete="family-name" {...text("last_name")} />
        </div>
      </Section>
      <Section title="Vous contacter">
        <TextField label="Email" type="email" required autoComplete="email" {...text("email")} />
        <div className="grid gap-4 sm:grid-cols-2">
          <TextField label="Téléphone" type="tel" autoComplete="tel" {...text("phone")} />
          <TextField label="Ville" autoComplete="address-level2" {...text("city")} />
        </div>
      </Section>
      <Section title="Votre profil">
        <TagField
          label="Compétences"
          example="préparation de commandes"
          value={values.skills}
          error={errors.skills}
          onChange={(skills) => onChange({ skills })}
        />
        <TagField
          label="Certifications"
          example="CACES R489"
          value={values.certifications}
          error={errors.certifications}
          onChange={(certifications) => onChange({ certifications })}
        />
        <div className="sm:max-w-64">
          <TextField label="Disponible à partir du" type="date" {...text("availability")} />
        </div>
      </Section>
      <Section title="Votre CV">
        <CvField
          value={values.cv_text}
          error={errors.cv_text}
          onChange={(cv_text) => onChange({ cv_text })}
        />
      </Section>

      {/* Honeypot: out of sight, of the tab order and of screen readers. Only bots fill it. */}
      <div aria-hidden="true" className="absolute -left-[10000px] size-px overflow-hidden">
        <label>
          Site web
          <input
            type="text"
            name="website"
            tabIndex={-1}
            autoComplete="off"
            value={values.website}
            onChange={(event) => onChange({ website: event.target.value })}
          />
        </label>
      </div>

      <Section title="Vos données">
        <ul className="list-disc space-y-1 pl-5">
          <li>Elles servent à étudier votre candidature et à organiser un entretien.</li>
          <li>Une IA aide à évaluer les candidatures ; un humain prend les décisions.</li>
          <li>Pour faire effacer vos données, contactez l'agence.</li>
          <li>
            <strong>Démonstration : n'indiquez que des informations fictives.</strong>
          </li>
        </ul>
        <div>
          <label
            htmlFor={consentId}
            className="flex min-h-11 cursor-pointer items-start gap-3 py-2"
          >
            <input
              {...describedBy(consentId, false, errors.consent)}
              type="checkbox"
              required
              className="mt-0.5 size-5 shrink-0 accent-accent"
              checked={values.consent}
              onChange={(event) => onChange({ consent: event.target.checked })}
            />
            <span>
              J'accepte que l'agence utilise ces informations pour étudier ma candidature, avec
              l'aide d'une IA.
            </span>
          </label>
          <FieldError id={`${consentId}-error`} message={errors.consent} />
        </div>
      </Section>

      {failure !== null && (
        <p role="alert" className="border-l-4 border-alert bg-alert-soft px-4 py-3">
          {failure}
        </p>
      )}
      <button type="submit" className="btn btn-primary w-full sm:w-auto" disabled={sending}>
        {sending ? "Envoi…" : "Envoyer ma candidature"}
      </button>
    </form>
  );
}
