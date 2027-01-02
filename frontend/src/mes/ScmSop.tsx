// SCM 확정 S&OP 참고 — M-02 생산계획 아래 (DSN-26 Q4).
// **가져오기가 아니다.** S&OP는 품목 × 월이고 생산계획은 품목 × 주차라 그대로 옮길 수 없고,
// 능력도 개략값이다. 숫자를 베껴 넣으면 계획을 세운 것처럼 보이지만 아무도 그 수를
// 책임지지 않는다 — 읽어 보여 주기만 하고 주로 펴는 것은 사람이 여기서 한다.
import {
  Badge,
  DataTable,
  ErrorNotice,
  Loading,
  type Column,
} from "../shared/components";
import { useLists } from "./common";

type SopLine = {
  sopMonth: string;
  itemCode: string;
  month: string;
  demandQty: string;
  capacityQty: string;
  productionQty: string;
  projectedInventory: string;
  /** 거짓이면 능력을 **모르는** 것이다 — 0이 아니다. */
  capacityKnown: boolean;
  short: boolean;
};

export function ScmSop() {
  const { data, error, reload } = useLists<
    [{ sourceOff: string | null; rows: SopLine[] }]
  >(["/scm-sop"]);
  const found = data?.[0];
  const rows = (found?.rows ?? []).map((r) => ({
    ...r,
    id: `${r.itemCode}-${r.month}`,
  }));

  const columns: Column<SopLine & { id: string }>[] = [
    { key: "month", label: "달" },
    { key: "itemCode", label: "품목" },
    { key: "demandQty", label: "수요(확정 예측)" },
    { key: "productionQty", label: "계획 생산" },
    {
      key: "capacityQty",
      label: "개략 능력",
      render: (r) => (r.capacityKnown ? r.capacityQty : "모름"),
    },
    { key: "projectedInventory", label: "예상 기말 재고" },
    {
      key: "short",
      label: "",
      render: (r) => (r.short ? <Badge tone="issue">능력 부족</Badge> : "—"),
    },
  ];

  return (
    <section className="section-block" aria-label="SCM 확정 S&OP 참고">
      <div className="section-heading">
        <h2>SCM 확정 S&amp;OP 참고</h2>
      </div>
      <p className="muted">
        SCM이 확정한 가장 최근 S&amp;OP의 월 계획 생산입니다.{" "}
        <strong>여기로 가져오지는 않습니다</strong> — S&amp;OP는 월, 생산계획은
        주차라서 주로 펴는 것은 사람이 합니다. 능력이 '모름'인 줄은 MES가 표준
        사이클이나 근무조를 모르는 것입니다.
      </p>
      <ErrorNotice error={error} retry={reload} />
      {!data ? (
        !error && <Loading />
      ) : found?.sourceOff ? (
        <p className="muted">
          SCM을 사용하지 않습니다. 내 공간에서 켤 수 있습니다.
        </p>
      ) : (
        <DataTable
          rows={rows}
          columns={columns}
          caption="SCM 확정 S&OP"
          offset={0}
          total={rows.length}
          limit={rows.length || 1}
          onPage={() => undefined}
          empty={<p className="muted">확정한 S&OP가 없습니다.</p>}
        />
      )}
    </section>
  );
}
