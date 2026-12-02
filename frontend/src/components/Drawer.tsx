import { useLayoutEffect, useRef, type ReactNode } from "react";

/** Side panel on a native modal <dialog>: focus trap, Escape and focus return are built in. */
export function Drawer(props: { label: string; onClose: () => void; children: ReactNode }) {
  const ref = useRef<HTMLDialogElement>(null);

  // Layout effect: close() must run before React removes the element, to give the focus back.
  useLayoutEffect(() => {
    const dialog = ref.current;
    if (dialog && !dialog.open) dialog.showModal();
    return () => dialog?.close();
  }, []);

  return (
    <dialog
      ref={ref}
      aria-label={props.label}
      onCancel={(event) => {
        event.preventDefault();
        props.onClose();
      }}
      onClick={(event) => {
        // The content fills the dialog: a click on the element itself is on the backdrop.
        if (event.target === event.currentTarget) props.onClose();
      }}
      className="m-0 ml-auto h-dvh max-h-none w-full max-w-xl bg-surface text-ink backdrop:bg-ink/40 sm:border-l sm:border-line"
    >
      <div className="min-h-full p-4 sm:p-6">
        <div className="flex justify-end">
          <button type="button" className="btn btn-secondary" onClick={props.onClose}>
            Fermer
          </button>
        </div>
        {props.children}
      </div>
    </dialog>
  );
}
