// PLM 솔루션 레이아웃: 공통 SolutionLayout에 메뉴만 넘긴다 (UI-01)
import { SolutionLayout } from "../shared/SolutionLayout";
import { plmScreens } from "../shared/menuCatalog";
export { plmScreens } from "../shared/menuCatalog";

export function PlmLayout() {
  return (
    <SolutionLayout
      name="PLM"
      title="PLM 제품 생애주기"
      base="/plm"
      screens={plmScreens}
    />
  );
}
