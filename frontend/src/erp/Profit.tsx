// E-28 이익 분석 (DSN-11 F37). 매출 − 매출원가. 저장하지 않는 조회 계산이다.
import { useState } from "react";
import {
  DataTable,
  ErrorNotice,
  Loading,
  PageTitle,
} from "../shared/components";
import {
  ModuleOff,
  moduleOff,
  monthsAgo,
  Period,
  qty,
  today,
  useLists,
  won,
} from "./common";

type Row = {
  partnerCode: string;
  partnerName: string;
  itemCode: string;
  itemName: string;
  shippedQty: string;
  supplyAmount: string;
  costAmount: string;
  profit: string;
  qtyWithoutCost: string;
};
type Body = {
  rows: Row[];
  salesTotal: string;
  costTotal: string;
  profitTotal: string;
  marginRate: string | null;
  qtyWithoutCost: string;
};

export function Profit() {
  const [period, setPeriod] = useState({ from: monthsAgo(3), to: today() });
  const { data, error, reload } = useLists<[Body]>([
    `/profit?date_from=${period.from}&date_to=${period.to}`,
  ]);
  const body = data?.[0] as unknown as Body | undefined;
  if (moduleOff(error)) return <ModuleOff />;
  const rows = (body?.rows ?? []).map((r, index) => ({ ...r, id: index }));
  const unknown = Number(body?.qtyWithoutCost ?? 0);

  return (
    <div className="page-fill">
      <PageTitle
        id="E-28"
        title="이익 분석"
        help="erp/e-28"
        actions={
          <Period
            from={period.from}
            to={period.to}
            set={(patch) => setPeriod({ ...period, ...patch })}
          />
        }
      />
      <p className="muted" role="note">
        매출은 출하 수량 × 수주 단가이고, 매출원가는 출하 수량 ×{" "}
        <strong>그 달 확정 원가의 단위원가</strong>입니다(E-27).{" "}
        <strong>원가를 모르는 수량은 0원으로 보지 않고 세어서 알립니다</strong>{" "}
        — 그 달 원가를 계산·확정해야 이익이 맞습니다.
      </p>
      <ErrorNotice error={error} retry={reload} />
      {!body ? (
        <Loading />
      ) : (
        <>
          <div className="section-heading">
            <h2>합계</h2>
            <strong>
              매출 {won(body.salesTotal)} − 원가 {won(body.costTotal)} ={" "}
              {won(body.profitTotal)}
              {body.marginRate !== null && ` (${body.marginRate}%)`}
            </strong>
          </div>
          {unknown > 0 && (
            <p className="notice" role="note">
              원가를 모르는 출고가 {qty(body.qtyWithoutCost)}개 있습니다. 그만큼
              이익이 실제보다 크게 보입니다 — E-27에서 그 달 원가를 확정하세요.
            </p>
          )}
          <DataTable
            rows={rows}
            columns={[
              {
                key: "partnerCode",
                label: "거래처",
                render: (r) => `${r.partnerCode} ${r.partnerName}`,
              },
              {
                key: "itemCode",
                label: "품목",
                render: (r) => `${r.itemCode} ${r.itemName}`,
              },
              {
                key: "shippedQty",
                label: "출하 수량",
                render: (r) => qty(r.shippedQty),
              },
              {
                key: "supplyAmount",
                label: "매출",
                render: (r) => won(r.supplyAmount),
              },
              {
                key: "costAmount",
                label: "매출원가",
                render: (r) =>
                  Number(r.qtyWithoutCost) > 0 && Number(r.costAmount) === 0
                    ? "원가 없음"
                    : won(r.costAmount),
              },
              {
                key: "profit",
                label: "매출총이익",
                render: (r) => <strong>{won(r.profit)}</strong>,
              },
            ]}
            caption="거래처·품목별 이익"
            offset={0}
            total={rows.length}
            limit={rows.length || 1}
            onPage={() => undefined}
            empty="이 기간에 확정 매출이 없습니다."
          />
        </>
      )}
    </div>
  );
}
