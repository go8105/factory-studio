// E-37 부가세 신고 집계 (DSN-11 F63). 분기 세금계산서를 거래처별로 모은다. 신고 전송은 없다.
import { useState } from "react";
import {
  Badge,
  DataTable,
  EmptyState,
  ErrorNotice,
  Loading,
  PageTitle,
} from "../shared/components";
import { ModuleOff, moduleOff, today, useLists, useSend, won } from "./common";

type Line = {
  id: number;
  side: "SALES" | "PURCHASE";
  partnerCode: string;
  partnerName: string;
  businessNo: string;
  invoiceCount: number;
  supplyAmount: string;
  taxAmount: string;
};
type Return = {
  id: number;
  vatPeriod: string;
  version: number;
  status: "draft" | "confirmed" | "superseded";
  salesSupply: string;
  salesTax: string;
  purchaseSupply: string;
  purchaseTax: string;
  payableTax: string;
  confirmedAt: string | null;
  lines: Line[];
};
const STATUS: Record<string, string> = {
  draft: "작성 중",
  confirmed: "확정",
  superseded: "이전 버전",
};

// 오늘이 속한 분기부터 뒤로 넷.
function quarters(): string[] {
  const now = today();
  const year = Number(now.slice(0, 4));
  const quarter = Math.floor((Number(now.slice(5, 7)) - 1) / 3) + 1;
  return [0, 1, 2, 3].map((back) => {
    const index = year * 4 + quarter - 1 - back;
    return `${Math.floor(index / 4)}-Q${(index % 4) + 1}`;
  });
}

export function VatReturns() {
  const options = quarters();
  const [period, setPeriod] = useState(options[0]);
  const [picked, setPicked] = useState<number>();
  const { data, error, reload } = useLists<[Return[]]>(["/vat-returns"]);
  const { send, pending, error: saveError } = useSend(reload);
  const rows = data?.[0];
  if (moduleOff(error)) return <ModuleOff />;
  const selected = rows?.find((r) => r.id === picked) ?? rows?.[0];

  async function collect() {
    const made = await send<Return>("/vat-returns", "POST", {
      vatPeriod: period,
    });
    if (made) setPicked(made.id);
  }

  return (
    <div className="page-fill">
      <PageTitle
        id="E-37"
        title="부가세 신고 집계"
        help="erp/e-37"
        actions={
          <span className="row-actions">
            <label>
              분기
              <select
                value={period}
                onChange={(e) => setPeriod(e.target.value)}
              >
                {options.map((q) => (
                  <option key={q} value={q}>
                    {q}
                  </option>
                ))}
              </select>
            </label>
            <button
              type="button"
              disabled={pending}
              onClick={() => void collect()}
            >
              집계
            </button>
          </span>
        }
      />
      <p className="muted" role="note">
        그 분기에 발급한 매출 세금계산서와 수취한 매입 세금계산서를 거래처별로
        모읍니다. 취소한 것은 빼고, <strong>불일치는 받은 금액 그대로</strong>{" "}
        넣습니다. <strong>신고 전송은 없습니다</strong> — 집계까지입니다. 확정한
        집계는 고치지 않고, 다시 집계하면 새 버전입니다.
      </p>
      <ErrorNotice error={error} retry={reload} />
      <ErrorNotice error={saveError} />
      {!rows ? (
        <Loading />
      ) : !rows.length ? (
        <EmptyState
          reason="집계한 분기가 없습니다. 분기를 고르고 집계를 누르세요."
          action="집계"
          onAction={() => void collect()}
        />
      ) : (
        <div className="split-view fill">
          <section className="section-block fill">
            <DataTable
              rows={rows}
              columns={[
                {
                  key: "vatPeriod",
                  label: "분기",
                  render: (r) => (
                    <button
                      type="button"
                      className="link-button"
                      aria-pressed={r.id === selected?.id}
                      onClick={() => setPicked(r.id)}
                    >
                      {r.vatPeriod} · v{r.version}
                    </button>
                  ),
                },
                {
                  key: "status",
                  label: "상태",
                  render: (r) => (
                    <Badge
                      tone={r.status === "confirmed" ? "normal" : "warning"}
                    >
                      {STATUS[r.status]}
                    </Badge>
                  ),
                },
                {
                  key: "salesTax",
                  label: "매출세액",
                  render: (r) => won(r.salesTax),
                },
                {
                  key: "purchaseTax",
                  label: "매입세액",
                  render: (r) => won(r.purchaseTax),
                },
                {
                  key: "payableTax",
                  label: "납부(환급)세액",
                  render: (r) => won(r.payableTax),
                },
                {
                  key: "id",
                  label: "관리",
                  render: (r) =>
                    r.status === "draft" ? (
                      <button
                        type="button"
                        className="link-button"
                        disabled={pending}
                        onClick={() =>
                          void send(`/vat-returns/${r.id}/confirm`, "POST")
                        }
                      >
                        확정
                      </button>
                    ) : (
                      "—"
                    ),
                },
              ]}
              caption="부가세 신고 집계"
              offset={0}
              total={rows.length}
              limit={rows.length || 1}
              onPage={() => undefined}
            />
          </section>
          {selected && (
            <section className="section-block fill">
              <div className="section-heading">
                <h2>
                  {selected.vatPeriod} 거래처별 합계표 (v{selected.version})
                </h2>
                <strong>
                  매출 {won(selected.salesSupply)} / 매입{" "}
                  {won(selected.purchaseSupply)}
                </strong>
              </div>
              <DataTable
                rows={selected.lines}
                columns={[
                  {
                    key: "side",
                    label: "구분",
                    render: (r) => (r.side === "SALES" ? "매출" : "매입"),
                  },
                  {
                    key: "partnerCode",
                    label: "거래처",
                    render: (r) => `${r.partnerCode} ${r.partnerName}`,
                  },
                  {
                    key: "businessNo",
                    label: "사업자등록번호",
                    render: (r) =>
                      r.businessNo || <Badge tone="issue">없음</Badge>,
                  },
                  { key: "invoiceCount", label: "매수" },
                  {
                    key: "supplyAmount",
                    label: "공급가액",
                    render: (r) => won(r.supplyAmount),
                  },
                  {
                    key: "taxAmount",
                    label: "세액",
                    render: (r) => won(r.taxAmount),
                  },
                ]}
                caption="거래처별 합계표"
                offset={0}
                total={selected.lines.length}
                limit={selected.lines.length || 1}
                onPage={() => undefined}
                empty="이 분기에는 세금계산서가 없습니다."
              />
            </section>
          )}
        </div>
      )}
    </div>
  );
}
