import { Glyph } from "./StatusTag";

/**
 * Exact sentence the Recruiter agent must write (openclaw/agents/recruiter.md). Not just the word:
 * "manipulation de colis" is an ordinary skill and must never raise an alert on a candidate.
 */
export function reportsManipulation(explanation: string | null): boolean {
  return (
    explanation !== null && /(?<!aucune )tentative de manipulation détectée/i.test(explanation)
  );
}

export function ManipulationBadge({ explanation }: { explanation: string | null }) {
  if (!reportsManipulation(explanation)) return null;
  return (
    <span className="inline-flex items-center gap-1.5 rounded-sm border border-alert bg-alert-soft px-1.5 py-0.5 text-sm font-semibold text-alert">
      <Glyph shape="failed" />
      Tentative de manipulation signalée
    </span>
  );
}

export function Score({ value }: { value: number | null }) {
  if (value === null) return <span className="text-sm text-muted">Non évalué</span>;
  return (
    <span className="whitespace-nowrap font-mono">
      <strong className="text-base">{value}</strong>
      <span className="text-sm text-muted">/100</span>
    </span>
  );
}

/** Score, alert and explanation of an application. The explanation is agent text: plain text. */
export function ScoreDetails({
  score,
  explanation,
}: {
  score: number | null;
  explanation: string | null;
}) {
  return (
    <div className="space-y-1.5">
      <div className="flex flex-wrap items-center gap-x-3 gap-y-1">
        <Score value={score} />
        <ManipulationBadge explanation={explanation} />
      </div>
      {explanation !== null && (
        <p className="text-sm break-words whitespace-pre-wrap">{explanation}</p>
      )}
    </div>
  );
}
