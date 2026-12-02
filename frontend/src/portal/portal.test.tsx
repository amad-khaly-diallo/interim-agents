import { act, fireEvent, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { api } from "../api/client";
import { portalApi } from "../api/portal-client";
import type { PortalApplication, PortalMission, PortalSlot } from "../api/portal-queries";
import { session } from "../auth/session";
import { json, mockApi, renderApp } from "../test/utils";
import { portalSession } from "./portal-session";
import { groupByDay } from "./SlotPicker";

const TOKEN = "tok_" + "a".repeat(39);
const OTHER_TOKEN = "tok_" + "b".repeat(39);
const CONSENT = /J'accepte que l'agence/;

const mission = (overrides: Partial<PortalMission> = {}): PortalMission => ({
  id: 5,
  title: "Caristes de nuit",
  sector: "logistics",
  start_date: "2026-12-07",
  end_date: "2027-01-15",
  positions: 2,
  required_skills: ["CACES 3"],
  ...overrides,
});

const tracked = (overrides: Partial<PortalApplication> = {}): PortalApplication => ({
  first_name: "Alice",
  mission: { title: "Caristes de nuit", start_date: "2026-12-07", end_date: "2027-01-15" },
  stage: "received",
  can_book: false,
  interview: null,
  ...overrides,
});
const invited = () => tracked({ stage: "invited", can_book: true });

const slot = (id: number, hour: string): PortalSlot => ({
  id,
  starts_at: `2026-12-08T${hour}:00:00Z`,
  ends_at: `2026-12-08T${hour}:30:00Z`,
});

const created = () => json({ access_token: TOKEN, expires_at: "2027-01-01T09:00:00Z" }, 201);

const posts = (requests: Request[]) => requests.filter(({ method }) => method === "POST");

async function openForm(handlers: Parameters<typeof mockApi>[0] = {}) {
  const requests = mockApi({
    "GET /portal/missions": () => json([mission()]),
    "POST /portal/applications": created,
    ...handlers,
  });
  const user = userEvent.setup();
  renderApp("/portal");
  await user.click(await screen.findByRole("link", { name: "Postuler : Caristes de nuit" }));
  return { requests, user };
}

async function fillRequired(user: ReturnType<typeof userEvent.setup>) {
  await user.type(screen.getByLabelText("Prénom"), "Alice");
  await user.type(screen.getByLabelText("Nom"), "Martin");
  await user.type(screen.getByLabelText("Email"), "alice@example.com");
  await user.type(screen.getByLabelText("Texte de votre CV"), "Cariste");
}

const send = () => screen.getByRole("button", { name: "Envoyer ma candidature" });

describe("application form", () => {
  it("sends the application, then shows the personal link once", async () => {
    const { requests, user } = await openForm();
    const consent = screen.getByLabelText(CONSENT);
    expect(consent).not.toBeChecked();
    await fillRequired(user);
    await user.type(screen.getByLabelText(/^Compétences/), "Caces 3{Enter}");
    await user.type(screen.getByLabelText(/^Certifications/), "SST"); // never "added"
    await user.click(consent);
    await user.click(send());

    const title = await screen.findByRole("heading", { name: "Votre candidature est envoyée" });
    expect(title).toHaveFocus();
    expect(await posts(requests)[0]?.json()).toEqual({
      mission_id: 5,
      first_name: "Alice",
      last_name: "Martin",
      email: "alice@example.com",
      phone: null,
      city: null,
      skills: ["Caces 3"],
      certifications: ["SST"],
      availability: null,
      cv_text: "Cariste",
      consent: true,
      website: "",
    });
    expect(screen.getByLabelText("Votre lien personnel")).toHaveValue(
      `${window.location.origin}/portal/suivi#${TOKEN}`,
    );
    expect(screen.getByText(/ne peut pas être récupéré/)).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: "Copier" }));
    expect(await screen.findByText("Lien copié.")).toBeInTheDocument();
    expect(await navigator.clipboard.readText()).toContain(`#${TOKEN}`);
  });

  it("refuses without consent and focuses the first error", async () => {
    const { requests, user } = await openForm();
    await fillRequired(user);
    await user.click(send());
    expect(screen.getByText(/Votre accord est nécessaire/)).toBeInTheDocument();
    expect(screen.getByLabelText(CONSENT)).toHaveFocus();

    await user.clear(screen.getByLabelText("Nom"));
    await user.click(send());
    expect(screen.getByLabelText("Nom")).toHaveFocus();
    expect(screen.getByLabelText("Nom")).toHaveAccessibleDescription("Indiquez votre nom.");
    await user.type(screen.getByLabelText("Nom"), "Martin");
    expect(screen.getByLabelText("Nom")).toHaveFocus(); // not moved to the next error
    expect(screen.getByLabelText("Nom")).toBeValid();
    expect(posts(requests)).toHaveLength(0);
  });

  it("keeps the honeypot away from humans", async () => {
    await openForm();
    const honeypot = document.querySelector("input[name='website']");
    expect(honeypot).toHaveAttribute("tabindex", "-1");
    expect(honeypot).toHaveAttribute("autocomplete", "off");
    expect(honeypot?.closest("[aria-hidden='true']")).not.toBeNull();
  });

  it("reads a .txt file in the browser and refuses everything else", async () => {
    const { requests } = await openForm();
    const user = userEvent.setup({ applyAccept: false });
    const input = screen.getByLabelText(/Charger un fichier texte/);
    const cv = screen.getByLabelText("Texte de votre CV");
    const before = requests.length;

    await user.upload(input, new File(["Cariste\r\nCACES 3"], "cv.txt", { type: "text/plain" }));
    await waitFor(() => expect(cv).toHaveValue("Cariste\nCACES 3"));

    await user.upload(input, new File(["%PDF"], "cv.pdf", { type: "application/pdf" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Seuls les fichiers texte (.txt)");

    await user.upload(input, new File(["a\0b"], "renamed.txt", { type: "text/plain" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Seuls les fichiers texte (.txt)");

    for (const size of [20_001, 80_001]) {
      await user.upload(input, new File(["a".repeat(size)], "cv.txt", { type: "text/plain" }));
      expect(await screen.findByRole("alert")).toHaveTextContent("dépasse 20 000 caractères");
    }
    expect(cv).toHaveValue("Cariste\nCACES 3");
    expect(requests).toHaveLength(before);
  });

  it("counts the characters of a pasted CV and refuses a long one without cutting it", async () => {
    const { requests, user } = await openForm();
    await fillRequired(user);
    const cv = screen.getByLabelText("Texte de votre CV");
    fireEvent.change(cv, { target: { value: "a".repeat(20_001) } });
    expect(cv).toHaveAccessibleDescription(/20.001 \/ 20.000 caractères/);
    await user.click(screen.getByLabelText(CONSENT));
    await user.click(send());
    expect(cv).toHaveFocus();
    expect(posts(requests)).toHaveLength(0);
  });

  it("shows the field refused by the API", async () => {
    const { user } = await openForm({
      "POST /portal/applications": () =>
        json({ detail: [{ loc: ["body", "email"], msg: "x", input: "secret" }] }, 422),
    });
    await fillRequired(user);
    await user.click(screen.getByLabelText(CONSENT));
    await user.click(send());
    await waitFor(() => expect(screen.getByLabelText("Email")).toHaveFocus());
    expect(screen.getByLabelText("Email")).toBeInvalid();
    expect(screen.queryByText(/secret/)).not.toBeInTheDocument();
  });

  it("sends only once on a double submission, and keeps the answers when the mission closes", async () => {
    let open = true;
    const { requests, user } = await openForm({
      "GET /portal/missions": () => json(open ? [mission()] : [mission({ id: 6, title: "Tri" })]),
      "POST /portal/applications": () => {
        open = false;
        return json({ detail: "This mission is not open to applications" }, 409);
      },
    });
    await fillRequired(user);
    await user.click(screen.getByLabelText(CONSENT));
    const form = screen.getByRole("form", { name: "Candidature" });
    fireEvent.submit(form);
    fireEvent.submit(form);
    expect(await screen.findByText(/informations déjà saisies/)).toBeInTheDocument();
    expect(posts(requests)).toHaveLength(1);
    await user.click(screen.getByRole("link", { name: "Postuler : Tri" }));
    expect(screen.getByLabelText("Prénom")).toHaveValue("Alice");
  });

  it.each([
    [429, { "Retry-After": "1800" }, "Réessayez dans 30 min."],
    [500, {}, "Résultat inconnu"],
  ])("explains a %i", async (status, headers, expected) => {
    const { user } = await openForm({
      "POST /portal/applications": () => json({}, status, headers),
    });
    await fillRequired(user);
    await user.click(screen.getByLabelText(CONSENT));
    await user.click(send());
    expect(await screen.findByRole("alert")).toHaveTextContent(expected);
  });

  it("says when no mission is open", async () => {
    mockApi();
    renderApp("/portal");
    expect(await screen.findByText(/Aucune mission ouverte/)).toBeInTheDocument();
  });
});

describe("the two sessions", () => {
  it("never mixes the two headers", async () => {
    session.start("jwt");
    portalSession.start(TOKEN);
    const requests = mockApi();
    await portalApi.GET("/portal/application");
    await portalApi.GET("/portal/slots");
    await portalApi.GET("/portal/missions");
    await api.GET("/candidates");
    const headers = requests.map(({ headers }) => [
      headers.get("Authorization"),
      headers.get("X-Portal-Token"),
    ]);
    expect(headers).toEqual([
      [null, TOKEN],
      [null, TOKEN],
      [null, null],
      ["Bearer jwt", null],
    ]);
    for (const request of requests) {
      expect(request.url).not.toContain(TOKEN);
      expect(request.credentials).toBe("omit");
      expect(request.cache).toBe("no-store");
    }
  });

  it("keeps the dashboard session after a 401 of the portal, and the reverse", async () => {
    session.start("jwt");
    portalSession.start(TOKEN);
    mockApi({
      "GET /portal/application": ({ headers }) =>
        headers.get("X-Portal-Token") === TOKEN
          ? json({ detail: "Invalid" }, 401)
          : json(tracked()),
      "GET /candidates": () => json({}, 401),
    });
    renderApp("/portal/suivi");
    expect(await screen.findByRole("alert")).toHaveTextContent("Ce lien est invalide ou expiré.");
    expect(session.getToken()).toBe("jwt");
    expect(portalSession.get().token).toBeNull();

    portalSession.start(OTHER_TOKEN);
    await api.GET("/candidates").catch(() => undefined);
    expect(session.getToken()).toBeNull();
    expect(portalSession.get().token).toBe(OTHER_TOKEN);
  });
});

describe("tracking page", () => {
  beforeEach(() => portalSession.start(TOKEN));

  it("moves the token from the address bar to its own storage key", async () => {
    window.history.replaceState(null, "", `/portal/suivi#${OTHER_TOKEN}`);
    const requests = mockApi({ "GET /portal/application": () => json(tracked()) });
    renderApp("/portal/suivi");
    expect(await screen.findByRole("heading", { name: "Bonjour Alice" })).toBeInTheDocument();
    expect(window.location.href).not.toContain(OTHER_TOKEN);
    expect(window.location.pathname).toBe("/portal/suivi");
    expect(sessionStorage.getItem("interim.portal.token")).toBe(OTHER_TOKEN);
    expect(sessionStorage.getItem("interim.token")).toBeNull();
    expect(requests.every(({ headers }) => headers.get("X-Portal-Token") === OTHER_TOKEN)).toBe(
      true,
    );
  });

  it("opens another link pasted in the same tab, and keeps it when a malformed one follows", async () => {
    mockApi({
      "GET /portal/application": ({ headers }) =>
        json(tracked({ first_name: headers.get("X-Portal-Token") === TOKEN ? "Alice" : "Bruno" })),
    });
    renderApp("/portal/suivi");
    await screen.findByRole("heading", { name: "Bonjour Alice" });
    const paste = (fragment: string) =>
      act(() => {
        window.history.replaceState(null, "", `#${fragment}`);
        window.dispatchEvent(new HashChangeEvent("hashchange"));
      });
    paste(OTHER_TOKEN);
    await screen.findByRole("heading", { name: "Bonjour Bruno" });
    paste("<script>");
    expect(window.location.hash).toBe("");
    // The token cannot be recovered: a broken link must not erase it.
    expect(screen.getByRole("heading", { name: "Bonjour Bruno" })).toBeInTheDocument();
    expect(portalSession.get().token).toBe(OTHER_TOKEN);
  });

  it("refuses a malformed link when no application is open", () => {
    mockApi({});
    portalSession.leave();
    window.history.replaceState(null, "", "/portal/suivi#<script>");
    portalSession.readLink();
    expect(portalSession.get()).toMatchObject({ token: null, ended: "invalid" });
    expect(window.location.hash).toBe("");
  });

  it.each([
    [tracked(), "Candidature reçue"],
    [invited(), "Invitation à un entretien"],
    [
      tracked({
        stage: "booked",
        interview: { starts_at: "2026-12-08T09:00:00Z", ends_at: "2026-12-08T09:30:00Z" },
      }),
      "Entretien réservé",
    ],
    [tracked({ stage: "closed" }), "Suivi en ligne terminé"],
  ])("shows a neutral text for each stage (%#)", async (application, title) => {
    mockApi({ "GET /portal/application": () => json(application) });
    renderApp("/portal/suivi");
    const state = await screen.findByRole("region", { name: "État de ma candidature" });
    expect(within(state).getByRole("heading", { name: title })).toBeInTheDocument();
    expect(state).not.toHaveTextContent(/refus|rejet|accept|retenu|score|malheureusement|félicit/i);
    if (application.interview) {
      expect(state).toHaveTextContent(/mardi 8 décembre (à )?10:00/);
      expect(state).toHaveTextContent("Fin prévue à 10:30 (heure de Paris)");
    }
    const picker = screen.queryByRole("heading", { name: "Choisissez votre créneau" });
    expect(picker !== null).toBe(application.can_book);
  });

  it("books a slot in two steps", async () => {
    let application = invited();
    const interview = { starts_at: "2026-12-08T09:00:00Z", ends_at: "2026-12-08T09:30:00Z" };
    const requests = mockApi({
      "GET /portal/application": () => json(application),
      "GET /portal/slots": () => json([slot(1, "09"), slot(2, "13")]),
      "POST /portal/interviews": () => {
        application = tracked({ stage: "booked", interview });
        return json(interview, 201);
      },
    });
    const user = userEvent.setup();
    renderApp("/portal/suivi");
    await user.click(await screen.findByRole("button", { name: "14:00, mardi 8 décembre" }));
    await user.click(screen.getByRole("button", { name: "Changer de créneau" }));
    await user.click(screen.getByRole("button", { name: "10:00, mardi 8 décembre" }));
    const summary = screen.getByRole("group", { name: "Confirmer le rendez-vous" });
    expect(summary).toHaveFocus();
    expect(summary).toHaveTextContent(/mardi 8 décembre (à )?10:00/);
    expect(posts(requests)).toHaveLength(0);

    await user.click(within(summary).getByRole("button", { name: "Confirmer le rendez-vous" }));
    expect(await screen.findByRole("heading", { name: "Entretien réservé" })).toHaveFocus();
    expect(posts(requests)).toHaveLength(1);
    expect(await posts(requests)[0]?.json()).toEqual({ slot_id: 1 });
    expect(posts(requests)[0]?.headers.get("X-Portal-Token")).toBe(TOKEN);
  });

  it("refreshes the slots and says so when the chosen one has been taken", async () => {
    let slots = [slot(1, "09"), slot(2, "13")];
    mockApi({
      "GET /portal/application": () => json(invited()),
      "GET /portal/slots": () => json(slots),
      "POST /portal/interviews": () => {
        slots = [slot(2, "13")];
        return json({ detail: "This slot is no longer available" }, 409);
      },
    });
    const user = userEvent.setup();
    renderApp("/portal/suivi");
    await user.click(await screen.findByRole("button", { name: /^10:00/ }));
    await user.click(screen.getByRole("button", { name: "Confirmer le rendez-vous" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Ce créneau n'est plus disponible.");
    expect(screen.getByRole("button", { name: /^14:00/ })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /^10:00/ })).not.toBeInTheDocument();
  });

  it("does not claim a result when the answer to a booking is lost", async () => {
    mockApi({
      "GET /portal/application": () => json(invited()),
      "GET /portal/slots": () => json([slot(1, "09")]),
      "POST /portal/interviews": () => {
        throw new TypeError("Failed to fetch");
      },
    });
    const user = userEvent.setup();
    renderApp("/portal/suivi");
    await user.click(await screen.findByRole("button", { name: /^10:00/ }));
    await user.click(screen.getByRole("button", { name: "Confirmer le rendez-vous" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Résultat inconnu");
  });

  it("tells how long to wait after a 429", async () => {
    mockApi({ "GET /portal/application": () => json({}, 429, { "Retry-After": "40" }) });
    renderApp("/portal/suivi");
    expect(await screen.findByRole("alert")).toHaveTextContent("Réessayez dans 40 s.");
    expect(portalSession.get().token).toBe(TOKEN);
  });

  it("erases the token when leaving the device", async () => {
    mockApi({ "GET /portal/application": () => json(tracked()) });
    const user = userEvent.setup();
    renderApp("/portal/suivi");
    await screen.findByRole("heading", { name: "Bonjour Alice" });
    await user.click(screen.getByRole("button", { name: "Quitter cet appareil" }));
    await user.click(screen.getByRole("button", { name: "Confirmer et quitter" }));
    expect(await screen.findByText(/effacé de cet appareil/)).toBeInTheDocument();
    expect(screen.queryByText("Bonjour Alice")).not.toBeInTheDocument();
    expect(sessionStorage).toHaveLength(0);
  });

  it("still works when the browser blocks the storage", () => {
    vi.spyOn(Storage.prototype, "setItem").mockImplementation(() => {
      throw new DOMException("denied", "SecurityError");
    });
    portalSession.start(OTHER_TOKEN);
    expect(portalSession.get().token).toBe(OTHER_TOKEN);
  });
});

describe("groupByDay", () => {
  it("uses the day in Paris and merges identical times", () => {
    const late: PortalSlot = {
      id: 3,
      starts_at: "2026-12-08T23:30:00Z",
      ends_at: "2026-12-08T23:45:00Z",
    };
    const days = groupByDay([slot(1, "09"), slot(2, "09"), late]);
    expect(days.map(({ label, slots }) => [label, slots.map(({ id }) => id)])).toEqual([
      ["mardi 8 décembre", [1]],
      ["mercredi 9 décembre", [3]],
    ]);
  });
});
