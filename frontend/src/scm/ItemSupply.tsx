// SC-02 품목 수급 현황 — 수요·공급·재고를 한 화면에 (DSN-26 F42).
// **실적과 계획을 한 칸에 섞지 않는다.** 지난 달은 출하 실적, 앞 달은 확정 예측이다 —
// 합쳐 그리면 어느 쪽이 사실인지 화면이 말할 수 없다.
import { useState } from "react";
import { Link } from "react-router-dom";
import {
  Badge,
  DataTable,
  EmptyState,
  ErrorNotice,
  Loading,
  PageTitle,
  ScreenIntro,
  StatTile,
  type Column,
} from "../shared/components";
import {
  MODULE_OFF,
  type ItemSupply as View,
  type PlanItem,
  type SupplyRow,
  moduleOff,
  useLists,
} from "./common";

export function ItemSupply() {
  const [code, setCode] = useState("");
  const { data, error, reload } = useLists<[PlanItem[]]>(["/plan-items"]);
  const picked = useLists<[View]>(code ? [`/item-supply/${code}`] : []);
  const items = data?.[0];
  const found = picked.data?.[0];

  if (moduleOff(error))
    return (
      <EmptyState reason={MODULE_OFF} to="/workspace" action="내 공간으로" />
    );

  const short = (row: SupplyRow) =>
    found?.policy &&
    row.projectedInventory !== null &&
    Number(row.projectedInventory) < Number(found.policy.safetyStock);

  const columns: Column<SupplyRow & { id: string }>[] = [
    { key: "month", label: "달" },
    {
      key: "actualQty",
      label: "수요 실적",
      render: (r) => r.actualQty ?? "—",
    },
    {
      key: "forecastQty",
      label: "확정 예측",
      render: (r) => r.forecastQty ?? "—",
    },
    {
      key: "productionQty",
      label: "계획 생산",
      render: (r) => r.productionQty ?? "—",
    },
    {
      key: "capacityQty",
      // 능력 0은 **모름**이다(MES가 표준 사이클·설비·근무조를 모를 때).
      label: "생산 능력",
      render: (r) =>
        r.capacityKnown === null
          ? "—"
          : r.capacityKnown
            ? r.capacityQty
            : "모름",
    },
    {
      key: "projectedInventory",
      label: "예상 기말 재고",
      render: (r) =>
        r.projectedInventory === null ? (
          "—"
        ) : short(r) ? (
          <Badge tone="issue">{r.projectedInventory}</Badge>
        ) : (
          r.projectedInventory
        ),
    },
  ];

  return (
    <div className="page">
      <PageTitle
        id="SC-02"
        title="품목 수급 현황"
        subtitle="한 품목의 수요·공급·재고를 월 시계열로"
        help="scm/sc-02"
      />
      <ScreenIntro>
        <p role="note" className="muted">
          수요 실적은 ERP 출하를 가져온 수요 이력(SC-03)이고, 확정 예측은
          SC-04에서 확정한 값입니다. 계획 생산·예상 재고는{" "}
          <strong>가장 최근 확정한 S&amp;OP</strong>에서 읽습니다.
        </p>
        <p role="note" className="muted">
          현재고와 WMS 안전재고는 WMS가 가진 값입니다. 안전재고 칸이 비어 있으면
          WMS가 아직 SCM 제안을 가져가지 않은 것입니다 —{" "}
          <strong>SCM은 남의 칸에 쓰지 않습니다.</strong>
        </p>
      </ScreenIntro>

      <ErrorNotice error={error} retry={reload} />
      {!items ? (
        !error && <Loading />
      ) : items.length === 0 ? (
        <EmptyState
          reason="계획 품목이 없습니다."
          to="/scm/plan-items"
          action="계획 품목으로"
        />
      ) : (
        <form className="inline-form" aria-label="품목 고르기">
          <label>
            품목
            <select value={code} onChange={(e) => setCode(e.target.value)}>
              <option value="">고르세요</option>
              {items.map((item) => (
                <option key={item.itemCode} value={item.itemCode}>
                  {item.itemCode} {item.itemName}
                </option>
              ))}
            </select>
          </label>
        </form>
      )}

      <ErrorNotice error={picked.error} retry={picked.reload} />
      {code && !found
        ? !picked.error && <Loading />
        : found && (
            <>
              <section
                className="stat-row"
                aria-label={`${found.itemCode} 지금`}
              >
                <StatTile
                  label="현재고"
                  value={found.wmsOff ? "—" : (found.stockOnHand ?? "—")}
                  unit={found.stockOnHand ? found.unit : undefined}
                  note={
                    found.wmsOff
                      ? "WMS를 꺼 두어 모릅니다"
                      : found.stockOnHand === null
                        ? "WMS에 같은 코드의 품목이 없습니다"
                        : "WMS 재고 이동 합계"
                  }
                />
                <StatTile
                  label="WMS 안전재고"
                  value={found.wmsSafetyStock ?? "—"}
                  note={
                    found.wmsSafetyStock
                      ? "WMS가 쓰는 값"
                      : "WMS에 설정되지 않았습니다"
                  }
                />
                <StatTile
                  label="SCM 제안 안전재고"
                  value={found.policy?.safetyStock ?? "—"}
                  note={
                    found.policy
                      ? `${found.policy.calcMonth} 산정 · 재주문점 ${found.policy.reorderPoint}`
                      : "아직 산정하지 않았습니다"
                  }
                />
                <StatTile
                  label="조달 리드타임"
                  value={`${found.leadTimeDays}일`}
                  note={`서비스 수준 ${found.serviceLevel}`}
                />
              </section>

              {!found.plan && (
                <p className="muted" role="note">
                  확정한 S&amp;OP가 없어 계획 생산과 예상 재고가 비어 있습니다.{" "}
                  <Link to="/scm/sop">S&amp;OP</Link>에서 확정하면 채워집니다.
                </p>
              )}

              <DataTable
                rows={found.rows.map((r) => ({ ...r, id: r.month }))}
                columns={columns}
                caption={`${found.itemCode} 수급 현황`}
                offset={0}
                total={found.rows.length}
                limit={found.rows.length || 1}
                onPage={() => undefined}
                empty={
                  <p className="muted">
                    수요 이력도 예측도 없습니다. SC-03에서 실적을 가져오세요.
                  </p>
                }
              />
            </>
          )}
    </div>
  );
}
