// CRM 라우트 묶음. App에서 lazy로 불러 포털 첫 번들에서 분리한다.
import { Navigate, Route, Routes } from "react-router-dom";
import { NotFound } from "../shared/components";
import { Accounts } from "./Accounts";
import { CrmLayout } from "./CrmLayout";
import { Leads } from "./Leads";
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
        <Route path="sales-reps" element={<Reps />} />
        <Route path="*" element={<NotFound />} />
      </Route>
    </Routes>
  );
}
