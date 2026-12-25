// R-13 운임표 — 권역 × 톤수 기본 운임과 추가 요금 (UI-03 S 패턴, DSN-23 F05·F31·Q5).
// 적용일 이력이다: 요금이 바뀌면 고치지 않고 적용일이 다른 줄을 새로 더한다.
import { useApiLists } from "../shared/hooks";
import { MasterScreen, type MasterSpec } from "../shared/master";
import {
  MODULE_OFF,
  TMS,
  RefSelect,
  amount,
  money,
  nameOf,
  type FreightRate,
  type Zone,
} from "./common";

type Draft = {
  zoneId: number | null;
  tonnage: string;
  baseRate: string;
  extraStopRate: string;
  waitingRatePerHour: string;
  validFrom: string;
};

export function FreightRates() {
  const { data } = useApiLists<[Zone[]]>(TMS, ["/zones?limit=200"]);
  const zones = data?.[0];
  const spec: MasterSpec<FreightRate, Draft> = {
    id: "R-13",
    title: "운임표",
    subtitle: "권역과 톤수로 정하는 기본 운임입니다",
    help: "tms/r-13",
    base: `${TMS}/freight-rates`,
    blank: {
      zoneId: null,
      tonnage: "5",
      baseRate: "0",
      extraStopRate: "0",
      waitingRatePerHour: "0",
      validFrom: new Date().toISOString().slice(0, 10),
    },
    intro: (
      <p role="note" className="muted">
        <strong>적용일 이력입니다.</strong> 요금이 바뀌면 고치지 말고 적용일이
        다른 줄을 새로 더하세요 — 지난 배차의 운임 근거가 남아야 합니다. 권역과
        톤수, 적용일은 등록한 뒤 바꿀 수 없습니다.
      </p>
    ),
    columns: [
      { key: "validFrom", label: "적용일" },
      { key: "zoneId", label: "권역", render: (r) => nameOf(zones, r.zoneId) },
      { key: "tonnage", label: "톤수", render: (r) => amount(r.tonnage, "톤") },
      { key: "baseRate", label: "기본 운임", render: (r) => money(r.baseRate) },
      {
        key: "extraStopRate",
        label: "경유지 1곳",
        render: (r) => money(r.extraStopRate),
      },
      {
        key: "waitingRatePerHour",
        label: "대기 시간당",
        render: (r) => money(r.waitingRatePerHour),
      },
    ],
    fields: [
      { kind: "date", key: "validFrom", label: "적용일", required: true },
      { kind: "text", key: "tonnage", label: "톤수", required: true },
      { kind: "text", key: "baseRate", label: "기본 운임(원)", required: true },
      { kind: "text", key: "extraStopRate", label: "경유지 1곳 추가(원)" },
      { kind: "text", key: "waitingRatePerHour", label: "대기 시간당(원)" },
    ],
    extra: (draft, set, errors) => (
      <RefSelect
        label="권역"
        value={draft.zoneId}
        rows={zones}
        blank="고르세요"
        error={errors.zoneId}
        onChange={(zoneId) => set({ zoneId })}
      />
    ),
    labels: {
      create: "운임 등록",
      caption: "운임표",
      emptyReason: "운임이 없습니다. 권역을 먼저 만들고 등록하세요.",
      editTitle: (row) => `${row.validFrom} 운임 수정`,
      deleted: (row) => `삭제했습니다. ${row.validFrom} 운임`,
      moduleOff: MODULE_OFF,
    },
  };
  return <MasterScreen spec={spec} />;
}
