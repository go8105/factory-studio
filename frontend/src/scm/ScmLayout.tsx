// SCM 솔루션 레이아웃: 공통 SolutionLayout에 메뉴만 넘긴다 (UI-01)
import { SolutionLayout } from "../shared/SolutionLayout";
import { scmScreens } from "../shared/menuCatalog";
export { scmScreens } from "../shared/menuCatalog";

export function ScmLayout() {
  return (
    <SolutionLayout
      name="SCM"
      title="SCM 공급망관리"
      base="/scm"
      screens={scmScreens}
    />
  );
}
