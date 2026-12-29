// PLM 라우트 묶음. App에서 lazy로 불러 포털 첫 번들에서 분리한다.
import { Navigate, Route, Routes } from "react-router-dom";
import { NotFound } from "../shared/components";
import { Bom } from "./Bom";
import { Changes } from "./Changes";
import { Classes } from "./Classes";
import { Costs } from "./Costs";
import { Documents } from "./Documents";
import { ExplodeScreen } from "./Explode";
import { Parts } from "./Parts";
import { Projects } from "./Projects";
import { PlmLayout } from "./PlmLayout";
import { Requests } from "./Requests";

export default function PlmRoutes() {
  return (
    <Routes>
      <Route element={<PlmLayout />}>
        <Route index element={<Navigate to="parts" replace />} />
        <Route path="parts" element={<Parts />} />
        <Route path="bom" element={<Bom />} />
        <Route path="explode" element={<ExplodeScreen />} />
        <Route path="documents" element={<Documents />} />
        <Route path="change-requests" element={<Requests />} />
        <Route path="changes" element={<Changes />} />
        <Route path="projects" element={<Projects />} />
        <Route path="costs" element={<Costs />} />
        <Route path="part-classes" element={<Classes />} />
        <Route path="*" element={<NotFound />} />
      </Route>
    </Routes>
  );
}
