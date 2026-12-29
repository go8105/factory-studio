// PD-09 설계 원가 (DSN-24 F43·Q6).
// E-BOM 말단 × ERP 표준 단가. 단가는 **계산한 그때의 스냅샷**이라 ERP 단가가 나중에 바뀌어도
// 움직이지 않는다 — 다시 보려면 새 버전을 계산한다.
// **리비전 간 비교는 이 목록 자체다**: 한 품목의 모든 리비전·버전이 한 표에 나란히 선다.
import { useState } from "react";
import {
  Badge,
  DataTable,
  DetailPanel,
  EmptyState,
  ErrorNotice,
  Loading,
  PageTitle,
  type Column,
} from "../shared/components";
import {
  MODULE_OFF,
  PickerBar,
  REV_LABEL,
  REV_TONE,
  ROLLUP_LABEL,
  ROLLUP_TONE,
  moduleOff,
  useLists,
  usePicker,
  useSend,
  won,
  type CostLine,
  type CostRollup,
  type CostRollupDetail,
} from "./common";

export function Costs() {
  const picker = usePicker();
  const [selected, setSelected] = useState<number>();

  const list = useLists<[CostRollup[]]>(
    picker.partId ? [`/parts/${picker.partId}/cost-rollups`] : [],
  );
  const detail = useLists<[CostRollupDetail]>(
    selected ? [`/cost-rollups/${selected}`] : [],
  );
  const {
    send,
    pending,
    error: saveError,
  } = useSend(() => {
    list.reload();
    detail.reload();
  });

  const rows = picker.partId ? (list.data?.[0] ?? []) : [];
  const rollup = selected ? detail.data?.[0] : undefined;
  const error = list.error ?? picker.error;

  if (moduleOff(error))
    return (
      <EmptyState reason={MODULE_OFF} to="/workspace" action="내 공간으로" />
    );

  const columns: Column<CostRollup>[] = [
    { key: "rev", label: "리비전" },
    {
      key: "revStatus",
      label: "리비전 상태",
      render: (r) => (
        <Badge tone={REV_TONE[r.revStatus]}>{REV_LABEL[r.revStatus]}</Badge>
      ),
    },
    { key: "version", label: "버전" },
    {
      key: "materialCost",
      label: "재료비",
      render: (r) => won(r.materialCost),
    },
    {
      key: "missingPriceCount",
      label: "단가 없음",
      render: (r) => (r.missingPriceCount ? `${r.missingPriceCount}건` : "—"),
    },
    { key: "lineCount", label: "부품" },
    {
      key: "status",
      label: "상태",
      render: (r) => (
        <Badge tone={ROLLUP_TONE[r.status]}>{ROLLUP_LABEL[r.status]}</Badge>
      ),
    },
    {
      key: "id",
      label: "관리",
      render: (r) => (
        <button
          type="button"
          className="link-button"
          aria-pressed={r.id === selected}
          onClick={() => setSelected(r.id === selected ? undefined : r.id)}
        >
          명세
        </button>
      ),
    },
  ];
  const lineColumns: Column<CostLine>[] = [
    { key: "partNo", label: "부품 번호" },
    { key: "name", label: "이름" },
    { key: "level", label: "단계" },
    {
      key: "extendedQty",
      label: "누적 수량",
      render: (r) => `${Number(r.extendedQty)} ${r.unit}`,
    },
    {
      key: "unitCost",
      label: "단가",
      // 단가가 없으면 0원이 아니라 '없음'이다. 합에서도 빠져 있다.
      render: (r) => (r.unitCost === null ? "단가 없음" : won(r.unitCost)),
    },
    { key: "cost", label: "금액", render: (r) => won(r.cost) },
  ];

  return (
    <div className="page-fill">
      <PageTitle
        id="PD-09"
        title="설계 원가"
        subtitle="E-BOM을 말단까지 전개해 ERP 표준 단가를 곱합니다"
        help="plm/pd-09"
      />
      <p className="muted">
        단가는 <strong>계산한 그때의 ERP 스냅샷</strong>입니다. ERP 단가가 뒤에
        바뀌어도 이미 계산한 원가는 움직이지 않으니 새 버전을 계산하세요.{" "}
        <strong>단가가 없는 부품은 합에서 빼고 개수만</strong> 셉니다 — 0원으로
        세면 합이 조용히 틀립니다. 확정은 리비전당 하나이고, 새로 확정하면 이전
        확정본이 대체됩니다.
      </p>
      <PickerBar picker={picker} />
      <ErrorNotice error={saveError} />
      <ErrorNotice error={error} retry={list.reload} />
      {!picker.partId ? (
        <p className="muted">
          설계 품목을 고르면 그 품목의 원가가 모두 나옵니다.
        </p>
      ) : !list.data ? (
        !error && <Loading />
      ) : (
        <div className="split-view fill">
          <section className="fill">
            <div className="section-block">
              <div className="section-heading">
                <h2>원가 {rows.length}</h2>
                <div className="actions">
                  <button
                    type="button"
                    disabled={pending || !picker.revisionId}
                    onClick={() =>
                      void send(
                        `/part-revisions/${picker.revisionId}/cost-rollups`,
                        "POST",
                      )
                    }
                  >
                    고른 리비전 계산
                  </button>
                </div>
              </div>
              <DataTable
                rows={rows}
                columns={columns}
                caption="설계 원가"
                offset={0}
                total={rows.length}
                limit={rows.length || 1}
                onPage={() => undefined}
                empty={
                  <p className="muted">
                    계산한 원가가 없습니다. 리비전을 고르고 계산하세요.
                  </p>
                }
              />
            </div>
          </section>

          {rollup && (
            <DetailPanel
              title={`${rollup.partNo} ${rollup.rev} · 버전 ${rollup.version}`}
              onClose={() => setSelected(undefined)}
              actions={
                rollup.status === "draft" ? (
                  <>
                    <button
                      type="button"
                      disabled={pending}
                      onClick={() =>
                        void send(`/cost-rollups/${rollup.id}/confirm`, "POST")
                      }
                    >
                      확정
                    </button>
                    <button
                      type="button"
                      className="secondary"
                      disabled={pending}
                      onClick={() =>
                        void send(`/cost-rollups/${rollup.id}`, "DELETE").then(
                          () => setSelected(undefined),
                        )
                      }
                    >
                      지우기
                    </button>
                  </>
                ) : undefined
              }
            >
              <p className="muted">
                <Badge tone={ROLLUP_TONE[rollup.status]}>
                  {ROLLUP_LABEL[rollup.status]}
                </Badge>{" "}
                재료비 <strong>{won(rollup.materialCost)}</strong> ·{" "}
                {rollup.missingPriceCount
                  ? `단가 없는 부품 ${rollup.missingPriceCount}건은 합에서 빠졌습니다`
                  : "모든 부품에 단가가 있습니다"}
              </p>
              <DataTable
                rows={rollup.lines}
                columns={lineColumns}
                caption="원가 명세"
                offset={0}
                total={rollup.lines.length}
                limit={rollup.lines.length || 1}
                onPage={() => undefined}
                empty={<p className="muted">명세가 없습니다.</p>}
              />
            </DetailPanel>
          )}
        </div>
      )}
    </div>
  );
}
