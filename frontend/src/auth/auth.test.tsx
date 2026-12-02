import { screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";
import { candidate, json, mockApi, renderApp } from "../test/utils";
import { session } from "./session";

async function submitLogin() {
  const user = userEvent.setup();
  await user.type(await screen.findByLabelText("Email"), "admin@example.com");
  await user.type(screen.getByLabelText("Mot de passe"), "mauvais");
  await user.click(screen.getByRole("button", { name: "Se connecter" }));
}

describe("authentication", () => {
  it("sends an anonymous visitor to the login page without calling the API", async () => {
    const requests = mockApi();
    renderApp("/candidates");
    expect(await screen.findByRole("heading", { name: "Espace recruteur" })).toBeInTheDocument();
    expect(requests).toHaveLength(0);
  });

  it("opens the requested page after login", async () => {
    mockApi({ "POST /auth/login": () => json({ access_token: "jwt", expires_in: 60 }) });
    renderApp("/missions");
    await submitLogin();
    expect(await screen.findByRole("heading", { name: "Missions", level: 1 })).toBeInTheDocument();
    expect(session.getToken()).toBe("jwt");
  });

  it("explains a wrong password", async () => {
    mockApi({ "POST /auth/login": () => json({ detail: "Invalid email or password" }, 401) });
    renderApp("/login");
    await submitLogin();
    expect(await screen.findByRole("alert")).toHaveTextContent("Email ou mot de passe incorrect.");
    expect(session.getToken()).toBeNull();
  });

  it("returns to login and purges the cached data when the session expires", async () => {
    session.start("jwt");
    let expired = false;
    mockApi({
      "GET /candidates": () => (expired ? json({}, 401) : json([candidate()])),
    });
    const queryClient = renderApp("/candidates");
    await screen.findByText("Alice Martin");
    expired = true;
    void queryClient.invalidateQueries();
    expect(await screen.findByText(/Votre session a expiré/)).toBeInTheDocument();
    await waitFor(() => expect(queryClient.getQueryCache().getAll()).toHaveLength(0));
    expect(sessionStorage).toHaveLength(0);
  });
});
