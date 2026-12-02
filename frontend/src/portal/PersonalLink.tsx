import { useId, useRef, useState } from "react";
import { useNavigate } from "react-router";
import { ConfirmPanel } from "../components/ConfirmPanel";
import { personalLink, portalSession } from "./portal-session";

export function PersonalLink({ token }: { token: string }) {
  const id = useId();
  const field = useRef<HTMLInputElement>(null);
  const [message, setMessage] = useState("");
  const link = personalLink(token);

  const copy = async () => {
    try {
      await navigator.clipboard.writeText(link);
      setMessage("Lien copié.");
    } catch {
      // Refused by the browser, or page served without HTTPS.
      field.current?.select();
      setMessage("Copie impossible : le lien est sélectionné, copiez-le vous-même.");
    }
  };

  return (
    <div>
      <label htmlFor={id} className="mb-1 block font-semibold">
        Votre lien personnel
      </label>
      <div className="flex flex-col gap-2 sm:flex-row">
        <input
          id={id}
          ref={field}
          type="text"
          readOnly
          autoComplete="off"
          className="control font-mono"
          value={link}
          onFocus={(event) => event.target.select()}
        />
        <button type="button" className="btn btn-primary" onClick={copy}>
          Copier
        </button>
      </div>
      <p role="status" className="mt-1 min-h-6">
        {message}
      </p>
    </div>
  );
}

export function LeaveDevice() {
  const navigate = useNavigate();
  const [asked, setAsked] = useState(false);
  if (asked) {
    return (
      <ConfirmPanel
        label="Confirmer et quitter"
        onCancel={() => setAsked(false)}
        onConfirm={() => {
          portalSession.leave();
          // Also unmounts the application form and the link displayed after the submission.
          void navigate("/portal/suivi", { replace: true });
        }}
      >
        <p>
          Votre lien sera effacé de cet appareil. Sans copie de ce lien, vous ne pourrez plus suivre
          votre candidature en ligne.
        </p>
      </ConfirmPanel>
    );
  }
  return (
    <button type="button" className="btn btn-secondary" onClick={() => setAsked(true)}>
      Quitter cet appareil
    </button>
  );
}
