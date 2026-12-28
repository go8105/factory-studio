import { useId } from "react";
// TMS 화면 공통 (DSN-23): API 경로·타입·문구.
export const TMS = "/api/v1/tms";

export type Ownership = "OWN" | "HIRED";
export const OWNERSHIP_LABEL: Record<Ownership, string> = {
  OWN: "자차",
  HIRED: "용차",
};

export type Carrier = {
  id: number;
  code: string;
  name: string;
  erpPartnerCode: string | null;
  phone: string | null;
  isActive: boolean;
};
export type Vehicle = {
  id: number;
  vehicleNo: string;
  ownership: Ownership;
  carrierId: number | null;
  tonnage: string;
  maxWeightKg: string;
  maxVolumeM3: string;
  isActive: boolean;
};
export type Driver = {
  id: number;
  code: string;
  name: string;
  phone: string | null;
  carrierId: number | null;
  isActive: boolean;
};
export type Zone = {
  id: number;
  code: string;
  name: string;
  isActive: boolean;
};
export type DeliveryPoint = {
  id: number;
  code: string;
  partnerCode: string;
  name: string;
  address: string;
  zoneId: number;
  unloadNote: string | null;
  isActive: boolean;
};
export type FreightRate = {
  id: number;
  zoneId: number;
  tonnage: string;
  baseRate: string;
  extraStopRate: string;
  waitingRatePerHour: string;
  validFrom: string;
};

export const MODULE_OFF =
  "TMS를 사용하지 않도록 설정했습니다. 내 공간에서 다시 켤 수 있습니다.";

export const money = (value: string | null) =>
  value == null ? "—" : `${Number(value).toLocaleString("ko-KR")}원`;
/** 수량·중량은 뒤에 붙는 0을 떼고 보여 준다. DB가 "5.0"으로 돌려준다. */
export const amount = (value: string, unit: string) =>
  `${Number(value).toLocaleString("ko-KR")}${unit}`;

/** 고른 id를 이름으로 바꾸는 표. 선택 목록을 이미 불러왔으니 서버에 다시 묻지 않는다. */
export const nameOf = (
  rows: { id: number; code: string; name: string }[] | undefined,
  id: number | null,
) => {
  if (id == null) return "—";
  const found = rows?.find((r) => r.id === id);
  return found ? `${found.name} (${found.code})` : `#${id}`;
};

/** 다른 기준정보 한 줄을 고르는 선택 상자.
 *
 * 공통 엔진의 select는 **글자**를 돌려주는데 여기 값은 id(숫자)라 따로 둔다.
 * 비운 값은 빈 글자가 아니라 **null**이다 — 자차에는 운송사가 없다. */
export function RefSelect({
  label,
  value,
  rows,
  blank,
  error,
  note,
  onChange,
}: {
  label: string;
  value: number | null;
  rows: { id: number; code: string; name: string }[] | undefined;
  blank: string;
  error?: string;
  note?: string;
  onChange: (id: number | null) => void;
}) {
  const id = useId();
  return (
    <div className="field">
      <label htmlFor={id}>{label}</label>
      <select
        id={id}
        value={value == null ? "" : String(value)}
        aria-invalid={!!error}
        aria-describedby={error || note ? `${id}-error` : undefined}
        onChange={(event) =>
          onChange(event.target.value ? Number(event.target.value) : null)
        }
      >
        <option value="">{blank}</option>
        {(rows ?? []).map((row) => (
          <option key={row.id} value={row.id}>
            {row.name} ({row.code})
          </option>
        ))}
      </select>
      {(error || note) && <small id={`${id}-error`}>{error ?? note}</small>}
    </div>
  );
}

// ── 배차 (R-02~R-04) ─────────────────────────────────────────────────────────

export type OrderLine = {
  lineNo: number;
  itemCode: string;
  qty: string;
  unit: string;
};
export type Candidate = {
  shipmentOrderNo: string;
  partnerCode: string;
  partnerName: string;
  dueOn: string | null;
  lines: OrderLine[];
  weightKg: string;
  /** 한 줄이라도 단위 중량을 모르면 참. 적재율을 믿으면 안 된다는 뜻이다. */
  weightUnknown: boolean;
  pickedAt: string | null;
  /** WMS가 꺼져 있으면 거짓 — '피킹 안 됨'이 아니라 '모른다'. */
  pickingKnown: boolean;
  dispatchNo: string | null;
  deliveryPointCode: string | null;
  deliveryPointName: string | null;
};
export type Candidates = { sourceOff: string | null; rows: Candidate[] };

export type DispatchStatus =
  "PLANNED" | "LOADED" | "DEPARTED" | "COMPLETED" | "CANCELLED";
export type StopStatus =
  | "PENDING"
  | "LOADED"
  | "ARRIVED"
  | "DELIVERED"
  | "PARTIAL"
  | "FAILED"
  | "CANCELLED";

export const DISPATCH_LABEL: Record<DispatchStatus, string> = {
  PLANNED: "계획",
  LOADED: "상차 완료",
  DEPARTED: "운행 중",
  COMPLETED: "운행 완료",
  CANCELLED: "취소",
};
export const DISPATCH_TONE: Record<
  DispatchStatus,
  "normal" | "warning" | "issue"
> = {
  PLANNED: "warning",
  LOADED: "normal",
  DEPARTED: "normal",
  COMPLETED: "normal",
  CANCELLED: "issue",
};
export const STOP_LABEL: Record<StopStatus, string> = {
  PENDING: "상차 전",
  LOADED: "상차 완료",
  ARRIVED: "도착",
  DELIVERED: "인수",
  PARTIAL: "부분 인수",
  FAILED: "실패",
  CANCELLED: "취소",
};
export const STOP_TONE: Record<StopStatus, "normal" | "warning" | "issue"> = {
  PENDING: "warning",
  LOADED: "normal",
  ARRIVED: "normal",
  DELIVERED: "normal",
  PARTIAL: "warning",
  FAILED: "issue",
  CANCELLED: "issue",
};

export type Stop = {
  seq: number;
  kind: "DELIVERY" | "PICKUP";
  shipmentOrderNo: string | null;
  poNo: string | null;
  inboundNoticeNo: string | null;
  weightKg: string;
  status: StopStatus;
  loadedAt: string | null;
  arrivedAt: string | null;
  finishedAt: string | null;
  receiverName: string | null;
  failReason: string | null;
  note: string | null;
  pointCode: string;
  pointName: string;
  address: string;
  unloadNote: string | null;
  zoneCode: string;
  zoneName: string;
};
export type Dispatch = {
  dispatchNo: string;
  dispatchOn: string;
  direction: "OUTBOUND" | "INBOUND";
  status: DispatchStatus;
  loadedAt: string | null;
  departedAt: string | null;
  completedAt: string | null;
  totalWeightKg: string | null;
  cancelReason: string | null;
  vehicleNo: string;
  ownership: Ownership;
  maxWeightKg: string;
  driverName: string;
  driverCode: string;
  stopCount: number;
  pendingCount: number;
  weightKg: string;
  /** 실을 것이 0이면 null — 0%가 아니라 '계산 불가'다(단위 중량을 모르는 경우). */
  loadRate: string | null;
  stops?: Stop[];
};

export const weight = (value: string) =>
  `${Number(value).toLocaleString("ko-KR", { maximumFractionDigits: 1 })}kg`;
export const today = () => new Date().toLocaleDateString("sv-SE");

// ── 조달·운임·정산 (R-05·R-08·R-09) ──────────────────────────────────────────

export type PoLine = {
  lineNo: number;
  itemCode: string;
  itemName: string;
  quantity: string;
  unit: string;
};
export type InboundOrder = {
  poNo: string;
  partnerCode: string;
  partnerName: string;
  dueOn: string | null;
  lines: PoLine[];
  dispatchNo: string | null;
  pickupPointCode: string | null;
  pickupPointName: string | null;
};
export type InboundNotice = {
  noticeNo: string;
  expectedOn: string | null;
  partnerRef: string | null;
  vehicleNo: string | null;
  lines: {
    lineNo: number;
    itemCode: string;
    itemName: string;
    expectedQty: string;
    unit: string;
  }[];
  dispatchNo: string | null;
};
export type InboundCandidates = {
  sourceOff: string | null;
  /** WMS가 꺼져 있으면 거짓 — 입고 예정이 '없다'가 아니라 '모른다'. */
  noticesKnown: boolean;
  orders: InboundOrder[];
  notices: InboundNotice[];
};

export type ChargeKind =
  "BASE" | "EXTRA_STOP" | "WAITING" | "TOLL" | "FUEL" | "OTHER";
export const CHARGE_LABEL: Record<ChargeKind, string> = {
  BASE: "기본 운임",
  EXTRA_STOP: "경유지",
  WAITING: "대기",
  TOLL: "통행료",
  FUEL: "유류비",
  OTHER: "기타",
};
/** 사람이 적는 비용. 운임 둘은 운행 완료가 만든다. */
export const MANUAL_KINDS: ChargeKind[] = ["WAITING", "TOLL", "FUEL", "OTHER"];

export type Charge = {
  id: number;
  kind: ChargeKind;
  amount: string;
  currency: string;
  note: string | null;
};
export type Charges = {
  dispatchNo: string;
  status: DispatchStatus;
  ownership: Ownership;
  rows: Charge[];
  totalAmount: string;
  currency: string;
  settlementNo: string | null;
  /** 확정된 정산에 들어갔으면 참 — 더 고치지 않는다. */
  locked: boolean;
};

export type SettlementStatus = "draft" | "confirmed" | "cancelled";
export const SETTLEMENT_LABEL: Record<SettlementStatus, string> = {
  draft: "작성 중",
  confirmed: "확정",
  cancelled: "취소",
};
export const SETTLEMENT_TONE: Record<
  SettlementStatus,
  "normal" | "warning" | "issue"
> = { draft: "warning", confirmed: "normal", cancelled: "issue" };

export type SettledDispatch = {
  dispatchNo: string;
  dispatchOn: string;
  direction: "OUTBOUND" | "INBOUND";
  amount: string;
};
export type Settlement = {
  settlementNo: string;
  settleMonth: string;
  totalAmount: string;
  currency: string;
  status: SettlementStatus;
  confirmedAt: string | null;
  cancelReason: string | null;
  carrierCode: string;
  carrierName: string;
  erpPartnerCode: string | null;
  dispatchCount: number;
  dispatches?: SettledDispatch[];
};
export type SettleTargets = {
  month: string;
  rows: SettledDispatch[];
  totalAmount: string;
  currency: string;
};

export const DIRECTION_LABEL = { OUTBOUND: "출하", INBOUND: "조달" } as const;
/** 이번 달 'YYYY-MM'. 정산 화면의 기본값이다. */
export const thisMonth = () =>
  new Date().toLocaleDateString("sv-SE").slice(0, 7);
