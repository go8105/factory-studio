// CRM 라우트 묶음. App에서 lazy로 불러 포털 첫 번들에서 분리한다.
import { Navigate, Route, Routes } from "react-router-dom";
import { NotFound } from "../shared/components";
import { Accounts } from "./Accounts";
import { Activities } from "./Activities";
import { Campaigns } from "./Campaigns";
import { Dashboard } from "./Dashboard";
import { CrmLayout } from "./CrmLayout";
import { Inquiries } from "./Inquiries";
import { Leads } from "./Leads";
import { Performance } from "./Performance";
import { Opportunities } from "./Opportunities";
import { Pipeline } from "./Pipeline";
import { Reps } from "./Reps";

export default function CrmRoutes() {
  return (
    <Routes>
      <Route element={<CrmLayout />}>
        <Route index element={<Navigate to="leads" replace />} />
        <Route path="leads" element={<Leads />} />
        <Route path="accounts" element={<Accounts />} />
        <Route path="opportunities" element={<Opportunities />} />
        <Route path="pipeline" element={<Pipeline />} />
        <Route path="dashboard" element={<Dashboard />} />
        <Route path="performance" element={<Performance />} />
        <Route path="activities" element={<Activities />} />
        <Route path="inquiries" element={<Inquiries />} />
        <Route path="campaigns" element={<Campaigns />} />
        <Route path="sales-reps" element={<Reps />} />
        <Route path="*" element={<NotFound />} />
      </Route>
    </Routes>
  );
}
