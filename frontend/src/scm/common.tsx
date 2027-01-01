// SCM 화면 공통 (DSN-26): API 경로·타입·문구.
import { useApiLists, useApiSend } from "../shared/hooks";
export { fieldErrors, moduleOff } from "../shared/hooks";

export const SCM = "/api/v1/scm";
export const MODULE_OFF =
  "SCM을 사용하지 않도록 설정했습니다. 내 공간에서 다시 켤 수 있습니다.";

export const useLists = <T extends unknown[]>(paths: string[]) =>
  useApiLists<T>(SCM, paths);
export const useSend = (onDone: () => void) => useApiSend(SCM, onDone);

/** 남이 가진 목록. 그 솔루션이 꺼져 있으면 `sourceOff`이고 화면은 직접 입력으로 바뀐다. */
export type Candidates<T> = { sourceOff: boolean; rows: T[] };
export type ItemCandidate = {
  itemCode: string;
  name: string;
  baseUnit: string;
};
export type PartnerCandidate = {
  partnerCode: string;
  partnerName: string;
};

export const METHODS: Record<string, string> = {
  AUTO: "자동 추천",
  MA: "이동평균",
  SES: "지수평활",
  SEASONAL: "계절 지수",
};

export type PlanItem = {
  id: number;
  itemCode: string;
  itemName: string;
  unit: string;
  isPlanned: boolean;
  methodPref: string;
  serviceLevel: string;
  leadTimeDays: number;
  moq: string | null;
  orderMultiple: string | null;
};

export type SupplierItem = {
  id: number;
  itemCode: string;
  partnerCode: string;
  priority: number;
  sharePct: string;
  contractLeadTimeDays: number;
  validFrom: string;
};

/** 고를 목록을 select 칸이 쓰는 모양으로. 꺼져 있으면 비어서 직접 입력으로 남는다. */
export const options = <T,>(
  found: Candidates<T> | undefined,
  code: (row: T) => string,
  label: (row: T) => string,
): Record<string, string> =>
  Object.fromEntries((found?.rows ?? []).map((r) => [code(r), label(r)]));
