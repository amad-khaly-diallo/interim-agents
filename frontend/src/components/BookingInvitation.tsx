import { useRef, useState } from "react";
import { decisionErrorMessage } from "../api/errors";
import { useBookingInvitation, type Application, type InvitationAction } from "../api/queries";
import { formatDateTime } from "../lib/format";
import { authorLabel } from "../lib/labels";
import { ConfirmPanel } from "./ConfirmPanel";

const ACTIONS: Record<InvitationAction, { confirm: string; effect: string }> = {
  invite: {
    confirm: "Confirmer l'invitation",
    effect:
      "Le candidat pourra choisir un créneau d'entretien depuis son lien de suivi. Aucun message ne lui est envoyé automatiquement.",
  },
  withdraw: {
    confirm: "Confirmer l'annulation",
    effect: "Le candidat ne pourra plus réserver de créneau depuis son lien de suivi.",
  },
};

/** Whether the candidate may book an interview on the portal, and the human decision to allow it. */
export function BookingInvitation({ application }: { application: Application }) {
  const {
    status,
    booking_invited_at: invitedAt,
    booking_invited_by: invitedBy,
    booking_invitation_used_at: usedAt, // single use: cleared once booked, or on a rejection
  } = application;
  const [asked, setAsked] = useState<InvitationAction | null>(null);
  const root = useRef<HTMLDivElement>(null);

  const close = () => {
    const active = document.activeElement;
    // The focused button is about to disappear; never steal the focus from elsewhere.
    if (active === document.body || root.current?.contains(active)) {
      root.current?.focus({ preventScroll: true });
    }
    setAsked(null);
  };
  const invitation = useBookingInvitation(application.id, close);

  if (application.created_by !== "portal" && invitedAt === null && usedAt === null) {
    return (
      <p className="text-sm text-muted">
        Réservation en ligne impossible : seules les candidatures déposées sur le portail ont un
        lien de suivi.
      </p>
    );
  }

  const editable = status === "pending" || status === "shortlisted";
  const action: InvitationAction = invitedAt === null ? "invite" : "withdraw";
  return (
    <div
      ref={root}
      role="group"
      tabIndex={-1}
      aria-label="Invitation à réserver"
      className="space-y-2"
    >
      <p role="status" className="text-sm">
        Invitation à réserver un entretien :{" "}
        {invitedAt === null
          ? usedAt === null
            ? "aucune."
            : `close le ${formatDateTime(usedAt)} (une invitation ne sert qu'une fois).`
          : `ouverte le ${formatDateTime(invitedAt)}${
              invitedBy === null ? "" : ` par ${authorLabel(invitedBy)}`
            }.`}
      </p>
      {invitation.isError && (
        <p role="alert" className="border-l-4 border-alert bg-alert-soft px-4 py-3 text-sm">
          {decisionErrorMessage(invitation.error, "l'état de l'invitation")}
        </p>
      )}
      {editable && asked === null && (
        <button
          type="button"
          className="btn btn-secondary"
          onClick={() => {
            invitation.reset();
            setAsked(action);
          }}
        >
          {action === "invite" ? "Inviter à réserver" : "Annuler l'invitation"}
        </button>
      )}
      {editable && asked !== null && (
        <ConfirmPanel
          label={ACTIONS[asked].confirm}
          pending={invitation.isPending}
          onConfirm={() => invitation.mutate(asked)}
          onCancel={close}
        >
          <p>{ACTIONS[asked].effect}</p>
        </ConfirmPanel>
      )}
    </div>
  );
}
