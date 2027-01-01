// SC-06 S&OP — 수급 균형 (DSN-26 F21~F23, Q4).
// 확정한 수요 예측 한 벌을 받아 품목 × 월로 수요·능력·계획 생산·예상 재고를 편다.
// **막지 않고 알린다** — 능력은 MES 개략값이라 계획을 깎을 근거가 되지 못한다.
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
  MODULE_OFF,
  RUN_LABEL,
  RUN_TONE,
  type SopLine,
  type SopPlan,
  fieldErrors,
  lastMonth,
  moduleOff,
  qty,
  useLists,
  useSend,
} from "./common";

export function Sop() {
  const [selected, setSelected] = useState<number>();
  const [month, setMonth] = useState(lastMonth());
  const [days, setDays] = useState("30");
  const [note, setNote] = useState("");
  const [made, setMade] = useState<SopPlan>();

  const { data, error, reload } = useLists<[SopPlan[]]>(["/sop-plans"]);
  // 줄은 따로 부른다 — 한 훅에 묶으면 고른 계획이 바뀌는 동안 잘못 그려진다(1d).
  const { data: lineData, reload: reloadLines } = useLists<[SopLine[]]>(
    selected ? [`/sop-plans/${selected}/lines`] : [],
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
  const plans = data?.[0];
  const lines = lineData?.[0] ?? [];
  const found = plans?.find((plan) => plan.id === selected);

  if (moduleOff(error))
    return (
      <EmptyState reason={MODULE_OFF} to="/workspace" action="내 공간으로" />
    );

  const planColumns: Column<SopPlan>[] = [
    { key: "sopMonth", label: "기준 월" },
    { key: "version", label: "버전" },
    { key: "runNo", label: "근거 예측" },
    {
      key: "status",
      label: "상태",
      render: (r) => (
        <Badge tone={RUN_TONE[r.status]}>{RUN_LABEL[r.status]}</Badge>
      ),
    },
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

  const lineColumns: Column<SopLine>[] = [
    { key: "itemCode", label: "품목" },
    { key: "targetMonth", label: "월" },
    { key: "demandQty", label: "수요", render: (r) => qty(r.demandQty) },
    {
      key: "capacityQty",
      // 0으로 보이면 "못 만든다"는 거짓말이 된다.
      label: "생산 능력",
      render: (r) => (r.capacityKnown ? qty(r.capacityQty) : "모름"),
    },
    {
      key: "productionQty",
      label: "계획 생산",
      render: (r) => qty(r.productionQty),
    },
    {
      key: "targetInventory",
      label: "목표 재고",
      render: (r) => qty(r.targetInventory),
    },
    {
      key: "projectedInventory",
      label: "예상 기말",
      render: (r) => qty(r.projectedInventory),
    },
    {
      key: "short",
      label: "경고",
      render: (r) =>
        r.short ? (
          <Badge tone="issue">능력 부족</Badge>
        ) : r.excess ? (
          <Badge tone="warning">과잉</Badge>
        ) : null,
    },
  ];

  return (
    <div className="page">
      <PageTitle
        id="SC-06"
        title="S&OP"
        subtitle="확정 수요를 능력·재고와 맞대 봅니다"
        help="scm/sc-06"
      />
      <ScreenIntro>
        <p role="note" className="muted">
          계획 생산 = 수요 + 목표 기말 재고 − 기초 재고입니다. 첫 달 기초는 WMS
          현재고이고, 다음 달 기초는 앞 달 예상 기말입니다. 목표 기말 재고 =
          수요 × 목표 일수 ÷ 30입니다.
        </p>
        <p role="note" className="muted">
          <strong>막지 않고 알립니다.</strong> 계획 생산이 능력을 넘으면 부족,
          예상 재고가 목표의 1.5배를 넘으면 과잉으로 표시하되 숫자는 그대로
          둡니다 — 능력은 MES 개략값입니다. 확정하면 MES가 생산계획 참고로 읽어
          갑니다.
        </p>
      </ScreenIntro>

      <form
        className="inline-form"
        aria-label="S&OP 펴기"
        onSubmit={(event) => {
          event.preventDefault();
          if (pending) return;
          void send<SopPlan>("/sop-plans", "POST", {
            sopMonth: month,
            targetDays: days,
            note: note.trim() || null,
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
          value={month}
          required
          maxLength={7}
          pattern="[0-9]{4}-[0-9]{2}"
          error={errors.sopMonth}
          onChange={(e) => setMonth(e.target.value)}
        />
        <Field
          label="재고 목표 일수"
          type="number"
          min={0}
          max={365}
          value={days}
          required
          error={errors.targetDays}
          onChange={(e) => setDays(e.target.value)}
        />
        <Field
          label="회의 결론"
          value={note}
          maxLength={1000}
          onChange={(e) => setNote(e.target.value)}
        />
        <button type="submit" disabled={pending} aria-busy={pending}>
          S&OP 펴기
        </button>
      </form>
      <p className="muted">
        기준 월에 <strong>확정한 수요 예측</strong>이 있어야 펼 수 있습니다 —
        S&OP는 수요에서 출발합니다.
      </p>

      {made && (
        <p role="status" className="muted">
          {[
            `${made.itemCount}품목 ${made.lineCount}줄`,
            made.stockOff ? "WMS를 꺼 두어 기초 재고를 0으로 보았습니다" : null,
            made.unknownCapacity
              ? `능력을 모르는 줄 ${made.unknownCapacity}건 — MES 표준 사이클·근무조가 있어야 셉니다`
              : null,
          ]
            .filter(Boolean)
            .join(" · ")}
        </p>
      )}

      <ErrorNotice error={Object.keys(errors).length ? undefined : saveError} />
      <ErrorNotice error={error} retry={reload} />
      {!plans ? (
        !error && <Loading />
      ) : (
        <div className="split-view fill">
          <section className="fill">
            <div className="section-block">
              <DataTable
                rows={plans}
                columns={planColumns}
                caption="S&OP 계획"
                offset={0}
                total={plans.length}
                limit={plans.length || 1}
                onPage={() => undefined}
                empty={
                  <p className="muted">
                    아직 편 계획이 없습니다. 확정 예측이 있는 기준 월을
                    고르세요.
                  </p>
                }
              />
            </div>
          </section>

          {found && (
            <DetailPanel
              title={`${found.sopMonth} v${found.version} 명세`}
              onClose={() => setSelected(undefined)}
              actions={
                found.status === "draft" ? (
                  <button
                    type="button"
                    disabled={pending}
                    onClick={() =>
                      void send(`/sop-plans/${found.id}/confirm`, "POST")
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
                근거 예측 {found.runNo} · {found.lineCount}줄
                {found.note ? ` · ${found.note}` : ""}
              </p>
              <DataTable
                rows={lines}
                columns={lineColumns}
                caption="S&OP 명세"
                offset={0}
                total={lines.length}
                limit={lines.length || 1}
                onPage={() => undefined}
                empty={<p className="muted">줄이 없습니다.</p>}
              />
            </DetailPanel>
          )}
        </div>
      )}
    </div>
  );
}
