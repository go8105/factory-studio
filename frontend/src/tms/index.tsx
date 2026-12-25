// TMS 라우트 묶음. App에서 lazy로 불러 포털 첫 번들에서 분리한다.
import { Navigate, Route, Routes } from "react-router-dom";
import { NotFound } from "../shared/components";
import { Carriers } from "./Carriers";
import { DeliveryPoints } from "./DeliveryPoints";
import { FreightRates } from "./FreightRates";
import { TmsLayout } from "./TmsLayout";
import { Vehicles } from "./Vehicles";

export default function TmsRoutes() {
  return (
    <Routes>
      <Route element={<TmsLayout />}>
        <Route index element={<Navigate to="vehicles" replace />} />
        <Route path="vehicles" element={<Vehicles />} />
        <Route path="carriers" element={<Carriers />} />
        <Route path="delivery-points" element={<DeliveryPoints />} />
        <Route path="freight-rates" element={<FreightRates />} />
        <Route path="*" element={<NotFound />} />
      </Route>
    </Routes>
  );
}
