// R-12 배송지·권역 — 어디로 가는가 (UI-03 S 패턴, DSN-23 F04·F05).
// 주소는 ERP 거래처의 스냅샷이다. 조달 운송의 상차지(공급처)도 같은 표를 쓴다.
import { useState } from "react";
import { useApiLists } from "../shared/hooks";
import { CODE_PATTERN, MasterScreen, type MasterSpec } from "../shared/master";
import { used } from "./Carriers";
import {
  MODULE_OFF,
  RefSelect,
  TMS,
  nameOf,
  type DeliveryPoint,
  type Zone,
} from "./common";

type PointDraft = {
  code: string;
  partnerCode: string;
  name: string;
  address: string;
  zoneId: number | null;
  unloadNote: string;
  isActive: boolean;
};
type ZoneDraft = { code: string; name: string; isActive: boolean };

const zoneSpec: MasterSpec<Zone, ZoneDraft> = {
  id: "R-12",
  title: "배송 권역",
  subtitle: "운임표의 단위입니다",
  help: "tms/r-12",
  base: `${TMS}/zones`,
  blank: { code: "", name: "", isActive: true },
  filter: { label: "사용 중인 권역만", query: "active=true" },
  intro: (
    <p role="note" className="muted">
      <strong>권역을 먼저 만들어야</strong> 배송지와 운임표를 적을 수 있습니다.
      운임은 권역 × 톤수로 정합니다.
    </p>
  ),
  columns: [
    { key: "code", label: "코드" },
    { key: "name", label: "권역명" },
    used<Zone>(),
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
      label: "권역명",
      required: true,
      maxLength: 100,
    },
    { kind: "check", key: "isActive", label: "사용" },
  ],
  labels: {
    create: "권역 등록",
    caption: "배송 권역",
    emptyReason: "권역이 없습니다. 배송지를 적으려면 먼저 등록하세요.",
    editTitle: (row) => `${row.name} 수정`,
    deleted: (row) => `삭제했습니다. ${row.name}`,
    moduleOff: MODULE_OFF,
  },
};

export function DeliveryPoints() {
  const [tab, setTab] = useState<"point" | "zone">("point");
  const { data, reload } = useApiLists<[Zone[]]>(TMS, ["/zones?limit=200"]);
  const zones = data?.[0];

  const pointSpec: MasterSpec<DeliveryPoint, PointDraft> = {
    id: "R-12",
    title: "배송지",
    subtitle: "납품처와 공급처 주소입니다",
    help: "tms/r-12",
    base: `${TMS}/delivery-points`,
    blank: {
      code: "",
      partnerCode: "",
      name: "",
      address: "",
      zoneId: null,
      unloadNote: "",
      isActive: true,
    },
    filter: { label: "사용 중인 배송지만", query: "active=true" },
    intro: (
      <p role="note" className="muted">
        주소는 <strong>ERP 거래처의 스냅샷</strong>입니다 — 여기서 고쳐도 ERP는
        바뀌지 않습니다. 조달 운송의 상차지(공급처)도 같은 표에 적습니다.
      </p>
    ),
    columns: [
      { key: "code", label: "코드" },
      { key: "name", label: "배송지명" },
      { key: "partnerCode", label: "ERP 거래처" },
      { key: "address", label: "주소" },
      {
        key: "zoneId",
        label: "권역",
        render: (r) => nameOf(zones, r.zoneId),
      },
      {
        key: "unloadNote",
        label: "하차 조건",
        render: (r) => r.unloadNote ?? "—",
      },
      used<DeliveryPoint>(),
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
        label: "배송지명",
        required: true,
        maxLength: 200,
      },
      {
        kind: "text",
        key: "partnerCode",
        label: "ERP 거래처 코드",
        required: true,
        maxLength: 40,
        title: "ERP 거래처 코드를 그대로 적습니다(무결성은 강제하지 않습니다).",
      },
      {
        kind: "text",
        key: "address",
        label: "주소",
        required: true,
        maxLength: 300,
      },
      {
        kind: "text",
        key: "unloadNote",
        label: "하차 조건(선택)",
        maxLength: 300,
        title: "지게차 없음, 오후만 가능 같은 메모입니다.",
      },
      { kind: "check", key: "isActive", label: "사용" },
    ],
    extra: (draft, set, errors) => (
      <RefSelect
        label="권역"
        value={draft.zoneId}
        rows={zones}
        blank="고르세요"
        error={errors.zoneId}
        note="운임은 권역으로 정합니다."
        onChange={(zoneId) => set({ zoneId })}
      />
    ),
    labels: {
      create: "배송지 등록",
      caption: "배송지",
      emptyReason: "배송지가 없습니다. 권역을 먼저 만들고 등록하세요.",
      editTitle: (row) => `${row.name} 수정`,
      deleted: (row) => `삭제했습니다. ${row.name}`,
      moduleOff: MODULE_OFF,
    },
  };

  return (
    <>
      <div className="filter-bar" role="tablist" aria-label="배송지·권역">
        <button
          type="button"
          role="tab"
          aria-selected={tab === "point"}
          onClick={() => setTab("point")}
        >
          배송지
        </button>
        <button
          type="button"
          role="tab"
          aria-selected={tab === "zone"}
          onClick={() => setTab("zone")}
        >
          배송 권역
        </button>
      </div>
      {tab === "point" ? (
        <MasterScreen key="point" spec={pointSpec} />
      ) : (
        <MasterScreen key="zone" spec={{ ...zoneSpec, onSaved: reload }} />
      )}
    </>
  );
}
