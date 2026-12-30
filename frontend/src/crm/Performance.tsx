// CR-09 영업 실적·예측 — 담당자별 실적 · 월별 예측 · 단계별 체류 (DSN-25 F16·F52·F53).
// **전환율은 닫힌 기회끼리 센다** — 아직 진행 중인 기회는 분모에 넣지 않는다.
// 닫힌 기회가 없으면 0%가 아니라 '없음'이다.
import {
  DataTable,
  EmptyState,
  ErrorNotice,
  Loading,
  PageTitle,
  type Column,
} from "../shared/components";
import {
  MODULE_OFF,
  STAGE_LABEL,
  moduleOff,
  useLists,
  won,
  type Stage,
} from "./common";

type Rep = {
  id: number;
  code: string;
  name: string;
  openCount: number;
  openAmount: string;
  weighted: string;
  wonCount: number;
  wonAmount: string;
  lostCount: number;
  /** 닫힌 기회가 없으면 null — 0%가 아니다. */
  winRate: number | null;
};
type Forecast = {
  month: string;
  openCount: number;
  openAmount: string;
  weighted: string;
  wonAmount: string;
};
type StageRow = {
  count: number;
  amount: string;
  avgDays: number;
  staleCount: number;
};
type Performance = {
  months: string[];
  reps: Rep[];
  forecast: Forecast[];
  byStage: Record<string, StageRow>;
  staleDays: number;
};
const OPEN: Stage[] = [
  "DISCOVERY",
  "QUALIFY",
  "PROPOSAL",
  "QUOTE",
  "NEGOTIATION",
];

export function Performance() {
  const { data, error, reload } = useLists<[Performance]>(["/performance"]);
  const found = data?.[0];

  if (moduleOff(error))
    return (
      <EmptyState reason={MODULE_OFF} to="/workspace" action="내 공간으로" />
    );

  const repColumns: Column<Rep>[] = [
    { key: "code", label: "코드" },
    { key: "name", label: "담당자" },
    { key: "openCount", label: "열린 기회", render: (r) => `${r.openCount}건` },
    {
      key: "openAmount",
      label: "파이프라인",
      render: (r) => won(r.openAmount),
    },
    { key: "weighted", label: "예측", render: (r) => won(r.weighted) },
    { key: "wonCount", label: "수주", render: (r) => `${r.wonCount}건` },
    { key: "wonAmount", label: "수주 금액", render: (r) => won(r.wonAmount) },
    { key: "lostCount", label: "실주", render: (r) => `${r.lostCount}건` },
    {
      key: "winRate",
      label: "전환율",
      render: (r) =>
        r.winRate === null ? "없음 (닫힌 기회 없음)" : `${r.winRate}%`,
    },
  ];
  const forecastColumns: Column<Forecast & { id: string }>[] = [
    { key: "month", label: "예상 마감월" },
    { key: "openCount", label: "열린 기회", render: (r) => `${r.openCount}건` },
    { key: "openAmount", label: "금액", render: (r) => won(r.openAmount) },
    { key: "weighted", label: "예측", render: (r) => won(r.weighted) },
    { key: "wonAmount", label: "수주", render: (r) => won(r.wonAmount) },
  ];

  return (
    <div className="page">
      <PageTitle
        id="CR-09"
        title="영업 실적·예측"
        subtitle="담당자별 실적과 월별 예측"
        help="crm/cr-09"
      />
      <p className="muted">
        <strong>볼 때마다 다시 셉니다</strong> — 저장하는 숫자가 없습니다.
        예측은 Σ(금액 × 확률)이고 <strong>기회별로 조정한 확률</strong>을
        씁니다. <strong>전환율은 닫힌 기회끼리</strong> 셉니다 — 진행 중인
        기회는 분모에 넣지 않습니다.
      </p>
      <ErrorNotice error={error} retry={reload} />
      {!found ? (
        !error && <Loading />
      ) : (
        <>
          <section className="section-block" aria-label="담당자별 실적">
            <div className="section-heading">
              <h2>담당자별 실적</h2>
            </div>
            <DataTable
              rows={found.reps}
              columns={repColumns}
              caption="담당자별 실적"
              offset={0}
              total={found.reps.length}
              limit={found.reps.length || 1}
              onPage={() => undefined}
              empty={<p className="muted">영업 담당자가 없습니다.</p>}
            />
          </section>

          <section className="section-block" aria-label="월별 예측">
            <div className="section-heading">
              <h2>월별 예측 {found.months.length}개월</h2>
            </div>
            <DataTable
              rows={found.forecast.map((f) => ({ ...f, id: f.month }))}
              columns={forecastColumns}
              caption="월별 예측"
              offset={0}
              total={found.forecast.length}
              limit={found.forecast.length || 1}
              onPage={() => undefined}
              empty={<p className="muted">예측할 기회가 없습니다.</p>}
            />
          </section>

          <section className="section-block" aria-label="단계별 체류">
            <div className="section-heading">
              <h2>단계별 체류</h2>
            </div>
            <p className="muted">
              <strong>{found.staleDays}일</strong> 넘게 같은 단계에 머문 기회를
              정체로 셉니다. 체류 일수는 <strong>마지막 단계 이동</strong>부터
              셉니다 — 기회를 만든 날이 아닙니다.
            </p>
            <table className="data-table">
              <caption className="sr-only">단계별 체류</caption>
              <thead>
                <tr>
                  <th scope="col">단계</th>
                  <th scope="col">기회</th>
                  <th scope="col">금액</th>
                  <th scope="col">평균 체류</th>
                  <th scope="col">정체</th>
                </tr>
              </thead>
              <tbody>
                {OPEN.map((stage) => {
                  const row = found.byStage[stage];
                  return (
                    <tr key={stage}>
                      <th scope="row">{STAGE_LABEL[stage]}</th>
                      <td>{row ? `${row.count}건` : "0건"}</td>
                      <td>{won(row?.amount ?? "0")}</td>
                      <td>{row ? `${row.avgDays}일` : "—"}</td>
                      <td>{row?.staleCount ? `${row.staleCount}건` : "—"}</td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </section>
        </>
      )}
    </div>
  );
}
