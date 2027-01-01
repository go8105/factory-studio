// SC-03 수요 이력 — ERP 확정 출하(반품 차감)를 월로 접어 둔 스냅샷 (DSN-26 F11).
// **계획 품목으로 등록한 것만** 쌓는다. 다시 가져오면 덮어쓴다 — 확정 데이터가 아니라 파생이다.
// 반품이 출하보다 많은 달은 ERP가 음수로 준다(1b). 여기서 0으로 깎고 **몇 건인지 말한다.**
import { useState } from "react";
import {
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
  type CaptureResult,
  type DemandRow,
  MODULE_OFF,
  moduleOff,
  qty,
  useLists,
  useSend,
} from "./common";

const LIMIT = 20;

export function DemandHistory() {
  const [offset, setOffset] = useState(0);
  const [from, setFrom] = useState(`${new Date().getFullYear() - 1}-01-01`);
  const [to, setTo] = useState(new Date().toISOString().slice(0, 10));
  const [result, setResult] = useState<CaptureResult>();
  const { data, error, reload } = useLists<[DemandRow[]]>([
    `/demand-history?offset=${offset}&limit=${LIMIT}`,
  ]);
  const { send, pending, error: saveError } = useSend(reload);
  const rows = data?.[0];

  if (moduleOff(error))
    return (
      <EmptyState reason={MODULE_OFF} to="/workspace" action="내 공간으로" />
    );

  const columns: Column<DemandRow>[] = [
    { key: "historyMonth", label: "월" },
    { key: "itemCode", label: "품목" },
    { key: "itemName", label: "이름", render: (r) => r.itemName ?? "—" },
    {
      key: "qty",
      label: "수량",
      render: (r) => `${qty(r.qty)}${r.unit ? ` ${r.unit}` : ""}`,
    },
  ];

  const capture = () =>
    void send<CaptureResult>("/demand-history/capture", "POST", {
      dateFrom: from,
      dateTo: to,
    }).then((done) => {
      if (done) setResult(done);
    });

  return (
    <div className="page">
      <PageTitle
        id="SC-03"
        title="수요 이력"
        subtitle="ERP 확정 출하에서 반품을 뺀 월별 실적"
        help="scm/sc-03"
      />
      <ScreenIntro>
        <p role="note" className="muted">
          예측의 바탕이 되는 실적입니다.{" "}
          <strong>ERP가 가진 것을 베껴 둔 스냅샷</strong>이라 다시 가져오면
          덮어씁니다 — 여기서 손으로 고치지 않습니다.
        </p>
        <p role="note" className="muted">
          <strong>계획 품목(SC-09)으로 등록한 것만</strong> 쌓습니다. 팔리는 것
          전부를 쌓으면 예측 대상이 흐려집니다.
        </p>
      </ScreenIntro>

      <form
        className="inline-form"
        aria-label="ERP에서 가져오기"
        onSubmit={(event) => {
          event.preventDefault();
          if (!pending) capture();
        }}
      >
        <Field
          label="시작일"
          type="date"
          value={from}
          required
          onChange={(e) => setFrom(e.target.value)}
        />
        <Field
          label="종료일"
          type="date"
          value={to}
          required
          onChange={(e) => setTo(e.target.value)}
        />
        <button type="submit" disabled={pending} aria-busy={pending}>
          ERP에서 가져오기
        </button>
      </form>

      {result && (
        <p role="status" className="muted">
          {`${result.months.length}개월 — 새로 ${result.added}건 · 갱신 ${result.updated}건 · 그대로 ${result.unchanged}건`}
          {result.clamped > 0 &&
            ` · 반품이 더 많아 0으로 내린 달 ${result.clamped}건`}
          {result.skipped > 0 &&
            ` · 계획 품목이 아니어서 건너뛴 줄 ${result.skipped}건`}
        </p>
      )}

      <ErrorNotice error={saveError} />
      <ErrorNotice error={error} retry={reload} />
      {!rows ? (
        !error && <Loading />
      ) : (
        <DataTable
          rows={rows}
          columns={columns}
          caption="수요 이력"
          offset={offset}
          total={offset + rows.length + (rows.length === LIMIT ? 1 : 0)}
          limit={LIMIT}
          onPage={setOffset}
          empty={
            <EmptyState
              reason="이력이 없습니다. 계획 품목을 등록하고 ERP에서 가져오세요."
              action="계획 품목으로"
              to="/scm/plan-items"
            />
          }
        />
      )}
    </div>
  );
}
