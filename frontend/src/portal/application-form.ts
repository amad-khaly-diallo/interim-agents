/** Values, limits and checks of the application form. Same limits as the API (schemas/candidate.py). */
import type { PortalApplicationCreate } from "../api/portal-queries";

export const CV_MAX_LENGTH = 20_000;
const MAX_TAGS = 30;
const TAG_MAX_LENGTH = 80;

export interface TagValue {
  items: string[];
  /** Typed but not added yet: kept at submission, so that nothing is silently lost. */
  draft: string;
}

export interface FormValues {
  first_name: string;
  last_name: string;
  email: string;
  phone: string;
  city: string;
  skills: TagValue;
  certifications: TagValue;
  availability: string;
  cv_text: string;
  consent: boolean;
  website: string;
}

export type FieldName = keyof FormValues;
export type FormErrors = Partial<Record<FieldName, string>>;

const NO_TAGS: TagValue = { items: [], draft: "" };
export const EMPTY_FORM: FormValues = {
  first_name: "",
  last_name: "",
  email: "",
  phone: "",
  city: "",
  skills: NO_TAGS,
  certifications: NO_TAGS,
  availability: "",
  cv_text: "",
  consent: false,
  website: "",
};

export function allTags({ items, draft }: TagValue): string[] {
  const added = draft
    .split(/[,;\n]/)
    .map((tag) => tag.trim())
    .filter((tag) => tag !== "");
  return [...new Set([...items, ...added])];
}

/** Counted like the API does: in characters, not in UTF-16 units, without the outer spaces. */
export const textLength = (text: string) => [...text.trim()].length;

const tooLong = (text: string, max: number) =>
  textLength(text) > max ? `${max} caractères au maximum.` : undefined;

function tagsError(value: TagValue): string | undefined {
  const tags = allTags(value);
  if (tags.length > MAX_TAGS) return `${MAX_TAGS} éléments au maximum.`;
  return tags.some((tag) => textLength(tag) > TAG_MAX_LENGTH)
    ? `Chaque élément est limité à ${TAG_MAX_LENGTH} caractères.`
    : undefined;
}

function emailError(email: string): string | undefined {
  if (email.trim() === "") return "Indiquez votre adresse email.";
  return /^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(email.trim())
    ? undefined
    : "Adresse email incorrecte. Exemple : prenom.nom@example.com";
}

export function validate(values: FormValues): FormErrors {
  const errors: FormErrors = {
    first_name:
      values.first_name.trim() === "" ? "Indiquez votre prénom." : tooLong(values.first_name, 100),
    last_name:
      values.last_name.trim() === "" ? "Indiquez votre nom." : tooLong(values.last_name, 100),
    email: emailError(values.email),
    phone: tooLong(values.phone, 30),
    city: tooLong(values.city, 100),
    skills: tagsError(values.skills),
    certifications: tagsError(values.certifications),
    cv_text:
      values.cv_text.trim() === ""
        ? "Ajoutez le texte de votre CV."
        : textLength(values.cv_text) > CV_MAX_LENGTH
          ? "Votre CV dépasse 20 000 caractères : raccourcissez-le."
          : undefined,
    consent: values.consent
      ? undefined
      : "Votre accord est nécessaire pour envoyer la candidature.",
  };
  return Object.fromEntries(Object.entries(errors).filter(([, message]) => message !== undefined));
}

/** Fields refused by the API although they passed the checks above. */
export function refusedFields(fields: string[]): FormErrors {
  const known = fields.filter((field) => Object.hasOwn(EMPTY_FORM, field));
  return Object.fromEntries(
    known.map((field) => [field, "Cette valeur n'a pas été acceptée. Corrigez-la."]),
  );
}

const optional = (text: string) => (text.trim() === "" ? null : text.trim());

export function toRequest(
  values: FormValues,
  missionId: number,
  consent: true,
): PortalApplicationCreate {
  return {
    mission_id: missionId,
    first_name: values.first_name.trim(),
    last_name: values.last_name.trim(),
    email: values.email.trim(),
    phone: optional(values.phone),
    city: optional(values.city),
    skills: allTags(values.skills),
    certifications: allTags(values.certifications),
    availability: optional(values.availability),
    cv_text: values.cv_text.trim(),
    consent,
    website: values.website,
  };
}

export class CvFileError extends Error {}

const TOO_LONG = "Ce fichier dépasse 20 000 caractères : raccourcissez votre CV.";
const NOT_TEXT =
  "Seuls les fichiers texte (.txt) sont acceptés. Pour un PDF ou un document Word, copiez son texte dans la zone ci-dessous.";

/** Reads a .txt CV inside the browser: the file itself is never sent. */
export async function readCvFile(file: File): Promise<string> {
  const isText = file.type === "" || file.type === "text/plain";
  if (!/\.txt$/i.test(file.name) || !isText) throw new CvFileError(NOT_TEXT);
  if (file.size > CV_MAX_LENGTH * 4) throw new CvFileError(TOO_LONG); // 4 bytes per character at most
  let bytes: ArrayBuffer;
  try {
    bytes = await file.arrayBuffer();
  } catch {
    throw new CvFileError("Ce fichier n'a pas pu être lu. Réessayez ou collez son texte.");
  }
  let text: string;
  try {
    text = new TextDecoder("utf-8", { fatal: true }).decode(bytes);
  } catch {
    text = new TextDecoder("windows-1252").decode(bytes); // older Windows text files
  }
  if (text.includes("\0")) throw new CvFileError(NOT_TEXT); // binary file renamed to .txt
  text = text.replace(/\r\n?/g, "\n").trim();
  if (text === "") throw new CvFileError("Ce fichier est vide.");
  if (textLength(text) > CV_MAX_LENGTH) throw new CvFileError(TOO_LONG);
  return text;
}
