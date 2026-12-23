// POP 라우트 묶음. App에서 lazy로 불러 포털 첫 번들에서 분리한다.
import { Navigate, Route, Routes } from "react-router-dom";
import { NotFound } from "../shared/components";
import { PopLayout } from "./PopLayout";
import { ScanScreen, SPECS } from "./Scan";
import { Station } from "./Station";
import { Terminals } from "./Terminals";

export default function PopRoutes() {
  return (
    <Routes>
      <Route element={<PopLayout />}>
        <Route index element={<Navigate to="station" replace />} />
        <Route path="station" element={<Station />} />
        {/* 스캔 화면 일곱은 같은 엔진에 선언만 다르다 (T-03~T-09). */}
        {Object.entries(SPECS).map(([path, spec]) => (
          <Route key={path} path={path} element={<ScanScreen spec={spec} />} />
        ))}
        <Route path="terminals" element={<Terminals />} />
        <Route path="*" element={<NotFound />} />
      </Route>
    </Routes>
  );
}
