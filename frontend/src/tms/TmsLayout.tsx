// TMS 솔루션 레이아웃: 공통 SolutionLayout에 메뉴만 넘긴다 (UI-01)
import { SolutionLayout } from "../shared/SolutionLayout";
import { tmsScreens } from "../shared/menuCatalog";
export { tmsScreens } from "../shared/menuCatalog";

export function TmsLayout() {
  return (
    <SolutionLayout
      name="TMS"
      title="TMS 운송관리"
      base="/tms"
      screens={tmsScreens}
    />
  );
}
