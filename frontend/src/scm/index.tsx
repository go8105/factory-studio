// SCM 라우트 묶음. App에서 lazy로 불러 포털 첫 번들에서 분리한다.
import { Navigate, Route, Routes } from "react-router-dom";
import { NotFound } from "../shared/components";
import { Accuracy } from "./Accuracy";
import { Dashboard } from "./Dashboard";
import { DemandHistory } from "./DemandHistory";
import { Forecasts } from "./Forecasts";
import { ItemSupply } from "./ItemSupply";
import { PlanItems } from "./PlanItems";
import { Policies } from "./Policies";
import { ScmLayout } from "./ScmLayout";
import { Sop } from "./Sop";
import { SupplierItems } from "./SupplierItems";
import { SupplierScores } from "./SupplierScores";

export default function ScmRoutes() {
  return (
    <Routes>
      <Route element={<ScmLayout />}>
        <Route index element={<Navigate to="dashboard" replace />} />
        <Route path="dashboard" element={<Dashboard />} />
        <Route path="item-supply" element={<ItemSupply />} />
        <Route path="demand-history" element={<DemandHistory />} />
        <Route path="forecasts" element={<Forecasts />} />
        <Route path="accuracy" element={<Accuracy />} />
        <Route path="sop" element={<Sop />} />
        <Route path="inventory-policies" element={<Policies />} />
        <Route path="supplier-scores" element={<SupplierScores />} />
        <Route path="plan-items" element={<PlanItems />} />
        <Route path="supplier-items" element={<SupplierItems />} />
        <Route path="*" element={<NotFound />} />
      </Route>
    </Routes>
  );
}
