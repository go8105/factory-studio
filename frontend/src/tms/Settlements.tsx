// R-09 운송사 정산 — 용차 운송사의 월 정산서 (DSN-23 F32·Q5).
// 확정하면 그 달 그 운송사 배차의 비용이 **잠기고**, ERP가 직접 매입으로 읽습니다.
// 정정은 취소 후 재작성입니다 — 확정한 금액을 덮어쓰지 않습니다.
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
import { useApiLists, useApiSend } from "../shared/hooks";
import { moduleOff, useGet } from "./hooks";
import {
  type Carrier,
  DIRECTION_LABEL,
  MODULE_OFF,
  money,
  RefSelect,
  SETTLEMENT_LABEL,
  SETTLEMENT_TONE,
  type SettledDispatch,
  type Settlement,
  type SettleTargets,
  thisMonth,
  TMS,
} from "./common";

function Detail({ no, onChanged }: { no: string; onChanged: () => void }) {
  const detail = useGet<Settlement>(`/settlements/${no}`);
  const [reason, setReason] = useState("");
  const [cancelling, setCancelling] = useState(false);
  const send = useApiSend(TMS, () => {
    detail.reload();
    onChanged();
  });
  if (detail.error) return <ErrorNotice error={detail.error} />;
  if (!detail.data) return <Loading />;
  const row = detail.data;
  const lines = row.dispatches ?? [];
  const columns: Column<SettledDispatch & { id: string }>[] = [
    { key: "id", label: "배차" },
    { key: "dispatchOn", label: "운행일" },
    {
      key: "direction",
      label: "방향",
      render: (r) => DIRECTION_LABEL[r.direction],
    },
    { key: "amount", label: "비용", render: (r) => money(r.amount) },
  ];
  return (
    <>
      <dl className="summary">
        <dt>운송사</dt>
        <dd>
          {row.carrierName} ({row.carrierCode})
        </dd>
        <dt>정산 월</dt>
        <dd>{row.settleMonth}</dd>
        <dt>합계</dt>
        <dd>
          <strong>{money(row.totalAmount)}</strong>
        </dd>
        <dt>상태</dt>
        <dd>
          <Badge tone={SETTLEMENT_TONE[row.status]}>
            {SETTLEMENT_LABEL[row.status]}
          </Badge>
        </dd>
        <dt>ERP 거래처</dt>
        <dd>
          {row.erpPartnerCode ?? (
            <span className="muted">
              없음 — ERP가 매입으로 이어 붙이지 못합니다
            </span>
          )}
        </dd>
        {row.cancelReason && (
          <>
            <dt>취소 사유</dt>
            <dd>{row.cancelReason}</dd>
          </>
        )}
      </dl>
      {lines.length > 0 && (
        <DataTable
          rows={lines.map((d) => ({ ...d, id: d.dispatchNo }))}
          columns={columns}
          caption="정산에 들어간 배차"
          offset={0}
          total={lines.length}
          limit={lines.length}
          onPage={() => {}}
        />
      )}
      {!!send.error && <ErrorNotice error={send.error} />}
      <div className="form-panel-foot">
        {row.status === "draft" && (
          <button
            type="button"
            disabled={send.pending}
            onClick={() => send.send(`/settlements/${no}/confirm`, "POST")}
          >
            정산 확정
          </button>
        )}
        {row.status !== "cancelled" &&
          (cancelling ? (
            <>
              <Field
                label="취소 사유"
                required
                value={reason}
                onChange={(event) => setReason(event.target.value)}
              />
              <button
                type="button"
                className="secondary"
                disabled={send.pending || !reason.trim()}
                onClick={async () => {
                  const done = await send.send(
                    `/settlements/${no}/cancel`,
                    "POST",
                    { reason },
                  );
                  if (done) setCancelling(false);
                }}
              >
                정산 취소 확정
              </button>
            </>
          ) : (
            <button
              type="button"
              className="secondary"
              onClick={() => setCancelling(true)}
            >
              정산 취소
            </button>
          ))}
      </div>
    </>
  );
}

export function Settlements() {
  const [open, setOpen] = useState<string>();
  const [carrierId, setCarrierId] = useState<number | null>(null);
  const [month, setMonth] = useState(thisMonth());
  const list = useGet<Settlement[]>("/settlements");
  const refs = useApiLists<[Carrier[]]>(TMS, ["/carriers?limit=200"]);
  const preview = useGet<SettleTargets>(
    carrierId
      ? `/settlement-targets?carrier=${carrierId}&month=${month}`
      : null,
  );
  const send = useApiSend(TMS, () => {
    list.reload();
    preview.reload();
  });
  if (moduleOff(list.error))
    return (
      <EmptyState reason={MODULE_OFF} to="/workspace" action="내 공간으로" />
    );
  if (list.error) return <ErrorNotice error={list.error} />;
  if (!list.data || !refs.data) return <Loading />;
  const carriers = refs.data[0].filter((c) => c.isActive);
  const rows = list.data.map((s) => ({ ...s, id: s.settlementNo }));
  const targets = preview.data?.rows ?? [];
  const columns: Column<(typeof rows)[number]>[] = [
    { key: "id", label: "정산서" },
    { key: "settleMonth", label: "정산 월" },
    {
      key: "carrierName",
      label: "운송사",
      render: (r) => `${r.carrierName} (${r.carrierCode})`,
    },
    { key: "dispatchCount", label: "배차" },
    { key: "totalAmount", label: "합계", render: (r) => money(r.totalAmount) },
    {
      key: "status",
      label: "상태",
      render: (r) => (
        <Badge tone={SETTLEMENT_TONE[r.status]}>
          {SETTLEMENT_LABEL[r.status]}
        </Badge>
      ),
    },
    {
      key: "currency",
      label: "관리",
      render: (r) => (
        <button
          type="button"
          className="link-button"
          onClick={() => setOpen(r.settlementNo)}
        >
          상세
        </button>
      ),
    },
  ];
  return (
    <>
      <PageTitle
        id="R-09"
        title="운송사 정산"
        subtitle="용차 운송사의 월 정산서입니다"
        help="tms/r-09"
      />
      <ScreenIntro>
        <p>
          그 달 <strong>운행을 마친</strong> 그 운송사 차량의 비용을 모읍니다.
          확정하면 그 배차들의 비용이 <strong>잠기고</strong>, ERP가 직접
          매입으로 읽습니다. 정정은 취소 후 다시 만듭니다 — 확정한 금액을
          덮어쓰지 않습니다.
        </p>
      </ScreenIntro>
      <div className="filter-bar">
        <RefSelect
          label="운송사"
          value={carrierId}
          rows={carriers}
          blank="운송사를 고르세요"
          onChange={setCarrierId}
        />
        <Field
          label="정산 월"
          type="month"
          value={month}
          onChange={(event) => setMonth(event.target.value)}
        />
        {carrierId && (
          <>
            <span role="status">
              대상 {targets.length}건 ·{" "}
              {money(preview.data?.totalAmount ?? "0")}
            </span>
            <button
              type="button"
              disabled={send.pending || targets.length === 0}
              onClick={() =>
                send.send("/settlements", "POST", {
                  carrierId,
                  settleMonth: month,
                })
              }
            >
              정산서 만들기
            </button>
          </>
        )}
      </div>
      {!!send.error && <ErrorNotice error={send.error} />}
      {rows.length ? (
        <DataTable
          rows={rows}
          columns={columns}
          caption="정산서"
          offset={0}
          total={rows.length}
          limit={rows.length}
          onPage={() => {}}
        />
      ) : (
        <EmptyState
          reason="정산서가 없습니다. 운송사와 달을 고르고 만드세요."
          action="운행 비용 보기"
          to="/tms/charges"
        />
      )}
      {open && (
        <DetailPanel
          title={`${open} 상세`}
          wide
          onClose={() => setOpen(undefined)}
        >
          <Detail no={open} onChanged={list.reload} />
        </DetailPanel>
      )}
    </>
  );
}
