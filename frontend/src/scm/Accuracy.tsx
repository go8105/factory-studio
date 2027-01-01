// SC-05 예측 정확도 — 확정 예측과 실적을 맞대 본다 (DSN-26 F15).
// 한 달을 겨눈 확정 예측은 여럿일 수 있다(기준 월이 다른 실행들). **그 달 직전에 세운 것**으로
// 잰다 — 실제로 그 달을 맞히려던 마지막 예측이기 때문이다.
// 맞대 볼 것이 없으면 0%가 아니라 '없음'이다.
import { useState } from "react";
import {
  DataTable,
  EmptyState,
  ErrorNotice,
  Field,
  Loading,
  PageTitle,
  ScreenIntro,
  StatTile,
  type Column,
} from "../shared/components";
import {
  type Accuracy as Result,
  type AccuracyRow,
  METHODS,
  MODULE_OFF,
  lastMonth,
  moduleOff,
  qty,
  useLists,
} from "./common";

const yearAgo = () => {
  const now = new Date();
  now.setMonth(now.getMonth() - 12);
  return now.toISOString().slice(0, 7);
};

export function Accuracy() {
  const [from, setFrom] = useState(yearAgo());
  const [to, setTo] = useState(lastMonth());
  const { data, error, reload } = useLists<[Result]>([
    `/accuracy?month_from=${from}&month_to=${to}`,
  ]);
  const found = data?.[0];

  if (moduleOff(error))
    return (
      <EmptyState reason={MODULE_OFF} to="/workspace" action="내 공간으로" />
    );

  const columns: Column<AccuracyRow & { id: string }>[] = [
    { key: "month", label: "월" },
    { key: "itemCode", label: "품목" },
    { key: "actual", label: "실적", render: (r) => qty(r.actual) },
    {
      key: "forecast",
      label: "확정 예측",
      render: (r) => (r.forecast === null ? "없음" : qty(r.forecast)),
    },
    {
      key: "baseMonth",
      label: "기준 월",
      render: (r) => r.baseMonth ?? "—",
    },
    {
      key: "method",
      label: "방법",
      render: (r) => (r.method ? (METHODS[r.method] ?? r.method) : "—"),
    },
    {
      key: "ape",
      label: "오차",
      render: (r) => (r.ape === null ? "없음" : `${r.ape}%`),
    },
  ];

  return (
    <div className="page">
      <PageTitle
        id="SC-05"
        title="예측 정확도"
        subtitle="확정 예측이 실적을 얼마나 맞혔는가"
        help="scm/sc-05"
      />
      <ScreenIntro>
        <p role="note" className="muted">
          한 달을 겨눈 확정 예측은 여럿일 수 있습니다(기준 월이 다른 실행들).
          여기서는 <strong>그 달 직전에 세운 것</strong>으로 잽니다 — 실제로 그
          달을 맞히려던 마지막 예측입니다.
        </p>
        <p role="note" className="muted">
          실적이 0인 달은 빼고 셉니다 — 비율 오차로 말할 수 없습니다.{" "}
          <strong>맞대 볼 것이 없으면 0%가 아니라 '없음'</strong>입니다.
        </p>
      </ScreenIntro>

      <form className="inline-form" aria-label="기간">
        <Field
          label="시작 월 (YYYY-MM)"
          value={from}
          maxLength={7}
          pattern="[0-9]{4}-[0-9]{2}"
          onChange={(e) => setFrom(e.target.value)}
        />
        <Field
          label="끝 월 (YYYY-MM)"
          value={to}
          maxLength={7}
          pattern="[0-9]{4}-[0-9]{2}"
          onChange={(e) => setTo(e.target.value)}
        />
      </form>

      <ErrorNotice error={error} retry={reload} />
      {!found ? (
        !error && <Loading />
      ) : (
        <>
          <div className="stat-row">
            <StatTile
              label="MAPE"
              value={
                found.summary.mape === null ? "없음" : `${found.summary.mape}%`
              }
              note={
                found.summary.mape === null
                  ? "맞대 볼 실적이 없습니다"
                  : `${found.summary.measured}건으로 쟀습니다`
              }
            />
            <StatTile
              label="편향"
              value={
                found.summary.bias === null ? "없음" : qty(found.summary.bias)
              }
              note="양수면 늘 많게 봤다는 뜻입니다"
            />
            <StatTile
              label="방법별"
              value={
                Object.keys(found.summary.byMethod).length === 0
                  ? "없음"
                  : Object.entries(found.summary.byMethod)
                      .map(([m, v]) => `${METHODS[m] ?? m} ${v}%`)
                      .join(" · ")
              }
              note="어느 방법이 잘 맞았는지 봅니다"
            />
          </div>

          <DataTable
            rows={found.rows.map((row) => ({
              ...row,
              id: `${row.itemCode}:${row.month}`,
            }))}
            columns={columns}
            caption="예측 정확도"
            offset={0}
            total={found.rows.length}
            limit={found.rows.length || 1}
            onPage={() => undefined}
            empty={
              <EmptyState
                reason="그 기간에 실적이 없습니다."
                action="수요 이력으로"
                to="/scm/demand-history"
              />
            }
          />
        </>
      )}
    </div>
  );
}
