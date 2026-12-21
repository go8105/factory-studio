// E-27 원가 계산 (DSN-11 F35·F36). 한 달치를 통째로 세어 스냅샷으로 남긴다.
import { useState } from "react";
import {
  Badge,
  DataTable,
  ErrorNotice,
  Loading,
  PageTitle,
} from "../shared/components";
import {
  ModuleOff,
  moduleOff,
  monthsAgo,
  qty,
  useLists,
  useSend,
  won,
} from "./common";

type Run = {
  id: number;
  costMonth: string;
  version: number;
  status: "draft" | "confirmed" | "superseded";
  laborCost: string;
  overheadCost: string;
  outAmount: string;
  allocationCount: number;
  wipAmount: string;
  confirmedAt: string | null;
};
type Result = {
  id: number;
  itemCode: string;
  itemName: string;
  itemType: string;
  baseUnit: string;
  openingQty: string;
  openingAmount: string;
  inQty: string;
  inAmount: string;
  outQty: string;
  outAmount: string;
  unitCost: string;
  closingQty: string;
  closingAmount: string;
};
type Allocation = {
  id: number;
  itemCode: string;
  itemName: string;
  producedQty: string;
  materialCost: string;
  laborCost: string;
  overheadCost: string;
  totalCost: string;
  unitCost: string;
};
type Detail = Run & { items: Result[]; allocations: Allocation[] };
const STATUS: Record<string, [string, "normal" | "warning" | "issue"]> = {
  draft: ["작성 중", "warning"],
  confirmed: ["확정", "normal"],
  superseded: ["대체됨", "issue"],
};
const TYPE: Record<string, string> = {
  raw: "원재료",
  semi_finished: "반제품",
  finished: "제품",
  merchandise: "상품",
};

export function CostRuns() {
  const [month, setMonth] = useState(monthsAgo(1).slice(0, 7));
  const [picked, setPicked] = useState<number>();
  const { data, error, reload } = useLists<[Run[]]>(["/cost-runs"]);
  const chosen = useLists<[Detail]>(picked ? [`/cost-runs/${picked}`] : []);
  const runs = data?.[0];
  const detail = chosen.data?.[0] as unknown as Detail | undefined;
  const {
    send,
    pending,
    error: saveError,
  } = useSend(() => {
    reload();
    chosen.reload();
  });
  const [done, setDone] = useState<string>();
  if (moduleOff(error)) return <ModuleOff />;

  async function calculate() {
    const made = await send<{ id: number; version: number }>(
      "/cost-runs",
      "POST",
      { month },
    );
    if (made) {
      setDone(`${month} 원가를 v${made.version}으로 계산했습니다.`);
      setPicked(made.id);
    }
  }

  async function confirm(id: number) {
    const body = await send<{ postingReason: string | null }>(
      `/cost-runs/${id}/confirm`,
      "POST",
    );
    if (body)
      setDone(
        body.postingReason
          ? `확정했지만 매출원가 전표는 만들지 못했습니다(${body.postingReason}). E-31에 남습니다.`
          : "확정했습니다. 매출원가 전표가 따라왔습니다.",
      );
  }

  async function remove(id: number) {
    const gone = await send(`/cost-runs/${id}`, "DELETE");
    if (gone !== undefined) {
      setPicked(undefined);
      setDone("작성 중인 원가를 지웠습니다.");
    }
  }

  return (
    <div className="page-fill">
      <PageTitle
        id="E-27"
        title="원가 계산"
        help="erp/e-27"
        actions={
          <span className="row-actions">
            <label>
              원가 월
              <input
                type="month"
                value={month}
                onChange={(e) => setMonth(e.target.value)}
              />
            </label>
            <button
              type="button"
              disabled={pending || !month}
              onClick={() => void calculate()}
            >
              계산
            </button>
          </span>
        }
      />
      <p className="muted" role="note">
        수불 수량은 <strong>WMS</strong>, 생산 수량은{" "}
        <strong>MES 완제품 입고</strong>
        에서 읽어 그때의 값으로 <strong>박아 둡니다</strong>. 단가는 (기초금액 +
        입고금액) ÷ (기초수량 + 입고수량)인 월 이동평균입니다.{" "}
        <strong>재료비도 생산 수량 비율로 나눕니다</strong> — MES가 제품 단위
        투입을 주지 않아서입니다. 확정하면 매출원가 전표가 따라오고, 다시
        계산하면 새 버전이 됩니다.
      </p>
      <ErrorNotice error={error} retry={reload} />
      <ErrorNotice error={saveError} />
      {done && <p role="status">{done}</p>}
      {!runs ? (
        <Loading />
      ) : (
        <div className="split-view fill">
          <section className="section-block fill">
            <DataTable
              rows={runs}
              columns={[
                { key: "costMonth", label: "원가 월" },
                {
                  key: "version",
                  label: "버전",
                  render: (r) => `v${r.version}`,
                },
                {
                  key: "status",
                  label: "상태",
                  render: (r) => (
                    <Badge tone={STATUS[r.status][1]}>
                      {STATUS[r.status][0]}
                    </Badge>
                  ),
                },
                {
                  key: "outAmount",
                  label: "출고금액",
                  render: (r) => won(r.outAmount),
                },
                { key: "allocationCount", label: "배부 제품" },
                {
                  key: "id",
                  label: "관리",
                  render: (r) => (
                    <span className="row-actions">
                      <button
                        type="button"
                        className="link-button"
                        onClick={() => setPicked(r.id)}
                      >
                        보기
                      </button>
                      {r.status === "draft" && (
                        <>
                          <button
                            type="button"
                            className="link-button"
                            disabled={pending}
                            onClick={() => void confirm(r.id)}
                          >
                            확정
                          </button>
                          <button
                            type="button"
                            className="link-button"
                            disabled={pending}
                            onClick={() => void remove(r.id)}
                          >
                            삭제
                          </button>
                        </>
                      )}
                    </span>
                  ),
                },
              ]}
              caption="원가 계산 이력"
              offset={0}
              total={runs.length}
              limit={runs.length || 1}
              onPage={() => undefined}
              empty="아직 계산한 원가가 없습니다. 달을 고르고 계산을 누르세요."
            />
          </section>
          {detail && (
            <section className="section-block fill">
              <div className="section-heading">
                <h2>
                  {detail.costMonth} v{detail.version} 재고자산 평가
                </h2>
                <strong>
                  노무비 {won(detail.laborCost)} · 경비{" "}
                  {won(detail.overheadCost)}
                </strong>
              </div>
              <DataTable
                rows={detail.items}
                columns={[
                  {
                    key: "itemCode",
                    label: "품목",
                    render: (r) => `${r.itemCode} ${r.itemName}`,
                  },
                  {
                    key: "itemType",
                    label: "구분",
                    render: (r) => TYPE[r.itemType] ?? r.itemType,
                  },
                  {
                    key: "openingQty",
                    label: "기초",
                    render: (r) => qty(r.openingQty),
                  },
                  { key: "inQty", label: "입고", render: (r) => qty(r.inQty) },
                  {
                    key: "outQty",
                    label: "출고",
                    render: (r) => qty(r.outQty),
                  },
                  {
                    key: "unitCost",
                    label: "단가",
                    render: (r) => won(r.unitCost),
                  },
                  {
                    key: "outAmount",
                    label: "출고금액",
                    render: (r) => won(r.outAmount),
                  },
                  {
                    key: "closingAmount",
                    label: "기말금액",
                    render: (r) => <strong>{won(r.closingAmount)}</strong>,
                  },
                ]}
                caption="품목별 평가"
                offset={0}
                total={detail.items.length}
                limit={detail.items.length || 1}
                onPage={() => undefined}
                empty="움직인 품목이 없습니다."
              />
              <div className="section-heading">
                <h2>제조원가 배부</h2>
              </div>
              {Number(detail.wipAmount) !== 0 && (
                <p className="notice" role="note">
                  배부한 원가 가운데 {won(detail.wipAmount)}은 재고에 담지
                  못했습니다. MES가 만들었다는 수량과 WMS가 받았다는 수량이
                  달라, 아직 제품이 되지 못한 몫입니다. 들어온 수량만큼만 재고
                  금액으로 잡습니다.
                </p>
              )}
              <DataTable
                rows={detail.allocations}
                columns={[
                  {
                    key: "itemCode",
                    label: "제품",
                    render: (r) => `${r.itemCode} ${r.itemName}`,
                  },
                  {
                    key: "producedQty",
                    label: "생산 수량",
                    render: (r) => qty(r.producedQty),
                  },
                  {
                    key: "materialCost",
                    label: "재료비",
                    render: (r) => won(r.materialCost),
                  },
                  {
                    key: "laborCost",
                    label: "노무비",
                    render: (r) => won(r.laborCost),
                  },
                  {
                    key: "overheadCost",
                    label: "경비",
                    render: (r) => won(r.overheadCost),
                  },
                  {
                    key: "unitCost",
                    label: "단위원가",
                    render: (r) => <strong>{won(r.unitCost)}</strong>,
                  },
                ]}
                caption="제품별 배부"
                offset={0}
                total={detail.allocations.length}
                limit={detail.allocations.length || 1}
                onPage={() => undefined}
                empty="그 달 MES 완제품 입고가 없어 배부하지 못했습니다. 0원이 아니라 나눌 바탕이 없는 것입니다."
              />
            </section>
          )}
        </div>
      )}
    </div>
  );
}
