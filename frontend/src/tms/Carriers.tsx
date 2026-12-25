// R-11 운송사 — 용차를 맡기는 업체 (UI-03 S 패턴, DSN-23 F02·Q2).
// ERP 거래처 코드는 스냅샷이다. 이어 두면 월 정산서가 ERP 직접 매입으로 간다(Q5).
import { Badge, type Column } from "../shared/components";
import { CODE_PATTERN, MasterScreen, type MasterSpec } from "../shared/master";
import { MODULE_OFF, TMS, type Carrier } from "./common";

type Draft = {
  code: string;
  name: string;
  erpPartnerCode: string;
  phone: string;
  isActive: boolean;
};

export const used = <T extends { isActive: boolean }>(): Column<T> => ({
  key: "isActive",
  label: "사용",
  render: (r) => (
    <Badge tone={r.isActive ? "normal" : "warning"}>
      {r.isActive ? "사용" : "사용 안 함"}
    </Badge>
  ),
});

const spec: MasterSpec<Carrier, Draft> = {
  id: "R-11",
  title: "운송사",
  subtitle: "용차를 맡기는 운송 업체입니다",
  help: "tms/r-11",
  base: `${TMS}/carriers`,
  blank: { code: "", name: "", erpPartnerCode: "", phone: "", isActive: true },
  filter: { label: "사용 중인 운송사만", query: "active=true" },
  intro: (
    <p role="note" className="muted">
      <strong>자차만 쓴다면 등록하지 않아도 됩니다.</strong> 용차 차량과 소속
      기사를 적으려면 운송사가 먼저 있어야 합니다.
    </p>
  ),
  columns: [
    { key: "code", label: "코드" },
    { key: "name", label: "운송사명" },
    {
      key: "erpPartnerCode",
      label: "ERP 거래처",
      render: (r) => r.erpPartnerCode ?? "—",
    },
    { key: "phone", label: "연락처", render: (r) => r.phone ?? "—" },
    used<Carrier>(),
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
      label: "운송사명",
      required: true,
      maxLength: 200,
    },
    {
      kind: "text",
      key: "erpPartnerCode",
      label: "ERP 거래처 코드(선택)",
      maxLength: 40,
      title: "정산을 ERP 매입으로 넘기고 싶을 때만 적습니다.",
    },
    { kind: "text", key: "phone", label: "연락처(선택)", maxLength: 30 },
    { kind: "check", key: "isActive", label: "사용" },
  ],
  labels: {
    create: "운송사 등록",
    caption: "운송사",
    emptyReason: "운송사가 없습니다. 자차만 쓴다면 없어도 됩니다.",
    editTitle: (row) => `${row.name} 수정`,
    deleted: (row) => `삭제했습니다. ${row.name}`,
    moduleOff: MODULE_OFF,
  },
};

export function Carriers() {
  return <MasterScreen spec={spec} />;
}
