// SC-09 계획 품목 — 예측·정책의 대상과 기준 (UI-03 S 패턴, DSN-26 F01·F02).
// **SCM은 품목을 만들지 않는다**(Q1). 코드·이름·단위는 MES 스냅샷이고, 단위가 어긋나면
// 서버가 막는다 — 수요·능력·재고를 같은 잣대로 더하려면 단위가 하나여야 한다.
import { CODE_PATTERN, MasterScreen, type MasterSpec } from "../shared/master";
import {
  type Candidates,
  type ItemCandidate,
  METHODS,
  MODULE_OFF,
  options,
  type PlanItem,
  SCM,
  useLists,
} from "./common";

type Draft = {
  itemCode: string;
  itemName: string;
  unit: string;
  isPlanned: boolean;
  methodPref: string;
  serviceLevel: string;
  leadTimeDays: string;
  moq: string;
  orderMultiple: string;
};

export function PlanItems() {
  const { data } = useLists<[Candidates<ItemCandidate>]>(["/item-candidates"]);
  const items = data?.[0];
  const picks = options(
    items,
    (r) => r.itemCode,
    (r) => `${r.itemCode} ${r.name} (${r.baseUnit})`,
  );
  // select는 빈 값일 때 첫 항목을 보여 주면서 상태는 빈 채로 둔다 — 보이는 것과 보내는 것이
  // 어긋난다. 그래서 고를 목록이 오면 첫 품목을 기본값으로 둔다.
  const first = items?.rows[0];

  const spec: MasterSpec<PlanItem, Draft> = {
    id: "SC-09",
    title: "계획 품목",
    subtitle: "무엇을 예측하고 어떤 기준으로 재고를 둘지 정합니다",
    help: "scm/sc-09",
    base: `${SCM}/plan-items`,
    blank: {
      itemCode: first?.itemCode ?? "",
      itemName: first?.name ?? "",
      unit: first?.baseUnit ?? "",
      isPlanned: true,
      methodPref: "AUTO",
      serviceLevel: "0.95",
      leadTimeDays: "30",
      moq: "",
      orderMultiple: "",
    },
    filter: { label: "계획 대상만", query: "planned=true" },
    intro: (
      <>
        <p role="note" className="muted">
          품목은 <strong>MES가 가집니다</strong>. 여기서는 계획 대상으로 고르고
          예측 방법·서비스 수준·조달 리드타임만 정합니다.
        </p>
        <p role="note" className="muted">
          {items?.sourceOff
            ? "MES를 꺼 두어 고를 목록이 없습니다 — 코드를 직접 적으면 그대로 받습니다."
            : "단위는 MES 기준 단위와 같아야 합니다. 품목을 바꾸면 이름·단위도 함께 고치세요."}
        </p>
      </>
    ),
    columns: [
      { key: "itemCode", label: "품목" },
      { key: "itemName", label: "이름" },
      { key: "unit", label: "단위" },
      {
        key: "methodPref",
        label: "예측 방법",
        render: (r) => METHODS[r.methodPref] ?? r.methodPref,
      },
      {
        key: "serviceLevel",
        label: "서비스 수준",
        render: (r) => `${(Number(r.serviceLevel) * 100).toFixed(1)}%`,
      },
      { key: "leadTimeDays", label: "리드타임(일)" },
      { key: "moq", label: "최소 주문", render: (r) => r.moq ?? "—" },
      {
        key: "isPlanned",
        label: "계획",
        render: (r) => (r.isPlanned ? "대상" : "제외"),
      },
    ],
    fields: [
      items && !items.sourceOff
        ? {
            kind: "select",
            key: "itemCode",
            label: "품목",
            // 빈 값일 때 첫 항목이 보이면 보는 것과 보내는 것이 어긋난다 — 빈 칸을 만들어 둔다.
            options: { "": "고르세요", ...picks },
            note: "MES 품목에서 고릅니다",
          }
        : {
            kind: "text",
            key: "itemCode",
            label: "품목 코드",
            required: true,
            maxLength: 40,
            pattern: CODE_PATTERN,
            upper: true,
          },
      {
        kind: "text",
        key: "itemName",
        label: "이름",
        required: true,
        maxLength: 200,
      },
      {
        kind: "text",
        key: "unit",
        label: "단위",
        required: true,
        maxLength: 10,
      },
      {
        kind: "select",
        key: "methodPref",
        label: "예측 방법",
        options: METHODS,
        note: "자동 추천은 최근 6개월 오차가 가장 작은 방법을 씁니다",
      },
      {
        kind: "text",
        key: "serviceLevel",
        label: "서비스 수준(0.8~0.995)",
        required: true,
        maxLength: 5,
      },
      {
        kind: "number",
        key: "leadTimeDays",
        label: "조달 리드타임(일)",
        required: true,
        min: 0,
        max: 365,
      },
      { kind: "text", key: "moq", label: "최소 주문량(선택)", maxLength: 18 },
      {
        kind: "text",
        key: "orderMultiple",
        label: "주문 단위(선택)",
        maxLength: 18,
      },
    ],
    labels: {
      create: "계획 품목 등록",
      caption: "계획 품목",
      emptyReason: "계획 품목이 없습니다. 예측할 품목을 먼저 고르세요.",
      editTitle: (row) => `${row.itemCode} 수정`,
      deleted: (row) => `삭제했습니다. ${row.itemCode}`,
      moduleOff: MODULE_OFF,
    },
  };

  return <MasterScreen spec={spec} />;
}
