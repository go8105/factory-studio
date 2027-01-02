// SC-01 공급망 대시보드 — 결품 위험과 그달 요약 (DSN-26 F34·F41).
// 모두 조회 계산이다. 저장하는 숫자가 없어 S&OP·정책과 어긋날 일이 없다.
// **확정 S&OP가 없으면 '위험 없음'이 아니라 아직 모른다**고 적는다.
import { useState } from "react";
import { Link } from "react-router-dom";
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
  MODULE_OFF,
  type Dashboard as View,
  type Risk,
  type Short,
  lastMonth,
  moduleOff,
  useLists,
} from "./common";

export function Dashboard() {
  const [month, setMonth] = useState(lastMonth());
  const [asked, setAsked] = useState(month);
  const { data, error, reload } = useLists<[View]>([
    `/dashboard?month=${asked}`,
  ]);
  const found = data?.[0];

  if (moduleOff(error))
    return (
      <EmptyState reason={MODULE_OFF} to="/workspace" action="내 공간으로" />
    );

  const riskColumns: Column<Risk & { id: string }>[] = [
    { key: "itemCode", label: "품목" },
    { key: "itemName", label: "품목명", render: (r) => r.itemName ?? "—" },
    { key: "targetMonth", label: "처음 모자라는 달" },
    { key: "projectedInventory", label: "예상 기말 재고" },
    { key: "safetyStock", label: "안전재고" },
    { key: "demandQty", label: "그달 수요" },
    { key: "reorderPoint", label: "재주문점" },
  ];
  const shortColumns: Column<Short & { id: string }>[] = [
    { key: "itemCode", label: "품목" },
    { key: "itemName", label: "품목명", render: (r) => r.itemName ?? "—" },
    { key: "targetMonth", label: "달" },
    { key: "productionQty", label: "계획 생산" },
    { key: "capacityQty", label: "생산 능력" },
  ];

  return (
    <div className="page">
      <PageTitle
        id="SC-01"
        title="공급망 대시보드"
        subtitle="결품 위험과 그달 계획 요약"
        help="scm/sc-01"
      />
      <ScreenIntro>
        <p role="note" className="muted">
          결품 위험은 <strong>가장 최근 확정한 S&amp;OP</strong>의 예상 기말
          재고가 재고 정책(SC-07)의 안전재고 밑으로 처음 내려가는 달입니다. 작성
          중인 계획은 숫자가 조용히 바뀌므로 경보의 근거로 쓰지 않습니다.
        </p>
        <p role="note" className="muted">
          <strong>없는 것은 0이 아닙니다.</strong> 맞대 볼 실적이 없으면 예측
          정확도가 없고, 확정 S&amp;OP가 없으면 재고 일수가 없고, 점수 낸
          공급처가 없으면 납기 준수율이 없습니다. 능력을 모르는 줄은 부족으로
          세지 않습니다.
        </p>
      </ScreenIntro>

      <form
        className="inline-form"
        aria-label="조회 월"
        onSubmit={(event) => {
          event.preventDefault();
          setAsked(month);
        }}
      >
        <Field
          label="조회 월 (YYYY-MM)"
          value={month}
          required
          maxLength={7}
          pattern="[0-9]{4}-[0-9]{2}"
          onChange={(e) => setMonth(e.target.value)}
        />
        <button type="submit">조회</button>
      </form>

      <ErrorNotice error={error} retry={reload} />
      {!found ? (
        !error && <Loading />
      ) : (
        <>
          <section className="stat-row" aria-label={`${found.month} 요약`}>
            <StatTile
              label="재고 일수"
              value={found.summary?.inventoryDays ?? "—"}
              unit={found.summary?.inventoryDays ? "일" : undefined}
              note={
                found.summary?.inventoryDays
                  ? "예상 기말 ÷ 하루 수요"
                  : "그달을 겨눈 계획 줄이 없습니다"
              }
            />
            <StatTile
              label="납기 준수율"
              value={
                found.summary?.onTimeRate ? `${found.summary.onTimeRate}%` : "—"
              }
              note={
                found.summary?.supplierCount
                  ? `공급처 ${found.summary.supplierCount}곳`
                  : "그달 점수가 없습니다"
              }
            />
            <StatTile
              label="예측 정확도"
              value={
                found.summary?.forecastMape
                  ? `${found.summary.forecastMape}%`
                  : "—"
              }
              note={
                found.summary?.forecastMape
                  ? "MAPE (낮을수록 좋음)"
                  : "맞대 볼 실적이 없습니다"
              }
            />
            <StatTile
              label="결품 위험"
              value={`${found.risks.length}건`}
              note={
                found.plan
                  ? `${found.plan.sopMonth} 확정 S&OP 기준`
                  : "확정 S&OP가 없어 모릅니다"
              }
            />
          </section>

          {!found.plan && (
            <p className="muted" role="note">
              확정한 S&amp;OP가 없습니다. <Link to="/scm/sop">S&amp;OP</Link>
              에서 수요를 펴고 확정하면 결품 위험과 능력 부족을 여기서 봅니다.
            </p>
          )}

          <section className="section-block" aria-label="결품 위험">
            <div className="section-heading">
              <h2>결품 위험 {found.risks.length}</h2>
            </div>
            <p className="muted">
              재고 정책(SC-07)에 제안이 있는 품목만 잽니다. 기준이 없으면
              "모자란다"고 말할 수 없습니다.
            </p>
            <DataTable
              rows={found.risks.map((r) => ({ ...r, id: r.itemCode }))}
              columns={riskColumns}
              caption="결품 위험"
              offset={0}
              total={found.risks.length}
              limit={found.risks.length || 1}
              onPage={() => undefined}
              empty={
                <p className="muted">
                  {found.plan
                    ? "안전재고 밑으로 내려가는 품목이 없습니다."
                    : "확정한 S&OP가 없어 아직 모릅니다."}
                </p>
              }
            />
          </section>

          <section className="section-block" aria-label="능력 부족">
            <div className="section-heading">
              <h2>능력 부족 {found.shorts.length}</h2>
            </div>
            <p className="muted">
              계획 생산이 MES 개략 능력을 넘은 줄입니다.{" "}
              <strong>능력을 모르는 줄은 세지 않습니다</strong> — 모르는 것은
              부족이 아닙니다.
            </p>
            <DataTable
              rows={found.shorts.map((r) => ({
                ...r,
                id: `${r.itemCode}-${r.targetMonth}`,
              }))}
              columns={shortColumns}
              caption="능력 부족"
              offset={0}
              total={found.shorts.length}
              limit={found.shorts.length || 1}
              onPage={() => undefined}
              empty={<p className="muted">능력이 모자란 줄이 없습니다.</p>}
            />
          </section>

          <p className="muted" role="note">
            계획 품목 {found.items}건 가운데 계획 대상은 {found.planned}
            건입니다.
            {found.summary?.forecastBias && (
              <>
                {" "}
                {found.month} 예측 편향 {found.summary.forecastBias} (양수면 더
                많이 잡은 것입니다).
              </>
            )}
            {found.summary?.supplierScore && (
              <> 공급처 평균 종합 점수 {found.summary.supplierScore}점.</>
            )}
          </p>
        </>
      )}
    </div>
  );
}
