// SC-10 공급처 품목 — 누가 얼마씩 대는가 (UI-03 S 패턴, DSN-26 F03).
// **100에 모자란 것은 막지 않는다** — 공급처를 한 곳씩 더해 가는 중일 수 있다. 넘는 것만
// 서버가 막고, 모자란 품목은 여기서 남은 비율을 알려 준다.
import { CODE_PATTERN, MasterScreen, type MasterSpec } from "../shared/master";
import {
  type Candidates,
  MODULE_OFF,
  options,
  type PartnerCandidate,
  SCM,
  type SupplierItem,
  useLists,
} from "./common";

type Draft = {
  itemCode: string;
  partnerCode: string;
  priority: string;
  sharePct: string;
  contractLeadTimeDays: string;
  validFrom: string;
};

/** 같은 품목·적용일끼리 묶어 합이 100에 못 미치는 것만 돌려준다. */
export function shortfalls(rows: SupplierItem[]) {
  const sums = new Map<string, number>();
  for (const r of rows) {
    const key = `${r.itemCode}|${r.validFrom}`;
    sums.set(key, (sums.get(key) ?? 0) + Number(r.sharePct));
  }
  return [...sums]
    .filter(([, total]) => total < 100)
    .map(([key, total]) => ({
      itemCode: key.split("|")[0],
      validFrom: key.split("|")[1],
      left: Math.round((100 - total) * 100) / 100,
    }));
}

export function SupplierItems() {
  const { data, reload } = useLists<
    [Candidates<PartnerCandidate>, SupplierItem[]]
  >(["/partner-candidates", "/supplier-items?limit=200"]);
  const partners = data?.[0];
  const missing = shortfalls(data?.[1] ?? []);
  // select는 빈 값일 때 첫 항목을 보여 주면서 상태는 빈 채로 둔다 — 보이는 것과 보내는 것이
  // 어긋난다. 그래서 고를 목록이 오면 첫 거래처를 기본값으로 둔다.
  const first = partners?.rows[0]?.partnerCode ?? "";

  const spec: MasterSpec<SupplierItem, Draft> = {
    id: "SC-10",
    title: "공급처 품목",
    subtitle: "품목마다 누가 얼마씩 대는지, 언제부터인지 정합니다",
    actions:
      missing.length > 0 ? (
        <p role="status" className="muted">
          {`100% 미달 ${missing.length}건: ${missing
            .slice(0, 3)
            .map((m) => `${m.itemCode} (${m.validFrom}) ${m.left}% 남음`)
            .join(" · ")}${missing.length > 3 ? " …" : ""}`}
        </p>
      ) : undefined,
    help: "scm/sc-10",
    base: `${SCM}/supplier-items`,
    onSaved: reload,
    blank: {
      itemCode: "",
      partnerCode: first,
      priority: "1",
      sharePct: "100",
      contractLeadTimeDays: "20",
      validFrom: new Date().toISOString().slice(0, 10),
    },
    intro: (
      <>
        <p role="note" className="muted">
          거래처는 <strong>ERP가 가집니다</strong>. 같은 품목·적용일의 할당 비율
          합은 100%를 넘을 수 없습니다. 적용일이 다르면 이력으로 남습니다.
        </p>
        {partners?.sourceOff && (
          <p role="note" className="muted">
            ERP를 꺼 두어 고를 목록이 없습니다 — 코드를 직접 적으면 그대로
            받습니다.
          </p>
        )}
      </>
    ),
    columns: [
      { key: "itemCode", label: "품목" },
      { key: "partnerCode", label: "공급처" },
      { key: "priority", label: "우선순위" },
      { key: "sharePct", label: "할당", render: (r) => `${r.sharePct}%` },
      { key: "contractLeadTimeDays", label: "계약 리드타임(일)" },
      { key: "validFrom", label: "적용일" },
    ],
    fields: [
      {
        kind: "text",
        key: "itemCode",
        label: "품목 코드",
        required: true,
        maxLength: 40,
        pattern: CODE_PATTERN,
        upper: true,
      },
      partners && !partners.sourceOff
        ? {
            kind: "select",
            key: "partnerCode",
            label: "공급처",
            // 빈 값일 때 첫 항목이 보이면 보는 것과 보내는 것이 어긋난다 — 빈 칸을 만들어 둔다.
            options: {
              "": "고르세요",
              ...options(
                partners,
                (r) => r.partnerCode,
                (r) => `${r.partnerCode} ${r.partnerName}`,
              ),
            },
            note: "ERP 매입처에서 고릅니다",
          }
        : {
            kind: "text",
            key: "partnerCode",
            label: "공급처 코드",
            required: true,
            maxLength: 40,
            pattern: CODE_PATTERN,
            upper: true,
          },
      {
        kind: "number",
        key: "priority",
        label: "우선순위",
        required: true,
        min: 1,
        max: 99,
        note: "1이 가장 먼저 쓰는 공급처입니다",
      },
      {
        kind: "text",
        key: "sharePct",
        label: "할당 비율(%)",
        required: true,
        maxLength: 6,
      },
      {
        kind: "number",
        key: "contractLeadTimeDays",
        label: "계약 리드타임(일)",
        required: true,
        min: 0,
        max: 365,
      },
      { kind: "date", key: "validFrom", label: "적용일", required: true },
    ],
    labels: {
      create: "공급처 등록",
      caption: "공급처 품목",
      emptyReason:
        "공급처가 없습니다. 계획 품목을 댈 거래처를 먼저 등록하세요.",
      editTitle: (row) => `${row.itemCode} · ${row.partnerCode} 수정`,
      deleted: (row) => `삭제했습니다. ${row.itemCode} · ${row.partnerCode}`,
      moduleOff: MODULE_OFF,
    },
  };

  return <MasterScreen spec={spec} />;
}
