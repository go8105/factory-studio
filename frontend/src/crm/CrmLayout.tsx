// CRM 솔루션 레이아웃: 공통 SolutionLayout에 메뉴만 넘긴다 (UI-01)
import { SolutionLayout } from "../shared/SolutionLayout";
import { crmScreens } from "../shared/menuCatalog";
export { crmScreens } from "../shared/menuCatalog";

export function CrmLayout() {
  return (
    <SolutionLayout
      name="CRM"
      title="CRM 고객·영업"
      base="/crm"
      screens={crmScreens}
    />
  );
}
