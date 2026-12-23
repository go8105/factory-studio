// POP 라우트 묶음. App에서 lazy로 불러 포털 첫 번들에서 분리한다.
import { Navigate, Route, Routes } from "react-router-dom";
import { NotFound } from "../shared/components";
import { PopLayout } from "./PopLayout";
import { Station } from "./Station";
import { Terminals } from "./Terminals";

export default function PopRoutes() {
  return (
    <Routes>
      <Route element={<PopLayout />}>
        <Route index element={<Navigate to="station" replace />} />
        <Route path="station" element={<Station />} />
        <Route path="terminals" element={<Terminals />} />
        <Route path="*" element={<NotFound />} />
      </Route>
    </Routes>
  );
}
