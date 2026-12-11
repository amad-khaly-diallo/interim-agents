import { Navigate, Route, Routes } from "react-router";
import { RequireAuth } from "./auth/RequireAuth";
import { AppLayout } from "./components/AppLayout";
import { AgentsPage } from "./pages/AgentsPage";
import { ApprovalsPage } from "./pages/ApprovalsPage";
import { CandidatesPage } from "./pages/CandidatesPage";
import { LoginPage } from "./pages/LoginPage";
import { MissionsPage } from "./pages/MissionsPage";
import { OverviewPage } from "./pages/OverviewPage";
import { RobotPage } from "./pages/RobotPage";

export function DashboardApp() {
  return (
    <Routes>
      <Route path="/login" element={<LoginPage />} />
      <Route element={<RequireAuth />}>
        <Route element={<AppLayout />}>
          <Route index element={<OverviewPage />} />
          <Route path="approvals/:approvalId?" element={<ApprovalsPage />} />
          <Route path="agents" element={<AgentsPage />} />
          <Route path="candidates/:candidateId?" element={<CandidatesPage />} />
          <Route path="missions/:missionId?" element={<MissionsPage />} />
          <Route path="robot" element={<RobotPage />} />
        </Route>
      </Route>
      <Route path="*" element={<Navigate to="/" replace />} />
    </Routes>
  );
}
