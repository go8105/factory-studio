// T-20 단말·작업자 관리 (DSN-22 F01·F02, S 패턴). 두 기준정보를 한 화면에 둔다.
import { Badge, type Column } from "../shared/components";
import { CODE_PATTERN, MasterScreen, type MasterSpec } from "../shared/master";
import {
  KIND_LABEL,
  MODE_LABEL,
  type Operator,
  POP,
  ROLE_LABEL,
  type Terminal,
} from "./common";

type TerminalDraft = {
  code: string;
  name: string;
  kind: Terminal["kind"];
  mode: Terminal["mode"];
  locationCode: string;
  isActive: boolean;
};
type OperatorDraft = {
  code: string;
  name: string;
  role: Operator["role"];
  // 비워 두면 **빈 글자가 아니라 null**을 보낸다 — 서버는 선택 칸에 빈 글자를 받지 않는다.
  hrEmployeeCode: string | null;
  isActive: boolean;
};

const using = (active: boolean) => (
  <Badge tone={active ? "normal" : "warning"}>
    {active ? "사용" : "사용 안 함"}
  </Badge>
);

const terminalColumns: Column<Terminal>[] = [
  { key: "code", label: "단말 코드" },
  { key: "name", label: "이름" },
  { key: "kind", label: "종류", render: (r) => KIND_LABEL[r.kind] },
  { key: "mode", label: "화면", render: (r) => MODE_LABEL[r.mode] },
  { key: "locationCode", label: "설치 위치" },
  { key: "isActive", label: "사용", render: (r) => using(r.isActive) },
];

const operatorColumns: Column<Operator>[] = [
  { key: "code", label: "작업자 바코드" },
  { key: "name", label: "이름" },
  { key: "role", label: "역할", render: (r) => ROLE_LABEL[r.role] },
  {
    key: "hrEmployeeCode",
    label: "HR 사원 코드",
    render: (r) => r.hrEmployeeCode ?? <span className="muted">—</span>,
  },
  { key: "isActive", label: "사용", render: (r) => using(r.isActive) },
];

const terminalSpec: MasterSpec<Terminal, TerminalDraft> = {
  id: "T-20",
  title: "단말",
  subtitle: "현장에 걸린 키오스크·태블릿·핸디입니다",
  help: "pop/t-20",
  base: `${POP}/terminals`,
  blank: {
    code: "",
    name: "",
    kind: "KIOSK",
    mode: "PRODUCTION",
    locationCode: "",
    isActive: true,
  },
  intro: (
    <p role="note" className="muted">
      <strong>화면이 생산이면 생산 작업자만, 창고면 창고 작업자만</strong> 설 수
      있습니다. 설치 위치는 MES 공정 코드나 WMS 위치 코드를 적어 두는{" "}
      <strong>글자</strong>입니다 — 그 솔루션과 묶어 두지 않으므로 코드가
      바뀌어도 단말은 그대로 남습니다.
    </p>
  ),
  columns: terminalColumns,
  fields: [
    {
      kind: "text",
      key: "code",
      label: "단말 코드",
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
      maxLength: 100,
    },
    { kind: "select", key: "kind", label: "종류", options: KIND_LABEL },
    {
      kind: "select",
      key: "mode",
      label: "화면",
      options: MODE_LABEL,
      note: "생산 단말은 공정 스캔, 창고 단말은 입출고 스캔을 보여 줍니다.",
    },
    {
      kind: "text",
      key: "locationCode",
      label: "설치 위치",
      required: true,
      maxLength: 40,
      upper: true,
    },
    { kind: "check", key: "isActive", label: "사용" },
  ],
  labels: {
    create: "단말 등록",
    caption: "단말",
    emptyReason:
      "등록한 단말이 없습니다. 단말이 있어야 작업자가 설 수 있습니다.",
    editTitle: (r) => `${r.code} 수정`,
    deleted: (r) => `단말 ${r.code}을 지웠습니다.`,
    moduleOff: "POP를 사용하지 않도록 설정했습니다.",
  },
};

const operatorSpec: MasterSpec<Operator, OperatorDraft> = {
  id: "T-20",
  title: "현장 작업자",
  subtitle: "코드가 곧 작업자 바코드입니다",
  help: "pop/t-20",
  base: `${POP}/operators`,
  blank: {
    code: "",
    name: "",
    role: "PRODUCTION",
    hrEmployeeCode: null,
    isActive: true,
  },
  intro: (
    <p role="note" className="muted">
      <strong>POP는 작업자를 자기 것으로 가집니다.</strong> MES 작업자와 코드가
      같아도 다른 행입니다 — 솔루션마다 마스터를 따로 두고, 가져갈 때 코드로
      잇습니다. HR 사원 코드는 적어 두기만 하고 묶지 않습니다.
    </p>
  ),
  columns: operatorColumns,
  fields: [
    {
      kind: "text",
      key: "code",
      label: "작업자 바코드",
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
      maxLength: 100,
    },
    {
      kind: "select",
      key: "role",
      label: "역할",
      options: ROLE_LABEL,
      note: "생산·창고를 고르면 어느 단말에나 설 수 있습니다.",
    },
    {
      kind: "text",
      key: "hrEmployeeCode",
      label: "HR 사원 코드 (선택)",
      maxLength: 30,
      upper: true,
    },
    { kind: "check", key: "isActive", label: "사용" },
  ],
  labels: {
    create: "작업자 등록",
    caption: "현장 작업자",
    emptyReason: "등록한 작업자가 없습니다. 바코드를 찍으려면 먼저 등록하세요.",
    editTitle: (r) => `${r.code} 수정`,
    deleted: (r) => `작업자 ${r.code}을 지웠습니다.`,
    moduleOff: "POP를 사용하지 않도록 설정했습니다.",
  },
};

export function Terminals() {
  return (
    <div className="page-fill">
      <MasterScreen spec={terminalSpec} />
      <MasterScreen spec={operatorSpec} />
    </div>
  );
}
