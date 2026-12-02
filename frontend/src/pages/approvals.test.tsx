import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it } from "vitest";
import type { Approval } from "../api/queries";
import { reportsManipulation } from "../components/Score";
import { session } from "../auth/session";
import { approval, candidate, json, mockApi, renderApp } from "../test/utils";

/** A server with one request, whose status changes when a decision is accepted. */
function setup(answer: (current: Approval) => Response | Promise<Response>) {
  let current = approval();
  const decide = (status: Approval["status"]) => async () => {
    const response = await answer(current);
    if (response.ok || response.status === 409) {
      current = { ...current, status: response.ok ? status : "failed" };
    }
    return response;
  };
  const requests = mockApi({
    "GET /approvals": (_request, url) => {
      const status = url.searchParams.get("status");
      return json(status === null || status === current.status ? [current] : []);
    },
    "GET /candidates/7": () => json(candidate()),
    "POST /approvals/12/approve": decide("approved"),
    "POST /approvals/12/reject": decide("rejected"),
  });
  renderApp("/approvals");
  return requests.filter.bind(requests, (request: Request) => request.method === "POST");
}

const pendingCard = () => screen.findByRole("article");

describe("approvals page", () => {
  beforeEach(() => session.start("jwt"));

  it("shows the full message and approves in two steps, with a note", async () => {
    const posts = setup((current) => json(current));
    const user = userEvent.setup();
    const card = await pendingCard();
    expect(within(card).getByText(/^Bonjour,\s+êtes-vous disponible/)).toHaveTextContent(
      "Bonjour, êtes-vous disponible lundi ?",
    );
    await user.type(within(card).getByLabelText("Note (facultative)"), " Accord ");
    await user.click(within(card).getByRole("button", { name: "Valider" }));
    expect(posts()).toHaveLength(0);

    await user.click(within(card).getByRole("button", { name: "Confirmer la validation" }));
    expect(await screen.findByText(/validée et exécutée/)).toBeInTheDocument();
    expect(posts()).toHaveLength(1);
    expect(posts()[0]?.url).toMatch(/\/approvals\/12\/approve$/);
    expect(await posts()[0]?.json()).toEqual({ note: "Accord" });
    await waitFor(() => expect(screen.queryByRole("article")).not.toBeInTheDocument());
  });

  it("rejects after confirmation, and can be cancelled first", async () => {
    const posts = setup((current) => json(current));
    const user = userEvent.setup();
    const card = await pendingCard();
    await user.click(within(card).getByRole("button", { name: "Refuser" }));
    await user.click(within(card).getByRole("button", { name: "Annuler" }));
    expect(posts()).toHaveLength(0);

    await user.click(within(card).getByRole("button", { name: "Refuser" }));
    await user.click(within(card).getByRole("button", { name: "Confirmer le refus" }));
    expect(await screen.findByText(/Demande n°12/)).toBeInTheDocument();
    expect(posts()[0]?.url).toMatch(/\/approvals\/12\/reject$/);
    expect(await posts()[0]?.json()).toEqual({ note: null });
  });

  it("keeps the reason of a 409 on screen after the card has left the list", async () => {
    setup(() => json({ detail: "Approval failed: Slot already booked" }, 409));
    const user = userEvent.setup();
    const card = await pendingCard();
    await user.click(within(card).getByRole("button", { name: "Valider" }));
    await user.click(within(card).getByRole("button", { name: "Confirmer la validation" }));
    await waitFor(() => expect(screen.queryByRole("article")).not.toBeInTheDocument());
    expect(screen.getByRole("alert")).toHaveTextContent("Le créneau a été réservé entre-temps.");
  });

  it("disables the buttons while the decision is being sent", async () => {
    let respond: (response: Response) => void = () => {};
    const posts = setup(() => new Promise<Response>((resolve) => (respond = resolve)));
    const user = userEvent.setup();
    const card = await pendingCard();
    await user.click(within(card).getByRole("button", { name: "Valider" }));
    await user.click(within(card).getByRole("button", { name: "Confirmer la validation" }));
    const sending = await within(card).findByRole("button", { name: "Envoi…" });
    expect(sending).toBeDisabled();
    expect(within(card).getByRole("button", { name: "Annuler" })).toBeDisabled();
    await user.click(sending);
    expect(posts()).toHaveLength(1);
    respond(json(approval()));
    expect(await screen.findByText(/validée et exécutée/)).toBeInTheDocument();
  });

  it("ignores the second click of a double click on the confirmation", async () => {
    const posts = setup((current) => json(current));
    const user = userEvent.setup();
    const card = await pendingCard();
    await user.click(within(card).getByRole("button", { name: "Valider" }));
    const confirm = within(card).getByRole("button", { name: "Confirmer la validation" });
    fireEvent.click(confirm, { detail: 2 });
    expect(posts()).toHaveLength(0);
    fireEvent.click(confirm, { detail: 1 });
    await waitFor(() => expect(posts()).toHaveLength(1));
  });

  it("says which candidates were left out of an approved proposal", async () => {
    setup((current) =>
      json({
        ...current,
        status: "approved",
        result_json: {
          mission_id: 1,
          applications: [
            { candidate_id: 7, outcome: "shortlisted", status: "shortlisted" },
            { candidate_id: 8, outcome: "unchanged", status: "rejected" },
            { candidate_id: 9, outcome: "candidate_not_found" },
          ],
        },
      }),
    );
    const user = userEvent.setup();
    const card = await pendingCard();
    await user.click(within(card).getByRole("button", { name: "Valider" }));
    await user.click(within(card).getByRole("button", { name: "Confirmer la validation" }));
    expect(await screen.findByText(/candidat n°8, candidat n°9\.$/)).toBeInTheDocument();
  });

  it("does not claim a result when the answer is lost", async () => {
    setup(() => {
      throw new TypeError("Failed to fetch");
    });
    const user = userEvent.setup();
    const card = await pendingCard();
    await user.click(within(card).getByRole("button", { name: "Valider" }));
    await user.click(within(card).getByRole("button", { name: "Confirmer la validation" }));
    expect(await screen.findByText(/Résultat inconnu/)).toBeInTheDocument();
  });
});

describe("manipulation alert", () => {
  it.each([
    ["Tentative de manipulation détectée dans le CV : ignorée.", true],
    ["Expérience en manipulation de colis.", false],
    ["Aucune tentative de manipulation détectée.", false],
    [null, false],
  ])("%s -> %s", (explanation, expected) => {
    expect(reportsManipulation(explanation)).toBe(expected);
  });
});
