// SC-04 수요 예측 — 세 방법 비교·조정·확정 (DSN-26 F12~F14, Q2·Q3).
// **확정한 예측은 고치지 않는다** — ERP가 판매계획 초안으로 가져가므로 뒤에서 바뀌면 안 된다.
// 다시 세우려면 새 버전을 확정한다. 기준 월마다 확정은 하나이고 옛 확정본은 물러난다.
import { useState } from "react";
import {
  Badge,
  DataTable,
  DetailPanel,
  EmptyState,
  ErrorNotice,
  Field,
  Loading,
  PageTitle,
  ScreenIntro,
  type Column,
} from "../shared/components";
import {
  type Line,
  METHODS,
  MODULE_OFF,
  type Run,
  RUN_LABEL,
  RUN_TONE,
  fieldErrors,
  lastMonth,
  moduleOff,
  qty,
  useLists,
  useSend,
} from "./common";

/** 통계 방법만. 'AUTO'는 품목의 기본값이지 줄에 적히는 방법이 아니다. */
const PLAIN = ["MA", "SES", "SEASONAL"] as const;

export function Forecasts() {
  const [selected, setSelected] = useState<number>();
  const [base, setBase] = useState(lastMonth());
  const [horizon, setHorizon] = useState("12");
  const [editing, setEditing] = useState<Line>();
  const [draftQty, setDraftQty] = useState("");
  const [reason, setReason] = useState("");
  const [made, setMade] = useState<Run>();

  const { data, error, reload } = useLists<[Run[]]>(["/forecast-runs"]);
  // 명세는 **따로** 부른다. 한 훅에 두 경로를 묶으면 고른 실행이 바뀌는 동안 실행 목록이
  // 명세 자리에 들어앉아 한 번 잘못 그려진다.
  const { data: lineData, reload: reloadLines } = useLists<[Line[]]>(
    selected ? [`/forecast-runs/${selected}/lines`] : [],
  );
  const {
    send,
    pending,
    error: saveError,
  } = useSend(() => {
    reload();
    reloadLines();
  });
  const errors = fieldErrors(saveError);
  const runs = data?.[0];
  const lines = lineData?.[0] ?? [];
  const found = runs?.find((run) => run.id === selected);

  if (moduleOff(error))
    return (
      <EmptyState reason={MODULE_OFF} to="/workspace" action="내 공간으로" />
    );

  const runColumns: Column<Run>[] = [
    { key: "runNo", label: "번호" },
    { key: "baseMonth", label: "기준 월" },
    { key: "version", label: "버전" },
    {
      key: "status",
      label: "상태",
      render: (r) => (
        <Badge tone={RUN_TONE[r.status]}>{RUN_LABEL[r.status]}</Badge>
      ),
    },
    { key: "itemCount", label: "품목", render: (r) => `${r.itemCount}개` },
    { key: "lineCount", label: "줄", render: (r) => `${r.lineCount}건` },
    {
      key: "id",
      label: "",
      render: (r) => (
        <button type="button" onClick={() => setSelected(r.id)}>
          명세
        </button>
      ),
    },
  ];

  const lineColumns: Column<Line>[] = [
    { key: "itemCode", label: "품목" },
    { key: "targetMonth", label: "월" },
    {
      key: "method",
      label: "방법",
      render: (r) => METHODS[r.method] ?? r.method,
    },
    {
      key: "methodMape",
      // 잴 수 없었던 것과 틀리지 않은 것은 다르다.
      label: "되짚은 오차",
      render: (r) =>
        r.methodMape === null ? "없음" : `${Number(r.methodMape).toFixed(1)}%`,
    },
    { key: "statQty", label: "통계값", render: (r) => qty(r.statQty) },
    {
      key: "adjustedQty",
      label: "쓸 값",
      render: (r) =>
        r.adjustReason ? (
          <strong title={r.adjustReason}>{qty(r.adjustedQty)} ✎</strong>
        ) : (
          qty(r.adjustedQty)
        ),
    },
    {
      key: "id",
      label: "",
      render: (r) =>
        found?.status === "draft" ? (
          <button
            type="button"
            onClick={() => {
              setEditing(r);
              setDraftQty(r.adjustedQty);
              setReason(r.adjustReason ?? "");
            }}
          >
            조정
          </button>
        ) : null,
    },
  ];

  return (
    <div className="page">
      <PageTitle
        id="SC-04"
        title="수요 예측"
        subtitle="세 방법을 되짚어 보고 오차가 작은 것을 추천합니다"
        help="scm/sc-04"
      />
      <ScreenIntro>
        <p role="note" className="muted">
          이동평균(3개월)·지수평활(α 0.3)·계절 지수(이력 12개월 이상)를{" "}
          <strong>모두 계산</strong>하고, 최근 실적으로 되짚어 오차가 가장 작은
          것을 추천합니다. 추천은 추천일 뿐이니 방법도 값도 바꿀 수 있습니다.
        </p>
        <p role="note" className="muted">
          <strong>확정한 예측은 고치지 않습니다.</strong> ERP가 판매계획
          초안으로 가져가므로 뒤에서 바뀌면 안 됩니다. 다시 세우려면 새 버전을
          확정하세요 — 기준 월마다 확정은 하나이고 옛 확정본은 물러납니다.
        </p>
      </ScreenIntro>

      <form
        className="inline-form"
        aria-label="예측 세우기"
        onSubmit={(event) => {
          event.preventDefault();
          if (pending) return;
          void send<Run>("/forecast-runs", "POST", {
            baseMonth: base,
            horizonMonths: Number(horizon),
          }).then((done) => {
            if (done) {
              setMade(done);
              setSelected(done.id);
            }
          });
        }}
      >
        <Field
          label="기준 월 (YYYY-MM)"
          value={base}
          required
          maxLength={7}
          pattern="[0-9]{4}-[0-9]{2}"
          error={errors.baseMonth}
          onChange={(e) => setBase(e.target.value)}
        />
        <Field
          label="수평선(개월)"
          type="number"
          min={1}
          max={24}
          value={horizon}
          required
          onChange={(e) => setHorizon(e.target.value)}
        />
        <button type="submit" disabled={pending} aria-busy={pending}>
          예측 세우기
        </button>
      </form>
      <p className="muted">
        기준 월은 <strong>실적이 다 모인 마지막 달</strong>입니다 — 그 다음
        달부터 예측합니다.
      </p>

      {made && made.withoutHistory && made.withoutHistory.length > 0 && (
        <p role="status" className="muted">
          {`이력이 없어 예측하지 못한 품목: ${made.withoutHistory.join(", ")} — SC-03에서 먼저 가져오세요.`}
        </p>
      )}

      <ErrorNotice error={Object.keys(errors).length ? undefined : saveError} />
      <ErrorNotice error={error} retry={reload} />
      {!runs ? (
        !error && <Loading />
      ) : (
        <div className="split-view fill">
          <section className="fill">
            <div className="section-block">
              <DataTable
                rows={runs}
                columns={runColumns}
                caption="예측 실행"
                offset={0}
                total={runs.length}
                limit={runs.length || 1}
                onPage={() => undefined}
                empty={
                  <p className="muted">
                    아직 세운 예측이 없습니다. 기준 월을 고르고 세우세요.
                  </p>
                }
              />
            </div>
          </section>

          {found && (
            <DetailPanel
              title={`${found.runNo} 명세`}
              onClose={() => {
                setSelected(undefined);
                setEditing(undefined);
              }}
              actions={
                found.status === "draft" ? (
                  <button
                    type="button"
                    disabled={pending}
                    onClick={() =>
                      void send(`/forecast-runs/${found.id}/confirm`, "POST")
                    }
                  >
                    확정
                  </button>
                ) : null
              }
            >
              <p className="muted">
                <Badge tone={RUN_TONE[found.status]}>
                  {RUN_LABEL[found.status]}
                </Badge>{" "}
                기준 {found.baseMonth} · {found.horizonMonths}개월 ·{" "}
                {found.itemCount}품목 {found.lineCount}줄
              </p>

              {found.status === "draft" && lines.length > 0 && (
                <form
                  className="inline-form"
                  aria-label="방법 바꾸기"
                  onSubmit={(event) => {
                    event.preventDefault();
                    const form = event.currentTarget;
                    const item = (
                      form.elements.namedItem("item") as HTMLSelectElement
                    ).value;
                    const method = (
                      form.elements.namedItem("method") as HTMLSelectElement
                    ).value;
                    if (!pending)
                      void send(`/forecast-runs/${found.id}/method`, "POST", {
                        itemCode: item,
                        method,
                      });
                  }}
                >
                  <label>
                    품목
                    <select name="item">
                      {[...new Set(lines.map((line) => line.itemCode))].map(
                        (code) => (
                          <option key={code} value={code}>
                            {code}
                          </option>
                        ),
                      )}
                    </select>
                  </label>
                  <label>
                    방법
                    <select name="method">
                      {PLAIN.map((method) => (
                        <option key={method} value={method}>
                          {METHODS[method]}
                        </option>
                      ))}
                    </select>
                  </label>
                  <button type="submit" disabled={pending}>
                    방법 바꾸기
                  </button>
                </form>
              )}

              <DataTable
                rows={lines}
                columns={lineColumns}
                caption="예측 명세"
                offset={0}
                total={lines.length}
                limit={lines.length || 1}
                onPage={() => undefined}
                empty={<p className="muted">줄이 없습니다.</p>}
              />

              {editing && found.status === "draft" && (
                <form
                  className="inline-form"
                  aria-label="수량 조정"
                  onSubmit={(event) => {
                    event.preventDefault();
                    if (pending) return;
                    void send(`/forecast-lines/${editing.id}`, "PATCH", {
                      qty: draftQty,
                      reason: reason.trim() || null,
                    }).then((done) => {
                      if (done) setEditing(undefined);
                    });
                  }}
                >
                  <p className="muted">
                    {`${editing.itemCode} ${editing.targetMonth} — 통계값 ${qty(editing.statQty)}`}
                  </p>
                  <Field
                    label="쓸 값"
                    value={draftQty}
                    required
                    maxLength={18}
                    error={errors.qty}
                    onChange={(e) => setDraftQty(e.target.value)}
                  />
                  <Field
                    label="조정 사유"
                    value={reason}
                    maxLength={300}
                    error={errors.adjustReason}
                    onChange={(e) => setReason(e.target.value)}
                  />
                  <button type="submit" disabled={pending}>
                    조정 저장
                  </button>
                  <button
                    type="button"
                    className="secondary"
                    onClick={() => setEditing(undefined)}
                  >
                    취소
                  </button>
                </form>
              )}
            </DetailPanel>
          )}
        </div>
      )}
    </div>
  );
}
