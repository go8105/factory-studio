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
