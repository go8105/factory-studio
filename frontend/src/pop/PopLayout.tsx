// POP 솔루션 레이아웃: 공통 SolutionLayout에 메뉴만 넘긴다 (DSN-22 화면 설계)
import { SolutionLayout } from "../shared/SolutionLayout";
import { popScreens } from "../shared/menuCatalog";
export { popScreens } from "../shared/menuCatalog";

export function PopLayout() {
  return (
    <SolutionLayout
      name="POP"
      title="POP 현장 단말"
      base="/pop"
      screens={popScreens}
    />
  );
}
