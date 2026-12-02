import { Navigate, Outlet, useLocation } from "react-router";
import { useToken } from "./session";

/** Comfort only: the API itself refuses every request without a valid token. */
export function RequireAuth() {
  const token = useToken();
  const { pathname } = useLocation();
  // The target goes through the router's state, not the URL: no open redirect possible.
  return token === null ? <Navigate to="/login" replace state={{ from: pathname }} /> : <Outlet />;
}
