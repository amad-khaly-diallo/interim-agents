import { fireEvent, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it } from "vitest";
import type { Application } from "../api/queries";
import { session } from "../auth/session";
import { application, candidate, json, mockApi, renderApp } from "../test/utils";

const PATH = "/applications/3/booking-invitation";
const INVITED = { booking_invited_at: "2026-12-02T09:00:00Z", booking_invited_by: "human" };

function setup(
  initial: Partial<Application>,
  answer: () => Response | Promise<Response> = () => json(application()),
) {
  let current = application({ created_by: "portal", ...initial });
  const requests = mockApi({
    "GET /candidates/7": () => json(candidate()),
    "GET /applications": () => json([current]),
    [`POST ${PATH}`]: async () => {
      const response = await answer();
      if (response.ok) current = { ...current, ...INVITED };
      return response;
    },
    [`DELETE ${PATH}`]: () => {
      current = { ...current, booking_invited_at: null, booking_invited_by: null };
      return new Response(null, { status: 204 });
    },
  });
  renderApp("/candidates/7");
  return () => requests.filter(({ method }) => method !== "GET");
}

const button = (name: string) => screen.findByRole("button", { name });

describe("booking invitation", () => {
  beforeEach(() => session.start("jwt"));

  it("invites in two steps, then withdraws in two steps", async () => {
    const writes = setup({ status: "shortlisted" });
    const user = userEvent.setup();
    expect(await screen.findByText(/Créée par le portail candidat/)).toBeInTheDocument();
    await user.click(await button("Inviter à réserver"));
    await user.click(await button("Annuler"));
    await user.click(await button("Inviter à réserver"));
    expect(screen.getByText(/Aucun message ne lui est envoyé/)).toBeInTheDocument();
    expect(writes()).toHaveLength(0);
    await user.click(await button("Confirmer l'invitation"));
    expect(await screen.findByText(/ouverte le .* par un recruteur/)).toBeInTheDocument();

    await user.click(await button("Annuler l'invitation"));
    await user.click(await button("Confirmer l'annulation"));
    expect(await button("Inviter à réserver")).toBeInTheDocument();
    expect(writes().map(({ method, url }) => [method, new URL(url).pathname])).toEqual([
      ["POST", PATH],
      ["DELETE", PATH],
    ]);
  });

  it("shows a used invitation and lets the recruiter invite again", async () => {
    setup({ status: "pending", booking_invitation_used_at: "2026-12-02T09:00:00Z" });
    expect(await screen.findByText(/close le .* ne sert qu'une fois/)).toBeInTheDocument();
    expect(await button("Inviter à réserver")).toBeInTheDocument();
  });

  it("ignores the second click of a double click, and sends only once", async () => {
    let respond: (response: Response) => void = () => {};
    const writes = setup({}, () => new Promise<Response>((resolve) => (respond = resolve)));
    fireEvent.click(await button("Inviter à réserver"), { detail: 1 });
    const confirm = await button("Confirmer l'invitation");
    fireEvent.click(confirm, { detail: 2 });
    expect(writes()).toHaveLength(0);
    fireEvent.click(confirm, { detail: 1 });
    const sending = await button("Envoi…");
    expect(sending).toBeDisabled();
    fireEvent.click(sending, { detail: 1 });
    expect(writes()).toHaveLength(1);
    respond(json(application()));
    expect(await button("Annuler l'invitation")).toBeInTheDocument();
  });

  it.each([
    [
      () =>
        json(
          {
            detail:
              "Application must be pending or shortlisted, without a scheduled interview, to invite to book",
          },
          409,
        ),
      "sans entretien déjà programmé",
    ],
    [() => json({}, 500), "Résultat inconnu"],
  ])("explains a failure (%#)", async (answer, expected) => {
    setup({}, answer);
    await userEvent.click(await button("Inviter à réserver"));
    await userEvent.click(await button("Confirmer l'invitation"));
    expect(await screen.findByRole("alert")).toHaveTextContent(expected);
  });

  it("explains why an application created elsewhere cannot be invited", async () => {
    setup({ created_by: "agent:recruiter" });
    expect(await screen.findByText(/Réservation en ligne impossible/)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Inviter à réserver" })).not.toBeInTheDocument();
  });

  it.each(["interview", "accepted", "rejected"] as const)(
    "shows the state without any action when %s",
    async (status) => {
      setup({ status, ...INVITED });
      expect(await screen.findByText(/ouverte le/)).toBeInTheDocument();
      expect(
        screen.queryByRole("button", { name: "Annuler l'invitation" }),
      ).not.toBeInTheDocument();
    },
  );
});
