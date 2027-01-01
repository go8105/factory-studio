// SC-08 공급처 성과 — 납기·리드타임·품질 종합 (DSN-26 F33, Q6).
// ERP 발주와 WMS 입고를 맞대 보고 QMS 품질 등급을 얹는다. **본 것만 말한다** —
// 그달 입고가 없는 공급처는 납기 준수율 0%가 아니라 줄이 없다.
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
  GRADE_TONE,
  MODULE_OFF,
  type Score,
  type ScoreResult,
  fieldErrors,
  lastMonth,
  moduleOff,
  percent,
  useLists,
  useSend,
} from "./common";

export function SupplierScores() {
  const [month, setMonth] = useState(lastMonth());
  const [made, setMade] = useState<ScoreResult>();

  const { data, error, reload } = useLists<[Score[]]>(["/supplier-scores"]);
  const { send, pending, error: saveError } = useSend(() => reload());
  const errors = fieldErrors(saveError);
  const rows = data?.[0];

  if (moduleOff(error))
    return (
      <EmptyState reason={MODULE_OFF} to="/workspace" action="내 공간으로" />
    );

  const columns: Column<Score>[] = [
    { key: "scoreMonth", label: "평가 월" },
    { key: "partnerCode", label: "공급처" },
    {
      key: "poLineCount",
      label: "받은 줄",
      render: (r) => `${r.poLineCount}건`,
    },
    {
      key: "onTimeRate",
      label: "납기 준수율",
      render: (r) => percent(r.onTimeRate),
    },
    {
      key: "avgLeadTimeDays",
      label: "평균 리드타임",
      render: (r) => `${r.avgLeadTimeDays}일`,
    },
    {
      key: "qualityGrade",
      // QMS를 꺼 뒀으면 품질 점수를 빼고 환산했다 — D가 아니다.
      label: "QMS 품질",
      render: (r) => r.qualityGrade ?? "없음",
    },
    { key: "score", label: "종합 점수" },
    {
      key: "grade",
      label: "등급",
      render: (r) => <Badge tone={GRADE_TONE[r.grade]}>{r.grade}</Badge>,
    },
  ];

  return (
    <div className="page">
      <PageTitle
        id="SC-08"
        title="공급처 성과"
        subtitle="발주와 입고를 맞대 납기·리드타임·품질을 봅니다"
        help="scm/sc-08"
      />
      <ScreenIntro>
        <p role="note" className="muted">
          납기 준수는 WMS 입고 검수일이 ERP 발주 납기 안인 줄의 비율입니다. 종합
          점수는 납기 50 · 리드타임 20 · 품질 30이고, 리드타임은 계약
          리드타임(SC-10) 대비로 봅니다.
        </p>
        <p role="note" className="muted">
          <strong>잴 수 없는 항목은 0점이 아니라 빼고 환산합니다.</strong> QMS를
          꺼 두었거나 계약 리드타임을 등록하지 않았다고 해서 D가 되면 안 됩니다.
          그달 입고가 한 건도 없는 공급처는 줄이 없습니다 — 납기 준수율 0%는 "다
          늦었다"는 뜻이지 "아무것도 안 왔다"는 뜻이 아닙니다.
        </p>
      </ScreenIntro>

      <form
        className="inline-form"
        aria-label="성과 평가"
        onSubmit={(event) => {
          event.preventDefault();
          if (pending) return;
          void send<ScoreResult>("/supplier-scores/evaluate", "POST", {
            month,
          }).then((done) => {
            if (done) setMade(done);
          });
        }}
      >
        <Field
          label="평가 월 (YYYY-MM)"
          value={month}
          required
          maxLength={7}
          pattern="[0-9]{4}-[0-9]{2}"
          error={errors.month}
          onChange={(e) => setMonth(e.target.value)}
        />
        <button type="submit" disabled={pending} aria-busy={pending}>
          평가
        </button>
      </form>

      {made && (
        <p role="status" className="muted">
          {[
            `${made.month} — 점수를 낸 공급처 ${made.scored}곳`,
            made.qualityOff ? "QMS를 꺼 두어 품질을 빼고 환산했습니다" : null,
            made.noReceipt.length
              ? `그달 입고가 없어 재지 못한 공급처: ${made.noReceipt.join(", ")}`
              : null,
          ]
            .filter(Boolean)
            .join(" · ")}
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
          caption="공급처 성과"
          offset={0}
          total={rows.length}
          limit={rows.length || 1}
          onPage={() => undefined}
          empty={
            <p className="muted">
              아직 평가한 달이 없습니다. 평가 월을 고르고 눌러 보세요.
            </p>
          }
        />
      )}
    </div>
  );
}
