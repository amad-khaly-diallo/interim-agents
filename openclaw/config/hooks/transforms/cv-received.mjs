// n8n -> OpenClaw, workflow 01-cv-received. Trusted Gateway code: the caller only chooses three
// positive integers, so a stolen hook token cannot write a prompt for the Recruiter.
const isId = (value) => Number.isInteger(value) && value > 0 && value <= 2_147_483_647;

export default function cvReceived({ payload }) {
  const { application_id, candidate_id, mission_id } = payload ?? {};
  if (![application_id, candidate_id, mission_id].every(isId)) return null; // 204, no run
  return {
    kind: "agent",
    message:
      `Nouvelle candidature n°${application_id} reçue par le portail. ` +
      `Évalue uniquement le candidat ${candidate_id} pour la mission ${mission_id} ` +
      "et enregistre la note avec score_application.",
  };
}
