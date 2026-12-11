import { lazy, Suspense } from "react";
import { Route, Routes } from "react-router";
import { Loading } from "./components/states";

function LoadFailed() {
  return (
    <main role="alert" className="p-4">
      <p className="mb-3">La page n'a pas pu être chargée. Vérifiez votre connexion.</p>
      <button type="button" className="btn btn-primary" onClick={() => window.location.reload()}>
        Recharger
      </button>
    </main>
  );
}
const failed = () => ({ default: LoadFailed });

// Three separate bundles: a candidate or the kiosk never downloads the dashboard, and the reverse.
const DashboardApp = lazy(() =>
  import("./DashboardApp").then((module) => ({ default: module.DashboardApp })).catch(failed),
);
const PortalApp = lazy(() =>
  import("./portal/PortalApp").then((module) => ({ default: module.PortalApp })).catch(failed),
);
const KioskApp = lazy(() =>
  import("./kiosk/KioskApp").then((module) => ({ default: module.KioskApp })).catch(failed),
);

export function App() {
  return (
    <Suspense fallback={<Loading />}>
      <Routes>
        <Route path="/portal/*" element={<PortalApp />} />
        <Route path="/kiosk" element={<KioskApp />} />
        <Route path="/*" element={<DashboardApp />} />
      </Routes>
    </Suspense>
  );
}
