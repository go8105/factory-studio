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

export type EntryKind =
  | "ARRIVE"
  | "START"
  | "COMPLETE"
  | "ISSUE"
  | "PACK"
  | "RECEIVE"
  | "DOWNTIME"
  | "INSPECT"
  | "PUTAWAY"
  | "PICK"
  | "COUNT"
  | "MOVE";
export type Mode = "PRODUCTION" | "WAREHOUSE";

export type PlanStep = {
  sequenceNo: number;
  processName: string | null;
  inputQty: string | null;
};
export type InspectionItem = {
  seq: number;
  name: string;
  method: "RANGE" | "PASS_FAIL";
  lowerLimit: string | null;
  upperLimit: string | null;
  unit: string | null;
};
/** 창고에서 할 일은 사무실이 낸 지시에 적혀 있다. 스캔한 것이 걸린 **열린 지시의 한 줄**. */
export type Task = {
  entryKind: EntryKind;
  docNo: string;
  lineNo: number | null;
  lineId: number | null;
  itemCode: string;
  itemName: string;
  lotNo: string | null;
  unit: string;
  qty: string | null;
  fromLocation: string | null;
  toLocation: string | null;
};
export type Plan = {
  found: boolean;
  lotNo?: string;
  unit?: string;
  running?: PlanStep | null;
  next?: PlanStep | null;
  inspectionItems?: InspectionItem[];
  tasks?: Task[];
};
export type ScanResult = {
  barcode: string;
  targetKind: string;
  result: "OK" | "WARN" | "REJECT";
  message: string | null;
  code: string | null;
  label: string | null;
  state: string | null;
  allowed: EntryKind[];
  plan: Plan | null;
};
export type Code = { code: string; name: string };
export type Lookups = {
  equipments: Code[];
  defectCodes: Code[];
  reasonCodes: Code[];
};
export type ImportResult = {
  result: "APPLIED" | "REJECTED";
  rejectReason: string | null;
  importedAt: string;
};
export type Entry = {
  id: number;
  entryNo: string;
  entryKind: EntryKind;
  confirmedAt: string;
  lotNo: string | null;
  packingNo: string | null;
  itemCode: string | null;
  locationCode: string | null;
  toLocationCode: string | null;
  docNo: string | null;
  qty: string | null;
  goodQty: string | null;
  defectQty: string | null;
  importResult?: ImportResult | null;
};

// RECEIVE·ISSUE는 생산과 창고에서 **뜻이 다르다**(완제품 입고/입고 검수, 자재 투입/생산 불출).
// 그래서 이름만으로는 부를 수 없고 단말 모드를 함께 본다.
const LABELS: Record<string, string> = {
  "PRODUCTION:ARRIVE": "공정 입고",
  "PRODUCTION:START": "작업 시작",
  "PRODUCTION:COMPLETE": "작업 완료",
  "PRODUCTION:ISSUE": "자재 투입",
  "PRODUCTION:PACK": "패킹",
  "PRODUCTION:RECEIVE": "완제품 입고",
  "PRODUCTION:DOWNTIME": "비가동",
  "PRODUCTION:INSPECT": "공정 검사",
  "WAREHOUSE:RECEIVE": "입고 검수",
  "WAREHOUSE:PUTAWAY": "적치",
  "WAREHOUSE:PICK": "피킹",
  "WAREHOUSE:ISSUE": "생산 불출",
  "WAREHOUSE:COUNT": "실사",
  "WAREHOUSE:MOVE": "위치 이동",
};

export const entryLabel = (mode: Mode, kind: EntryKind) =>
  LABELS[`${mode}:${kind}`] ?? kind;
