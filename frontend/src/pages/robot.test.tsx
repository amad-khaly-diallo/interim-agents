import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it } from "vitest";
import type { Interview, RobotCommand, Slot } from "../api/queries";
import { resourcesFor } from "../api/use-event-stream";
import { session } from "../auth/session";
import { application, approval, candidate, json, mockApi, renderApp } from "../test/utils";

const robotCommand = (overrides: Partial<RobotCommand> = {}): RobotCommand => ({
  id: 31,
  command: "greet",
  payload_json: { name: "Léa" },
  text: "Bonjour Léa, bienvenue chez I-Interim.",
  status: "done",
  created_by: "human",
  created_at: "2026-12-11T09:00:00Z",
  completed_at: "2026-12-11T09:00:08Z",
  approval_id: null,
  ...overrides,
});

const posts = (requests: Request[]) =>
  requests.filter(({ method, url }) => method === "POST" && url.endsWith("/robot/commands"));

const interview: Interview = {
  id: 42,
  application_id: 3,
  slot_id: 8,
  status: "scheduled",
  booked_via: "portal",
  created_at: "2026-12-01T09:00:00Z",
  updated_at: "2026-12-01T09:00:00Z",
};
const slotAt = (id: number, startsAt: string): Slot => ({
  id,
  starts_at: startsAt,
  ends_at: startsAt,
  recruiter: "Claire Petit",
  is_booked: true,
  created_at: "2026-12-01T09:00:00Z",
  updated_at: "2026-12-01T09:00:00Z",
});

async function openPage(answer: () => Response = () => json(robotCommand(), 201)) {
  const requests = mockApi({
    "GET /interviews": () =>
      json([interview, { ...interview, id: 43, slot_id: 9, application_id: 4 }]),
    "GET /slots": () =>
      json([
        slotAt(8, new Date().toISOString()),
        // Same time tomorrow: not offered.
        slotAt(9, new Date(Date.now() + 24 * 60 * 60 * 1000).toISOString()),
      ]),
    "GET /applications/3": () => json(application()),
    "GET /candidates/7": () => json(candidate()),
    "GET /robot/commands": () =>
      json([
        robotCommand({
          id: 32,
          command: "announce",
          text: "Fermeture à 18 h.",
          status: "pending",
          created_by: "agent:orchestrator",
          completed_at: null,
          approval_id: 12,
        }),
        robotCommand({ status: "expired", completed_at: null }),
        robotCommand({ id: 30, text: "[effacé]", payload_json: {} }),
      ]),
    "POST /robot/commands": answer,
  });
  const user = userEvent.setup();
  renderApp("/robot");
  await screen.findByRole("heading", { name: "Borne d'accueil" });
  return { requests, user };
}

describe("kiosk control page", () => {
  beforeEach(() => session.start("jwt"));

  it("lists the recent commands with status, text and author", async () => {
    await openPage();
    expect(await screen.findByText("Fermeture à 18 h.")).toBeVisible();
    expect(screen.getByText("En attente de la borne")).toBeVisible();
    expect(screen.getByText("Expirée (non traitée)")).toBeVisible();
    expect(screen.getByText("Texte effacé (conservé 24 h au plus).")).toBeVisible();
    expect(screen.getByText(/Par l'agent Orchestrateur/)).toBeVisible();
    expect(screen.getByRole("link", { name: "Validation n°12" })).toHaveAttribute(
      "href",
      "/approvals/12",
    );
    expect(screen.getByRole("link", { name: "Borne" })).toHaveAttribute("aria-current", "page");
  });

  it("greets in two steps, with the dashboard session", async () => {
    const { requests, user } = await openPage();
    await user.click(screen.getByRole("button", { name: "Préparer l'envoi" }));
    expect(screen.getByRole("alert")).toHaveTextContent("Indiquez le prénom du visiteur.");

    await user.type(screen.getByLabelText("Prénom du visiteur"), " Léa ");
    await user.click(screen.getByRole("button", { name: "Préparer l'envoi" }));
    const confirm = screen.getByRole("group", { name: "Envoyer à la borne" });
    expect(confirm).toHaveTextContent("La borne saluera Léa à voix haute");
    expect(posts(requests)).toHaveLength(0);

    await user.click(within(confirm).getByRole("button", { name: "Envoyer à la borne" }));
    expect(await screen.findByText("Commande envoyée à la borne.")).toBeVisible();
    expect(posts(requests)).toHaveLength(1);
    expect(await posts(requests)[0]?.json()).toEqual({
      command: "greet",
      payload: { name: "Léa" },
    });
    expect(posts(requests)[0]?.headers.get("Authorization")).toBe("Bearer jwt");
    expect(posts(requests)[0]?.headers.get("X-Kiosk-Token")).toBeNull();
    expect(screen.getByLabelText("Prénom du visiteur")).toHaveValue("");
  });

  it("guides to a place chosen in the list", async () => {
    const { requests, user } = await openPage();
    await user.click(screen.getByRole("radio", { name: "Guider vers un lieu" }));
    await user.selectOptions(screen.getByLabelText("Lieu"), "Le bureau du recrutement");
    await user.click(screen.getByRole("button", { name: "Préparer l'envoi" }));
    expect(screen.getByRole("group", { name: "Envoyer à la borne" })).toHaveTextContent(
      "le chemin vers le bureau du recrutement",
    );
    await user.click(screen.getByRole("button", { name: "Envoyer à la borne" }));
    await waitFor(() => expect(posts(requests)).toHaveLength(1));
    expect(await posts(requests)[0]?.json()).toEqual({
      command: "guide",
      payload: { destination: "bureau_recrutement" },
    });
  });

  it("counts the characters of an announcement and explains a refusal", async () => {
    const { user } = await openPage(() => json({ detail: [{ loc: ["body", "announce"] }] }, 422));
    await user.click(screen.getByRole("radio", { name: "Faire une annonce" }));
    const field = screen.getByLabelText("Texte de l'annonce");
    await user.type(field, "Ligne 1{Enter}Ligne 2");
    expect(field).toHaveValue("Ligne 1 Ligne 2");
    expect(field).toHaveAccessibleDescription("15 / 200 caractères, une seule ligne");
    expect(field).toHaveAttribute("maxLength", "200");

    await user.click(screen.getByRole("button", { name: "Préparer l'envoi" }));
    expect(screen.getByRole("group", { name: "Envoyer à la borne" })).toHaveTextContent(
      "Ligne 1 Ligne 2",
    );
    await user.click(screen.getByRole("button", { name: "Envoyer à la borne" }));
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "Le texte n'a pas été accepté. Une seule ligne de 200 caractères au plus",
    );
  });

  it("explains the quota, and a lost answer", async () => {
    const answers = [() => json({ detail: "quota" }, 429), () => json({}, 502)];
    const { user } = await openPage(() => answers.shift()?.() ?? json({}, 500));
    await user.click(screen.getByRole("radio", { name: "Revenir à l'écran d'accueil" }));
    await user.click(screen.getByRole("button", { name: "Préparer l'envoi" }));
    await user.click(screen.getByRole("button", { name: "Envoyer à la borne" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Quota de commandes");

    await user.click(screen.getByRole("button", { name: "Préparer l'envoi" }));
    await user.click(screen.getByRole("button", { name: "Envoyer à la borne" }));
    expect(await screen.findByRole("alert")).toHaveTextContent(/^Résultat inconnu/);
  });

  it("refreshes the list on robot command events, purge included", () => {
    expect(resourcesFor("robot_commands.created")).toEqual(["robot-commands"]);
    expect(resourcesFor("robot_commands.updated")).toEqual(["robot-commands"]);
    expect(resourcesFor("robot_commands.purged")).toEqual(["robot-commands"]);
  });

  it("greets the candidate of an interview of today, chosen in the list", async () => {
    const { requests, user } = await openPage();
    await user.click(screen.getByRole("radio", { name: "Entretien du jour" }));
    const choices = await screen.findByRole("group", { name: "Entretien du jour" });
    const choice = await within(choices).findByRole("radio", { name: /Alice Martin/ });
    expect(within(choices).getAllByRole("radio")).toHaveLength(1); // tomorrow's is left out
    expect(choice.closest("label")).toHaveTextContent("avec Claire Petit");

    await user.click(screen.getByRole("button", { name: "Préparer l'envoi" }));
    expect(screen.getByRole("alert")).toHaveTextContent("Choisissez l'entretien du jour.");
    await user.click(choice);
    await user.click(screen.getByRole("button", { name: "Préparer l'envoi" }));
    expect(screen.getByRole("group", { name: "Envoyer à la borne" })).toHaveTextContent(
      "le candidat de l'entretien de",
    );
    await user.click(screen.getByRole("button", { name: "Envoyer à la borne" }));
    await waitFor(() => expect(posts(requests)).toHaveLength(1));
    expect(await posts(requests)[0]?.json()).toEqual({
      command: "greet",
      payload: { interview_id: 42 },
    });
  });

  it.each([
    [json({ detail: "Interview not found" }, 404), "Cet entretien n'existe pas"],
    [json({ detail: "This interview is cancelled" }, 422), "Cet entretien a été annulé"],
    [json({ detail: "This interview is not scheduled today" }, 422), "pas prévu aujourd'hui"],
  ])("explains why an interview cannot be greeted (%#)", async (response, message) => {
    const { user } = await openPage(() => response);
    await user.click(screen.getByRole("radio", { name: "Entretien du jour" }));
    await user.click(await screen.findByRole("radio", { name: /Alice Martin/ }));
    await user.click(screen.getByRole("button", { name: "Préparer l'envoi" }));
    await user.click(screen.getByRole("button", { name: "Envoyer à la borne" }));
    expect(await screen.findByRole("alert")).toHaveTextContent(message);
  });

  it("checks the first name and the announcement before sending", async () => {
    const { requests, user } = await openPage();
    const name = screen.getByLabelText("Prénom du visiteur");
    expect(name).toHaveAttribute("maxLength", "25");
    expect(name).toHaveAccessibleDescription(/Prénom seul, 2 mots max/);
    await user.type(name, "Marie Claire Anne");
    await user.click(screen.getByRole("button", { name: "Préparer l'envoi" }));
    expect(screen.getByRole("alert")).toHaveTextContent("2 mots au plus");

    await user.click(screen.getByRole("radio", { name: "Faire une annonce" }));
    await user.type(screen.getByLabelText("Texte de l'annonce"), "Fermeture <18 h>");
    await user.click(screen.getByRole("button", { name: "Préparer l'envoi" }));
    expect(screen.getByRole("alert")).toHaveTextContent("Caractère non accepté");
    expect(posts(requests)).toHaveLength(0);
  });
});

describe("robot_announce approval", () => {
  beforeEach(() => session.start("jwt"));

  it("shows the full text to read before approving, as plain text", async () => {
    const text = "Attention <script>alert(1)</script> : fermeture de l'accueil à 18 h.";
    mockApi({
      "GET /approvals": () =>
        json([
          approval({
            agent: "orchestrator",
            action_type: "robot_announce",
            payload_json: { command: "announce", text },
            summary: "Faire annoncer par la borne d'accueil un texte.",
          }),
        ]),
    });
    renderApp("/approvals");
    const card = await screen.findByRole("article");
    expect(
      within(card).getByRole("heading", { name: "Faire une annonce par la borne" }),
    ).toBeVisible();
    expect(within(card).getByText("Texte à prononcer")).toBeVisible();
    expect(within(card).getByText(text)).toBeVisible();
    expect(card.querySelector("script")).toBeNull();
    expect(within(card).getByText(/Relisez-le entièrement/)).toBeVisible();
  });
});
