// SCM 라우트 묶음. App에서 lazy로 불러 포털 첫 번들에서 분리한다.
import { Navigate, Route, Routes } from "react-router-dom";
import { NotFound } from "../shared/components";
import { PlanItems } from "./PlanItems";
import { ScmLayout } from "./ScmLayout";
import { SupplierItems } from "./SupplierItems";

export default function ScmRoutes() {
  return (
    <Routes>
      <Route element={<ScmLayout />}>
        <Route index element={<Navigate to="plan-items" replace />} />
        <Route path="plan-items" element={<PlanItems />} />
        <Route path="supplier-items" element={<SupplierItems />} />
        <Route path="*" element={<NotFound />} />
      </Route>
    </Routes>
  );
}
