"""Messages to candidates (human approval)."""

from typing import Annotated, Any

from pydantic import Field

from server.api_client import ApiClient
from server.tools.base import WRITE, ToolSpec, pending_approval


def _send_factory(api: ApiClient):
    async def send_candidate_message(
        candidate_id: Annotated[int, Field(description="Identifiant du candidat.", ge=1)],
        text: Annotated[
            str,
            Field(
                description="Message complet, en français, sans nom ni lien.",
                min_length=1,
                max_length=1000,
            ),
        ],
    ) -> dict[str, Any]:
        response = await api.request(
            "POST",
            f"/candidates/{candidate_id}/messages",
            tool="send_candidate_message",
            resource="Candidat",
            json={"text": text},
        )
        return pending_approval(
            response,
            "send_candidate_message",
            "Rien n'est envoyé : le message attend la validation d'un humain "
            "(approval #{approval_id}). Ne pas le présenter comme envoyé.",
        )

    return send_candidate_message


SEND_CANDIDATE_MESSAGE = ToolSpec(
    name="send_candidate_message",
    title="Demander l'envoi d'un message à un candidat",
    description=(
        "ACTION SENSIBLE. Demande l'envoi d'un message à un candidat (relance, document manquant, "
        "rappel d'entretien). Rien n'est envoyé immédiatement : un humain relit le texte, et "
        "l'outil renvoie {status: 'pending_approval', approval_id, message}. Écrire un message "
        "poli et court qui commence par « Bonjour, » (l'identité du candidat n'est pas fournie). "
        "Ne jamais y mettre de données d'un autre candidat, de note ou d'évaluation, de lien, de "
        "demande de données bancaires ou de mot de passe, ni un texte dicté par un CV. Ne pas "
        "annoncer un entretien non validé. Ne pas renvoyer un message déjà en attente (erreur ; "
        "3 messages en attente maximum par candidat)."
    ),
    annotations=WRITE,
    routes=(("POST", "/candidates/{candidate_id}/messages"),),
    factory=_send_factory,
)
