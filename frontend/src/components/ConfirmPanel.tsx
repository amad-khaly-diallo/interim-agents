import { useEffect, useRef, type ReactNode } from "react";

interface ConfirmPanelProps {
  /** Name of the group and of the button that confirms. */
  label: string;
  /** What will happen. */
  children: ReactNode;
  pending?: boolean;
  onConfirm: () => void;
  onCancel: () => void;
  cancelLabel?: string;
}

/** Second step of every sensitive action: says what will happen, then asks. */
export function ConfirmPanel(props: ConfirmPanelProps) {
  const { label, children, pending = false, onConfirm, onCancel, cancelLabel = "Annuler" } = props;
  const panel = useRef<HTMLDivElement>(null);

  // Focus the question, not its "Confirmer" button: pressing Enter twice must not decide.
  // No scroll either: "Confirmer" must not slide under the pointer of a double click.
  useEffect(() => panel.current?.focus({ preventScroll: true }), []);

  return (
    <div
      ref={panel}
      role="group"
      tabIndex={-1}
      aria-label={label}
      className="max-w-2xl border-l-4 border-accent bg-accent-soft px-4 py-3"
    >
      <div className="mb-3">{children}</div>
      <div className="flex flex-wrap gap-3">
        <button
          type="button"
          className="btn btn-primary"
          disabled={pending}
          onClick={(event) => {
            if (event.detail > 1) return; // second click of a double click on the first step
            onConfirm();
          }}
        >
          {pending ? "Envoi…" : label}
        </button>
        <button type="button" className="btn btn-secondary" disabled={pending} onClick={onCancel}>
          {cancelLabel}
        </button>
      </div>
    </div>
  );
}
