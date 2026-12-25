// R-10 차량·기사 — 배차에 넣을 차와 사람 (UI-03 S 패턴, DSN-23 F01·F03).
// 용차는 운송사가 있어야 하고 자차는 없어야 한다(DB CHECK와 같은 규칙).
import { useState } from "react";
import { useApiLists } from "../shared/hooks";
import { CODE_PATTERN, MasterScreen, type MasterSpec } from "../shared/master";
import { used } from "./Carriers";
import {
  MODULE_OFF,
  OWNERSHIP_LABEL,
  RefSelect,
  TMS,
  amount,
  nameOf,
  type Carrier,
  type Driver,
  type Ownership,
  type Vehicle,
} from "./common";

type VehicleDraft = {
  vehicleNo: string;
  ownership: Ownership;
  carrierId: number | null;
  tonnage: string;
  maxWeightKg: string;
  maxVolumeM3: string;
  isActive: boolean;
};
type DriverDraft = {
  code: string;
  name: string;
  phone: string;
  carrierId: number | null;
  isActive: boolean;
};

export function Vehicles() {
  const [tab, setTab] = useState<"vehicle" | "driver">("vehicle");
  const { data } = useApiLists<[Carrier[]]>(TMS, ["/carriers?limit=200"]);
  const carriers = data?.[0];

  const vehicleSpec: MasterSpec<Vehicle, VehicleDraft> = {
    id: "R-10",
    title: "차량",
    subtitle: "배차에 넣을 차와 적재 한도입니다",
    help: "tms/r-10",
    base: `${TMS}/vehicles`,
    blank: {
      vehicleNo: "",
      ownership: "OWN",
      carrierId: null,
      tonnage: "5",
      maxWeightKg: "5000",
      maxVolumeM3: "20",
      isActive: true,
    },
    filter: { label: "사용 중인 차량만", query: "active=true" },
    intro: (
      <p role="note" className="muted">
        적재 한도는 <strong>배차 적재율 경고의 기준</strong>입니다. 지금은{" "}
        <strong>중량만</strong> 씁니다 — 품목 부피를 가진 곳이 아직 없어 용적은
        받아 두기만 합니다.
      </p>
    ),
    columns: [
      { key: "vehicleNo", label: "차량 번호" },
      {
        key: "ownership",
        label: "구분",
        render: (r) => OWNERSHIP_LABEL[r.ownership],
      },
      {
        key: "carrierId",
        label: "운송사",
        render: (r) => nameOf(carriers, r.carrierId),
      },
      { key: "tonnage", label: "톤수", render: (r) => amount(r.tonnage, "톤") },
      {
        key: "maxWeightKg",
        label: "적재 중량",
        render: (r) => amount(r.maxWeightKg, "kg"),
      },
      {
        key: "maxVolumeM3",
        label: "적재 용적",
        render: (r) => amount(r.maxVolumeM3, "㎥"),
      },
      used<Vehicle>(),
    ],
    fields: [
      {
        kind: "text",
        key: "vehicleNo",
        label: "차량 번호",
        required: true,
        maxLength: 20,
        title: "체험용 합성 번호를 적습니다.",
      },
      {
        kind: "select",
        key: "ownership",
        label: "구분",
        options: OWNERSHIP_LABEL,
        note: "용차는 운송사를 골라야 합니다.",
      },
      { kind: "text", key: "tonnage", label: "톤수", required: true },
      {
        kind: "text",
        key: "maxWeightKg",
        label: "적재 중량(kg)",
        required: true,
      },
      {
        kind: "text",
        key: "maxVolumeM3",
        label: "적재 용적(㎥)",
        required: true,
      },
      { kind: "check", key: "isActive", label: "사용" },
    ],
    extra: (draft, set, errors) => (
      <RefSelect
        label="운송사"
        value={draft.carrierId}
        rows={carriers}
        blank="자차 (운송사 없음)"
        error={errors.carrierId}
        note="자차는 비워 둡니다."
        onChange={(carrierId) => set({ carrierId })}
      />
    ),
    labels: {
      create: "차량 등록",
      caption: "차량",
      emptyReason: "차량이 없습니다. 배차하려면 먼저 등록하세요.",
      editTitle: (row) => `${row.vehicleNo} 수정`,
      deleted: (row) => `삭제했습니다. ${row.vehicleNo}`,
      moduleOff: MODULE_OFF,
    },
  };

  const driverSpec: MasterSpec<Driver, DriverDraft> = {
    id: "R-10",
    title: "기사",
    subtitle: "배차에 넣을 기사입니다",
    help: "tms/r-10",
    base: `${TMS}/drivers`,
    blank: { code: "", name: "", phone: "", carrierId: null, isActive: true },
    filter: { label: "사용 중인 기사만", query: "active=true" },
    intro: (
      <p role="note" className="muted">
        <strong>기사 코드가 곧 기사 화면의 열쇠입니다.</strong> 체험 범위라
        비밀번호가 없으니, 코드를 아는 사람은 남의 배송도 볼 수 있습니다.
        이름·연락처는 합성 값만 적으세요.
      </p>
    ),
    columns: [
      { key: "code", label: "코드" },
      { key: "name", label: "이름" },
      { key: "phone", label: "연락처", render: (r) => r.phone ?? "—" },
      {
        key: "carrierId",
        label: "소속",
        render: (r) =>
          r.carrierId == null ? "자사" : nameOf(carriers, r.carrierId),
      },
      used<Driver>(),
    ],
    fields: [
      {
        kind: "text",
        key: "code",
        label: "코드",
        required: true,
        maxLength: 30,
        pattern: CODE_PATTERN,
        title: "영문 대문자·숫자로 시작하는 1~30자",
        upper: true,
      },
      {
        kind: "text",
        key: "name",
        label: "이름",
        required: true,
        maxLength: 60,
      },
      { kind: "text", key: "phone", label: "연락처(선택)", maxLength: 30 },
      { kind: "check", key: "isActive", label: "사용" },
    ],
    extra: (draft, set, errors) => (
      <RefSelect
        label="소속 운송사"
        value={draft.carrierId}
        rows={carriers}
        blank="자사 기사"
        error={errors.carrierId}
        note="용차 기사만 운송사를 고릅니다."
        onChange={(carrierId) => set({ carrierId })}
      />
    ),
    labels: {
      create: "기사 등록",
      caption: "기사",
      emptyReason: "기사가 없습니다. 배차하려면 먼저 등록하세요.",
      editTitle: (row) => `${row.name} 수정`,
      deleted: (row) => `삭제했습니다. ${row.name}`,
      moduleOff: MODULE_OFF,
    },
  };

  return (
    <>
      <div className="filter-bar" role="tablist" aria-label="차량·기사">
        <button
          type="button"
          role="tab"
          aria-selected={tab === "vehicle"}
          onClick={() => setTab("vehicle")}
        >
          차량
        </button>
        <button
          type="button"
          role="tab"
          aria-selected={tab === "driver"}
          onClick={() => setTab("driver")}
        >
          기사
        </button>
      </div>
      {tab === "vehicle" ? (
        <MasterScreen key="vehicle" spec={vehicleSpec} />
      ) : (
        <MasterScreen key="driver" spec={driverSpec} />
      )}
    </>
  );
}
