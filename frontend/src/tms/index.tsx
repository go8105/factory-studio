// TMS 라우트 묶음. App에서 lazy로 불러 포털 첫 번들에서 분리한다.
import { Navigate, Route, Routes } from "react-router-dom";
import { NotFound } from "../shared/components";
import { Board, Metrics } from "./Board";
import { Candidates } from "./Candidates";
import { Carriers } from "./Carriers";
import { Charges } from "./Charges";
import { DeliveryPoints } from "./DeliveryPoints";
import { Dispatches } from "./Dispatches";
import { DeliveryResult, MyDeliveries } from "./Driver";
import { FreightRates } from "./FreightRates";
import { Inbound } from "./Inbound";
import { Plan } from "./Plan";
import { Settlements } from "./Settlements";
import { TmsLayout } from "./TmsLayout";
import { Vehicles } from "./Vehicles";

export default function TmsRoutes() {
  return (
    <Routes>
      <Route element={<TmsLayout />}>
        <Route index element={<Navigate to="board" replace />} />
        <Route path="board" element={<Board />} />
        <Route path="dispatch-candidates" element={<Candidates />} />
        <Route path="dispatch-plan" element={<Plan />} />
        <Route path="dispatches" element={<Dispatches />} />
        <Route path="inbound-dispatches" element={<Inbound />} />
        <Route path="my-deliveries" element={<MyDeliveries />} />
        <Route path="delivery-result" element={<DeliveryResult />} />
        <Route path="charges" element={<Charges />} />
        <Route path="settlements" element={<Settlements />} />
        <Route path="vehicles" element={<Vehicles />} />
        <Route path="carriers" element={<Carriers />} />
        <Route path="delivery-points" element={<DeliveryPoints />} />
        <Route path="freight-rates" element={<FreightRates />} />
        <Route path="metrics" element={<Metrics />} />
        <Route path="*" element={<NotFound />} />
      </Route>
    </Routes>
  );
}
