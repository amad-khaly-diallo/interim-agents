import { useMutation } from "@tanstack/react-query";
import { useState } from "react";
import { Navigate, useLocation } from "react-router";
import { api, unwrap } from "../api/client";
import { ApiError, errorMessage } from "../api/errors";
import { session, useToken } from "../auth/session";

function loginError(error: Error): string {
  if (error instanceof ApiError) {
    if (error.status === 401) return "Email ou mot de passe incorrect.";
    if (error.status === 503) {
      return "La connexion est désactivée ou indisponible : le compte du tableau de bord n'est peut-être pas configuré côté API.";
    }
  }
  return errorMessage(error);
}

function targetFrom(state: unknown): string {
  if (typeof state === "object" && state !== null && "from" in state) {
    if (typeof state.from === "string") return state.from;
  }
  return "/";
}

export function LoginPage() {
  const token = useToken();
  const location = useLocation();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const login = useMutation({
    mutationFn: () => unwrap(api.POST("/auth/login", { body: { email, password } })),
    onSuccess: ({ access_token }) => session.start(access_token),
    gcTime: 0,
  });

  if (token !== null) return <Navigate to={targetFrom(location.state)} replace />;

  return (
    <main className="mx-auto flex min-h-dvh max-w-sm flex-col justify-center px-4 py-8">
      <title>Connexion | Interim Agents</title>
      <p className="font-bold text-accent">Interim Agents</p>
      <h1 className="mb-6 text-2xl font-bold tracking-tight">Espace recruteur</h1>
      {session.getEndReason() === "expired" && !login.isError && (
        <p role="status" className="mb-4 border-l-4 border-accent bg-accent-soft px-4 py-3">
          Votre session a expiré. Reconnectez-vous pour continuer.
        </p>
      )}
      <form
        className="space-y-4"
        onSubmit={(event) => {
          event.preventDefault();
          if (!login.isPending) login.mutate();
        }}
      >
        <div>
          <label htmlFor="email" className="mb-1 block font-semibold">
            Email
          </label>
          <input
            id="email"
            type="email"
            autoComplete="username"
            required
            maxLength={255}
            className="control"
            value={email}
            onChange={(event) => setEmail(event.target.value)}
          />
        </div>
        <div>
          <label htmlFor="password" className="mb-1 block font-semibold">
            Mot de passe
          </label>
          <input
            id="password"
            type="password"
            autoComplete="current-password"
            required
            maxLength={200}
            className="control"
            value={password}
            onChange={(event) => setPassword(event.target.value)}
          />
        </div>
        {login.isError && (
          <p role="alert" className="border-l-4 border-alert bg-alert-soft px-4 py-3">
            {loginError(login.error)}
          </p>
        )}
        <button type="submit" className="btn btn-primary w-full" disabled={login.isPending}>
          {login.isPending ? "Connexion…" : "Se connecter"}
        </button>
      </form>
    </main>
  );
}
