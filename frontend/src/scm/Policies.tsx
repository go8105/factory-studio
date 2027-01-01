// SC-07 재고 정책 — 안전재고·재주문점 산정 (DSN-26 F31·F32, Q5).
// 품목마다 제안은 하나다. WMS가 가져가 안전재고에 반영한다 — SCM이 WMS 값을 고치지 않는다.
import { useState } from "react";
import {
  Badge,
  DataTable,
  EmptyState,
  ErrorNotice,
  Field,
  Loading,
  PageTitle,
  ScreenIntro,
  type Column,
} from "../shared/components";
import {
  MODULE_OFF,
  type Policy,
  type PolicyResult,
  fieldErrors,
  lastMonth,
  moduleOff,
  qty,
  useLists,
  useSend,
} from "./common";

export function Policies() {
  const [month, setMonth] = useState(lastMonth());
  const [status, setStatus] = useState("proposed");
  const [made, setMade] = useState<PolicyResult>();

  const { data, error, reload } = useLists<[Policy[]]>([
    `/inventory-policies?status=${status}`,
  ]);
  const { send, pending, error: saveError } = useSend(() => reload());
  const errors = fieldErrors(saveError);
  const rows = data?.[0];

  if (moduleOff(error))
    return (
      <EmptyState reason={MODULE_OFF} to="/workspace" action="내 공간으로" />
    );

  const columns: Column<Policy>[] = [
    { key: "itemCode", label: "품목" },
    { key: "calcMonth", label: "산정 월" },
    {
      key: "avgMonthlyDemand",
      label: "월평균 수요",
      render: (r) => qty(r.avgMonthlyDemand),
    },
    { key: "demandStd", label: "표준편차", render: (r) => qty(r.demandStd) },
    {
      key: "leadTimeDays",
      label: "리드타임",
      render: (r) => `${r.leadTimeDays}일`,
    },
    {
      key: "serviceLevel",
      label: "서비스 수준",
      render: (r) => `${(Number(r.serviceLevel) * 100).toFixed(1)}%`,
    },
    { key: "zValue", label: "z" },
    {
      key: "safetyStock",
      label: "안전재고",
      render: (r) => <strong>{qty(r.safetyStock)}</strong>,
    },
    {
      key: "reorderPoint",
      label: "재주문점",
      render: (r) => qty(r.reorderPoint),
    },
    {
      key: "status",
      label: "상태",
      render: (r) =>
        r.status === "proposed" ? (
          <Badge tone="normal">제안</Badge>
        ) : (
          <Badge tone="issue">물러남</Badge>
        ),
    },
  ];

  return (
    <div className="page">
      <PageTitle
        id="SC-07"
        title="재고 정책"
        subtitle="수요 변동에서 안전재고와 재주문점을 냅니다"
        help="scm/sc-07"
      />
      <ScreenIntro>
        <p role="note" className="muted">
          안전재고 = z × 월 수요 표준편차 × √(리드타임 ÷ 30), 재주문점 = 월평균
          수요 × 리드타임 ÷ 30 + 안전재고입니다. z는 계획 품목의 서비스 수준에서
          옵니다.
        </p>
        <p role="note" className="muted">
          <strong>이력이 두 달이 안 되는 품목은 건너뜁니다.</strong> 변동을
          모르면 안전재고가 0이 되는데, 0은 "변동이 없다"는 거짓말입니다.
          품목마다 제안은 하나이고, 다시 산정하면 옛 제안은 물러납니다 — WMS가
          가져가 안전재고에 반영합니다.
        </p>
      </ScreenIntro>

      <form
        className="inline-form"
        aria-label="정책 산정"
        onSubmit={(event) => {
          event.preventDefault();
          if (pending) return;
          void send<PolicyResult>("/inventory-policies/calculate", "POST", {
            month,
          }).then((done) => {
            if (done) setMade(done);
          });
        }}
      >
        <Field
          label="산정 월 (YYYY-MM)"
          value={month}
          required
          maxLength={7}
          pattern="[0-9]{4}-[0-9]{2}"
          error={errors.month}
          onChange={(e) => setMonth(e.target.value)}
        />
        <button type="submit" disabled={pending} aria-busy={pending}>
          산정
        </button>
        <label>
          상태
          <select value={status} onChange={(e) => setStatus(e.target.value)}>
            <option value="proposed">제안</option>
            <option value="superseded">물러남</option>
          </select>
        </label>
      </form>

      {made && (
        <p role="status" className="muted">
          {`${made.month} — 제안 ${made.proposed}건` +
            (made.skipped.length
              ? ` · 이력이 모자라 건너뛴 품목: ${made.skipped.join(", ")}`
              : "")}
        </p>
      )}

      <ErrorNotice error={Object.keys(errors).length ? undefined : saveError} />
      <ErrorNotice error={error} retry={reload} />
      {!rows ? (
        !error && <Loading />
      ) : (
        <DataTable
          rows={rows}
          columns={columns}
          caption="재고 정책"
          offset={0}
          total={rows.length}
          limit={rows.length || 1}
          onPage={() => undefined}
          empty={
            <EmptyState
              reason="아직 산정한 정책이 없습니다. 수요 이력을 먼저 쌓으세요."
              action="수요 이력으로"
              to="/scm/demand-history"
            />
          }
        />
      )}
    </div>
  );
}
