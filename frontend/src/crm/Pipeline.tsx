// CR-05 파이프라인 — 단계 칸반 (DSN-25 F12·F53).
// **열린 다섯 단계만** 세운다. 수주·실주는 닫힌 것이라 칸반에 없다.
// 한 단계에 30일 넘게 머문 기회를 정체로 표시한다 — 아무것도 저장하지 않고 볼 때마다 센다.
import { useState } from "react";
import {
  Badge,
  EmptyState,
  ErrorNotice,
  Loading,
  PageTitle,
} from "../shared/components";
import {
  MODULE_OFF,
  STAGE_LABEL,
  moduleOff,
  useLists,
  won,
  type Pipeline as PipelineData,
} from "./common";

export function Pipeline() {
  const [month, setMonth] = useState("");
  const { data, error, reload } = useLists<[PipelineData]>([
    `/pipeline${month ? `?month=${month}` : ""}`,
  ]);
  const found = data?.[0];

  if (moduleOff(error))
    return (
      <EmptyState reason={MODULE_OFF} to="/workspace" action="내 공간으로" />
    );

  const total = (found?.stages ?? []).reduce(
    (sum, stage) =>
      sum + stage.rows.reduce((inner, row) => inner + Number(row.amount), 0),
    0,
  );
  const weighted = (found?.stages ?? []).reduce(
    (sum, stage) =>
      sum +
      stage.rows.reduce(
        (inner, row) => inner + (Number(row.amount) * row.probability) / 100,
        0,
      ),
    0,
  );
  const stale = (found?.stages ?? []).reduce(
    (sum, stage) => sum + stage.rows.filter((row) => row.stale).length,
    0,
  );

  return (
    <div className="page">
      <PageTitle
        id="CR-05"
        title="파이프라인"
        subtitle="열린 기회를 단계별로 세워 놓고 정체를 봅니다"
        help="crm/cr-05"
      />
      <p className="muted">
        <strong>열린 다섯 단계만</strong> 나옵니다 — 수주·실주는 닫힌 것이라
        여기 없습니다. 한 단계에 <strong>{found?.staleDays ?? 30}일</strong>{" "}
        넘게 머문 기회는 정체로 표시합니다. 예측은 Σ(금액 × 확률)이고, 확률은
        기회에 저장된 값입니다.
      </p>
      <div className="filter-bar">
        <div className="field">
          <label htmlFor="pipeline-month">예상 마감월(선택)</label>
          <input
            id="pipeline-month"
            type="month"
            value={month}
            onChange={(e) => setMonth(e.target.value)}
          />
          <small>비우면 모든 열린 기회를 봅니다.</small>
        </div>
      </div>
      <ErrorNotice error={error} retry={reload} />
      {!found ? (
        !error && <Loading />
      ) : (
        <>
          <p className="muted">
            열린 금액 <strong>{won(String(total))}</strong> · 예측{" "}
            <strong>{won(String(Math.round(weighted)))}</strong>
            {stale > 0 && (
              <>
                {" "}
                · 정체 <strong>{stale}건</strong>
              </>
            )}
          </p>
          <div className="kanban">
            {found.stages.map((stage) => (
              <section
                key={stage.stage}
                className="kanban-column"
                aria-label={STAGE_LABEL[stage.stage]}
              >
                <div className="section-heading">
                  <h2>
                    {STAGE_LABEL[stage.stage]} ({stage.probability}%)
                  </h2>
                  <span>{stage.rows.length}건</span>
                </div>
                {stage.rows.length === 0 ? (
                  <p className="muted">없음</p>
                ) : (
                  <ul>
                    {stage.rows.map((row) => (
                      <li key={row.oppNo}>
                        <strong>{row.title}</strong>
                        <br />
                        {row.accountName} · {won(row.amount)}
                        <br />
                        마감 {row.expectedCloseOn}
                        {row.stale && (
                          <>
                            {" "}
                            <Badge tone="issue">{row.stageDays}일 정체</Badge>
                          </>
                        )}
                      </li>
                    ))}
                  </ul>
                )}
              </section>
            ))}
          </div>
        </>
      )}
    </div>
  );
}
