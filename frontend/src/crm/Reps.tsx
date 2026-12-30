// CR-10 영업 담당자 — CRM 자체 담당자 (UI-03 S 패턴, DSN-25 F06).
// ERP 담당자·HR 사원 코드는 **스냅샷**이다. 업무 스키마 간 FK가 아니라 코드 문자열이라
// 그쪽에서 사람이 바뀌어도 여기는 따라가지 않는다.
import { CODE_PATTERN, MasterScreen, type MasterSpec } from "../shared/master";
import { CRM, MODULE_OFF, type SalesRep } from "./common";

type Draft = {
  code: string;
  name: string;
  erpEmployeeCode: string;
  hrEmployeeCode: string;
  isActive: boolean;
};

export function Reps() {
  const spec: MasterSpec<SalesRep, Draft> = {
    id: "CR-10",
    title: "영업 담당자",
    subtitle: "고객사·기회·활동의 주인을 정합니다",
    help: "crm/cr-10",
    base: `${CRM}/sales-reps`,
    blank: {
      code: "",
      name: "",
      erpEmployeeCode: "",
      hrEmployeeCode: "",
      isActive: true,
    },
    filter: { label: "사용 중만", query: "active=true" },
    intro: (
      <p role="note" className="muted">
        <strong>HR 사원 코드</strong>를 적으면 EIP 개인 화면이 그 사람의 남은
        영업 할 일을 보여 줍니다. 코드 문자열일 뿐이라 HR에서 사람이 바뀌어도
        여기는 따라가지 않습니다. 고객사·기회가 걸린 담당자는 지울 수 없으니
        사용 안 함으로 바꾸세요.
      </p>
    ),
    columns: [
      { key: "code", label: "코드" },
      { key: "name", label: "이름" },
      {
        key: "erpEmployeeCode",
        label: "ERP 담당자",
        render: (r) => r.erpEmployeeCode ?? "—",
      },
      {
        key: "hrEmployeeCode",
        label: "HR 사원",
        render: (r) => r.hrEmployeeCode ?? "—",
      },
      {
        key: "isActive",
        label: "사용",
        render: (r) => (r.isActive ? "사용" : "사용 안 함"),
      },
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
      {
        kind: "text",
        key: "erpEmployeeCode",
        label: "ERP 담당자 코드(선택)",
        maxLength: 30,
      },
      {
        kind: "text",
        key: "hrEmployeeCode",
        label: "HR 사원 코드(선택)",
        maxLength: 30,
      },
      { kind: "check", key: "isActive", label: "사용 여부" },
    ],
    labels: {
      create: "담당자 등록",
      caption: "영업 담당자",
      emptyReason: "담당자가 없습니다. 고객사를 맡길 사람을 먼저 등록하세요.",
      editTitle: (row) => `${row.name} 수정`,
      deleted: (row) => `삭제했습니다. ${row.name}`,
      moduleOff: MODULE_OFF,
    },
  };

  return <MasterScreen spec={spec} />;
}
