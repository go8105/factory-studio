// R-04 배차 상세·상차 — 방문별 상차 → 출발 (UI-02 L 패턴 + DetailPanel wide, DSN-23 F14·F21·F22).
// **모든 방문을 실어야 배차가 '상차 완료'**가 된다. ERP는 그 신호를 읽어 출하 확정 대기로 본다(Q1).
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
import { useApiSend } from "../shared/hooks";
import { moduleOff, useGet } from "./hooks";
import {
  DISPATCH_LABEL,
  DISPATCH_TONE,
  MODULE_OFF,
  OWNERSHIP_LABEL,
  STOP_LABEL,
  STOP_TONE,
  TMS,
  weight,
  type Dispatch,
  type Stop,
} from "./common";

const rateText = (row: Dispatch) =>
  row.loadRate === null ? "계산 불가" : `${row.loadRate}%`;

function DispatchDetail({
  no,
  onChanged,
  onClose,
}: {
  no: string;
  onChanged: () => void;
  onClose: () => void;
}) {
  const detail = useGet<Dispatch>(`/dispatches/${no}`);
  const [reason, setReason] = useState("");
  const [cancelling, setCancelling] = useState(false);
  const send = useApiSend(TMS, () => {
    detail.reload();
    onChanged();
  });
  if (detail.error) return <ErrorNotice error={detail.error} />;
  if (!detail.data) return <Loading />;
  const row = detail.data;
  const stops = row.stops ?? [];
  const planned = row.status === "PLANNED";

  const columns: Column<Stop & { id: number }>[] = [
    { key: "id", label: "순서" },
    { key: "shipmentOrderNo", label: "출하지시" },
    {
      key: "pointName",
      label: "배송지",
      render: (s) => `${s.pointName} (${s.pointCode})`,
    },
    { key: "zoneName", label: "권역" },
    { key: "address", label: "주소" },
    {
      key: "unloadNote",
      label: "하차 조건",
      render: (s) => s.unloadNote ?? "—",
    },
    { key: "weightKg", label: "중량", render: (s) => weight(s.weightKg) },
    {
      key: "status",
      label: "상태",
      render: (s) => (
        <Badge tone={STOP_TONE[s.status]}>{STOP_LABEL[s.status]}</Badge>
      ),
    },
    {
      key: "seq",
      label: "관리",
      render: (s) =>
        planned && s.status === "PENDING" ? (
          <button
            type="button"
            className="link-button"
            disabled={send.pending}
            onClick={() =>
              send.send(`/dispatches/${no}/stops/${s.seq}/load`, "POST")
            }
          >
            상차
          </button>
        ) : (
          "—"
        ),
    },
  ];

  return (
    <>
      <dl className="summary">
        <dt>운행일</dt>
        <dd>{row.dispatchOn}</dd>
        <dt>차량</dt>
        <dd>
          {row.vehicleNo} · {OWNERSHIP_LABEL[row.ownership]} ·{" "}
          {weight(row.maxWeightKg)}
        </dd>
        <dt>기사</dt>
        <dd>
          {row.driverName} ({row.driverCode})
        </dd>
        <dt>상태</dt>
        <dd>
          <Badge tone={DISPATCH_TONE[row.status]}>
            {DISPATCH_LABEL[row.status]}
          </Badge>
        </dd>
        <dt>적재</dt>
        <dd>
          {weight(row.weightKg)} · 적재율 {rateText(row)}
        </dd>
        {row.cancelReason && (
          <>
            <dt>취소 사유</dt>
            <dd>{row.cancelReason}</dd>
          </>
        )}
      </dl>
      <DataTable
        rows={stops.map((s) => ({ ...s, id: s.seq }))}
        columns={columns}
        caption="방문"
        offset={0}
        total={stops.length}
        limit={stops.length || 1}
        onPage={() => {}}
      />
      {!!send.error && <ErrorNotice error={send.error} />}
      <div className="form-panel-foot">
        {row.status === "LOADED" && (
          <button
            type="button"
            disabled={send.pending}
            onClick={() => send.send(`/dispatches/${no}/depart`, "POST")}
          >
            출발
          </button>
        )}
        {planned && (
          <span className="muted">
            남은 상차 {row.pendingCount}건 — 다 실으면 출발할 수 있습니다.
          </span>
        )}
        {(planned || row.status === "LOADED") &&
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
                    `/dispatches/${no}/cancel`,
                    "POST",
                    { reason },
                  );
                  if (done) {
                    setCancelling(false);
                    onClose();
                  }
                }}
              >
                배차 취소 확정
              </button>
            </>
          ) : (
            <button
              type="button"
              className="secondary"
              onClick={() => setCancelling(true)}
            >
              배차 취소
            </button>
          ))}
      </div>
    </>
  );
}

export function Dispatches() {
  const [on, setOn] = useState("");
  const [open, setOpen] = useState<string>();
  // 조달 운행은 R-05가 가진다 — 같은 배차가 두 화면에 다른 뜻으로 서지 않게 한다.
  const list = useGet<Dispatch[]>(
    `/dispatches?direction=OUTBOUND${on ? `&on=${on}` : ""}`,
  );
  if (moduleOff(list.error))
    return (
      <EmptyState reason={MODULE_OFF} to="/workspace" action="내 공간으로" />
    );
  if (list.error) return <ErrorNotice error={list.error} />;
  if (!list.data) return <Loading />;
  const rows = list.data.map((d) => ({ ...d, id: d.dispatchNo }));
  const columns: Column<(typeof rows)[number]>[] = [
    { key: "id", label: "배차" },
    { key: "dispatchOn", label: "운행일" },
    { key: "vehicleNo", label: "차량" },
    { key: "driverName", label: "기사" },
    { key: "stopCount", label: "방문" },
    { key: "weightKg", label: "적재 중량", render: (r) => weight(r.weightKg) },
    { key: "loadRate", label: "적재율", render: rateText },
    {
      key: "status",
      label: "상태",
      render: (r) => (
        <Badge tone={DISPATCH_TONE[r.status]}>{DISPATCH_LABEL[r.status]}</Badge>
      ),
    },
    {
      key: "direction",
      label: "관리",
      render: (r) => (
        <button
          type="button"
          className="link-button"
          onClick={() => setOpen(r.dispatchNo)}
        >
          상세
        </button>
      ),
    },
  ];
  return (
    <>
      <PageTitle
        id="R-04"
        title="배차 상세·상차"
        subtitle="방문마다 상차를 확인하고 차를 보냅니다"
        help="tms/r-04"
      />
      <ScreenIntro>
        <p>
          <strong>모든 방문을 실어야 배차가 '상차 완료'</strong>가 됩니다. ERP는
          그 신호를 읽어 출하 확정 대기로 보여 줍니다 —{" "}
          <strong>출하 확정은 사람이 ERP에서</strong> 합니다. 출발한 배차는
          취소할 수 없습니다.
        </p>
      </ScreenIntro>
      <div className="filter-bar">
        <Field
          label="운행일"
          type="date"
          value={on}
          onChange={(event) => setOn(event.target.value)}
        />
        {on && (
          <button
            type="button"
            className="link-button"
            onClick={() => setOn("")}
          >
            전체 보기
          </button>
        )}
      </div>
      {rows.length ? (
        <DataTable
          rows={rows}
          columns={columns}
          caption="배차"
          offset={0}
          total={rows.length}
          limit={rows.length}
          onPage={() => {}}
        />
      ) : (
        <EmptyState
          reason="배차가 없습니다."
          action="배차 계획 짜기"
          to="/tms/dispatch-plan"
        />
      )}
      {open && (
        <DetailPanel
          title={`${open} 상세`}
          wide
          onClose={() => setOpen(undefined)}
        >
          <DispatchDetail
            no={open}
            onChanged={list.reload}
            onClose={() => setOpen(undefined)}
          />
        </DetailPanel>
      )}
    </>
  );
}
