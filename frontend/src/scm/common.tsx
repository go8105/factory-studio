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

export type DemandRow = {
  id: number;
  itemCode: string;
  itemName: string | null;
  unit: string | null;
  historyMonth: string;
  qty: string;
  capturedAt: string;
};

export type CaptureResult = {
  added: number;
  updated: number;
  unchanged: number;
  clamped: number;
  skipped: number;
  months: string[];
};

export type Run = {
  id: number;
  runNo: string;
  baseMonth: string;
  horizonMonths: number;
  version: number;
  status: "draft" | "confirmed" | "superseded";
  confirmedAt: string | null;
  createdAt: string;
  lineCount: number;
  itemCount: number;
  /** 등록했지만 이력이 없어 줄을 못 만든 품목. 만들 때만 온다. */
  withoutHistory?: string[];
};

export type Line = {
  id: number;
  itemCode: string;
  itemName: string | null;
  unit: string | null;
  targetMonth: string;
  method: string;
  statQty: string;
  adjustedQty: string;
  adjustReason: string | null;
  /** 되짚어 잰 오차(%). 잴 수 없었으면 null — 0%가 아니다. */
  methodMape: string | null;
};

export type AccuracyRow = {
  itemCode: string;
  itemName: string | null;
  month: string;
  actual: string;
  forecast: string | null;
  method: string | null;
  baseMonth: string | null;
  ape: string | null;
};

export type Accuracy = {
  rows: AccuracyRow[];
  summary: {
    measured: number;
    mape: string | null;
    bias: string | null;
    byMethod: Record<string, string>;
  };
};

export const RUN_LABEL: Record<Run["status"], string> = {
  draft: "작성 중",
  confirmed: "확정",
  superseded: "물러남",
};
export const RUN_TONE: Record<Run["status"], "normal" | "warning" | "issue"> = {
  draft: "warning",
  confirmed: "normal",
  superseded: "issue",
};

/** 수량은 소수 셋째 자리까지 저장된다. 읽을 때는 꼬리 0을 떼어 준다. */
export const qty = (value: string) => Number(value).toLocaleString("ko-KR");

/** 지난달. 기준 월의 기본값이다 — 이번 달은 아직 실적이 다 모이지 않았다. */
export const lastMonth = () => {
  const now = new Date();
  now.setMonth(now.getMonth() - 1);
  return now.toISOString().slice(0, 7);
};

export type SopPlan = {
  id: number;
  sopMonth: string;
  forecastRunId: number;
  runNo: string;
  version: number;
  status: "draft" | "confirmed" | "superseded";
  confirmedAt: string | null;
  note: string | null;
  createdAt: string;
  lineCount: number;
  /** 펼 때만 온다. */
  itemCount?: number;
  months?: string[];
  stockOff?: boolean;
  unknownCapacity?: number;
};

export type SopLine = {
  id: number;
  itemCode: string;
  itemName: string | null;
  unit: string | null;
  targetMonth: string;
  demandQty: string;
  capacityQty: string;
  productionQty: string;
  targetDays: string;
  projectedInventory: string;
  targetInventory: string;
  /** 거짓이면 능력을 **모르는** 것이다 — 0이 아니다. `short`는 뜻이 없다. */
  capacityKnown: boolean;
  short: boolean;
  excess: boolean;
};

export type Policy = {
  id: number;
  itemCode: string;
  itemName: string | null;
  unit: string | null;
  calcMonth: string;
  avgMonthlyDemand: string;
  demandStd: string;
  leadTimeDays: number;
  serviceLevel: string;
  zValue: string;
  safetyStock: string;
  reorderPoint: string;
  status: "proposed" | "superseded";
  createdAt: string;
};

export type PolicyResult = {
  month: string;
  proposed: number;
  /** 이력이 두 달이 안 되어 변동을 잴 수 없던 품목. */
  skipped: string[];
};

export type Score = {
  id: number;
  scoreMonth: string;
  partnerCode: string;
  poLineCount: number;
  onTimeRate: string;
  avgLeadTimeDays: string;
  /** QMS 등급 스냅샷. QMS를 꺼 뒀으면 null이다. */
  qualityGrade: string | null;
  score: string;
  grade: string;
  createdAt: string;
};

export type ScoreResult = {
  month: string;
  scored: number;
  /** 참이면 품질 30점을 빼고 나머지로 환산했다. */
  qualityOff: boolean;
  /** 발주는 있었지만 그달 입고가 없던 공급처. 0%가 아니라 '잰 적 없음'이다. */
  noReceipt: string[];
};

export const GRADE_TONE: Record<string, "normal" | "warning" | "issue"> = {
  A: "normal",
  B: "normal",
  C: "warning",
  D: "issue",
};

/** 비율(0~1)을 백분율로. */
export const percent = (value: string) =>
  `${(Number(value) * 100).toFixed(1)}%`;

/** SC-01 대시보드. 모두 조회 계산이라 저장하는 숫자가 없다. */
export type Summary = {
  month: string;
  forecastLines: number;
  /** 맞대 볼 실적이 없으면 null이다 — 0%가 아니다. */
  forecastMape: string | null;
  forecastBias: string | null;
  sopLines: number;
  shortageItems: number;
  /** 확정 S&OP가 없거나 수요가 0이면 null이다. */
  inventoryDays: string | null;
  supplierCount: number;
  onTimeRate: string | null;
  supplierScore: string | null;
};

export type Risk = {
  itemCode: string;
  itemName: string | null;
  unit: string | null;
  /** 예상 재고가 안전재고 밑으로 **처음** 내려가는 달. */
  targetMonth: string;
  projectedInventory: string;
  demandQty: string;
  safetyStock: string;
  reorderPoint: string;
};

export type Short = {
  itemCode: string;
  itemName: string | null;
  targetMonth: string;
  productionQty: string;
  capacityQty: string;
};

export type Dashboard = {
  month: string;
  summary: Summary | null;
  /** 기준이 되는 **확정** S&OP. 없으면 위험을 아직 모른다. */
  plan: { id: number; sopMonth: string; version: number; runNo: string } | null;
  risks: Risk[];
  shorts: Short[];
  planned: number;
  items: number;
};

/** SC-02 품목 수급 현황. 실적과 예측은 다른 칸이다. */
export type SupplyRow = {
  month: string;
  /** 지난 달 출하 실적. 앞 달은 null이다. */
  actualQty: string | null;
  forecastQty: string | null;
  productionQty: string | null;
  capacityQty: string | null;
  /** 거짓이면 능력을 **모르는** 것이다. null이면 그 달에 S&OP 줄이 없다. */
  capacityKnown: boolean | null;
  projectedInventory: string | null;
};

export type ItemSupply = {
  itemCode: string;
  itemName: string;
  unit: string;
  isPlanned: boolean;
  leadTimeDays: number;
  serviceLevel: string;
  plan: { id: number; sopMonth: string; version: number; runNo: string } | null;
  rows: SupplyRow[];
  /** 참이면 현재고를 **모른다** — 0이 아니다. */
  wmsOff: boolean;
  stockOnHand: string | null;
  wmsSafetyStock: string | null;
  policy: {
    safetyStock: string;
    reorderPoint: string;
    calcMonth: string;
  } | null;
};
