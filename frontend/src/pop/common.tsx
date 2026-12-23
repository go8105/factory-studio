// POP 화면 공통: 공통 훅에 POP 접두사. 다른 솔루션과 같은 모양이다.
import { EmptyState } from "../shared/components";
import { useApiLists, useApiSend } from "../shared/hooks";
export { fieldErrors, moduleOff } from "../shared/hooks";

export const POP = "/api/v1/pop";

export type Terminal = {
  id: number;
  code: string;
  name: string;
  kind: "KIOSK" | "TABLET" | "HANDY";
  mode: "PRODUCTION" | "WAREHOUSE";
  locationCode: string;
  isActive: boolean;
};
export type Operator = {
  id: number;
  code: string;
  name: string;
  role: "PRODUCTION" | "WAREHOUSE" | "BOTH";
  hrEmployeeCode: string | null;
  isActive: boolean;
};
export type Session = {
  id: number;
  startedAt: string;
  endedAt: string | null;
  terminalCode: string;
  terminalName: string;
  terminalKind: string;
  terminalMode: string;
  locationCode: string;
  operatorCode: string;
  operatorName: string;
  operatorRole: string;
  handover?: boolean;
};

export const MODE_LABEL = { PRODUCTION: "생산", WAREHOUSE: "창고" } as const;
export const KIND_LABEL = {
  KIOSK: "키오스크",
  TABLET: "태블릿",
  HANDY: "핸디",
} as const;
export const ROLE_LABEL = {
  PRODUCTION: "생산",
  WAREHOUSE: "창고",
  BOTH: "생산·창고",
} as const;

export const useLists = <T extends unknown[]>(paths: string[]) =>
  useApiLists<T>(POP, paths);
export const useSend = (onDone: () => void) => useApiSend(POP, onDone);

export const clock = (value: string) =>
  new Date(value).toLocaleTimeString("ko-KR", {
    hour: "2-digit",
    minute: "2-digit",
  });

export function ModuleOff() {
  return (
    <EmptyState
      reason="POP를 사용하지 않도록 설정했습니다. 내 공간에서 다시 켤 수 있습니다."
      to="/workspace"
      action="내 공간으로"
    />
  );
}
