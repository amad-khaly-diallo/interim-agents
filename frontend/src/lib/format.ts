const PARIS = "Europe/Paris";

const dateTime = new Intl.DateTimeFormat("fr-FR", {
  timeZone: PARIS,
  day: "2-digit",
  month: "2-digit",
  year: "numeric",
  hour: "2-digit",
  minute: "2-digit",
});
const longDateTime = new Intl.DateTimeFormat("fr-FR", {
  timeZone: PARIS,
  weekday: "long",
  day: "numeric",
  month: "long",
  hour: "2-digit",
  minute: "2-digit",
});
const weekday = new Intl.DateTimeFormat("fr-FR", {
  timeZone: PARIS,
  weekday: "long",
  day: "numeric",
  month: "long",
});
const time = new Intl.DateTimeFormat("fr-FR", {
  timeZone: PARIS,
  hour: "2-digit",
  minute: "2-digit",
});
const timeWithSeconds = new Intl.DateTimeFormat("fr-FR", {
  timeZone: PARIS,
  hour: "2-digit",
  minute: "2-digit",
  second: "2-digit",
});
const day = new Intl.DateTimeFormat("fr-FR", {
  timeZone: PARIS,
  day: "numeric",
  month: "short",
  year: "numeric",
});
const integer = new Intl.NumberFormat("fr-FR");
const isoDay = new Intl.DateTimeFormat("en-CA", {
  timeZone: PARIS,
  year: "numeric",
  month: "2-digit",
  day: "2-digit",
});

export const formatDateTime = (iso: string) => dateTime.format(new Date(iso));
export const formatLongDateTime = (iso: string) => longDateTime.format(new Date(iso));
export const formatWeekday = (iso: string) => weekday.format(new Date(iso));
/** Calendar day in Paris, "2026-12-11": compares two instants as "the same day". */
export const parisDay = (instant: string | number) => isoDay.format(new Date(instant));
export const formatTime = (iso: string) => time.format(new Date(iso));
export const formatTimeWithSeconds = (iso: string) => timeWithSeconds.format(new Date(iso));
export const formatInteger = (value: number) => integer.format(value);

/** Day of a timestamp (in Paris) or of a plain "YYYY-MM-DD" (noon UTC: same day in Paris). */
export const formatDay = (iso: string) =>
  day.format(new Date(iso.length === 10 ? `${iso}T12:00:00Z` : iso));

export function formatDuration(ms: number): string {
  return ms < 1000 ? `${ms} ms` : `${(ms / 1000).toFixed(1).replace(".", ",")} s`;
}

/** Lowercase, without accents: "Évry" matches "evry". */
export const normalize = (text: string) =>
  text.normalize("NFD").replace(/\p{M}/gu, "").toLowerCase().trim();

export function plural(count: number, singular: string, pluralForm = `${singular}s`): string {
  return `${formatInteger(count)} ${count > 1 ? pluralForm : singular}`;
}

/** Route parameter -> positive id, or null. */
export function parseId(value: string | undefined): number | null {
  return value !== undefined && /^[1-9]\d{0,9}$/.test(value) ? Number(value) : null;
}
