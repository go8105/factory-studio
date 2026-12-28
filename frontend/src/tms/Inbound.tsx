// R-05 조달 운송 — 공급처에서 싣고 공장으로 들어오는 운행 (DSN-23 F41·Q6).
// **공장 게이트 도착 = 운행 완료**다. 방문(상차)은 공급처에서 일어나므로, 차가 들어온 때는
// 그 운행이 끝난 때다. WMS가 그 시각을 입고 예정의 도착으로 읽는다.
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
  useDiscardGuard,
  FormPanel,
  type Column,
} from "../shared/components";
import { useApiLists, useApiSend } from "../shared/hooks";
import { moduleOff, useGet } from "./hooks";
import {
  DISPATCH_LABEL,
  DISPATCH_TONE,
  MODULE_OFF,
  RefSelect,
  STOP_LABEL,
  STOP_TONE,
  TMS,
  today,
  type Dispatch,
  type Driver,
  type InboundCandidates,
  type Stop,
  type Vehicle,
} from "./common";

type Draft = { pickupPointCode: string; poNo: string; inboundNoticeNo: string };
const EMPTY: Draft = { pickupPointCode: "", poNo: "", inboundNoticeNo: "" };

function Detail({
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
    {
      key: "pointName",
      label: "상차지",
      render: (s) => `${s.pointName} (${s.pointCode})`,
    },
    { key: "address", label: "주소" },
    { key: "poNo", label: "발주", render: (s) => s.poNo ?? "—" },
    {
      key: "inboundNoticeNo",
      label: "입고 예정",
      render: (s) => s.inboundNoticeNo ?? "—",
    },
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
          {row.vehicleNo} · {row.driverName} ({row.driverCode})
        </dd>
        <dt>상태</dt>
        <dd>
          <Badge tone={DISPATCH_TONE[row.status]}>
            {DISPATCH_LABEL[row.status]}
          </Badge>
        </dd>
        {row.completedAt && (
          <>
            <dt>공장 도착</dt>
            <dd>{new Date(row.completedAt).toLocaleString("ko-KR")}</dd>
          </>
        )}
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
        caption="상차지 방문"
        offset={0}
        total={stops.length}
        limit={stops.length || 1}
        onPage={() => {}}
      />
      {!!send.error && <ErrorNotice error={send.error} />}
      <div className="form-panel-foot">
        {planned && (
          <span className="muted">
            남은 상차 {row.pendingCount}건 — 다 실으면 출발할 수 있습니다.
          </span>
        )}
        {row.status === "LOADED" && (
          <button
            type="button"
            disabled={send.pending}
            onClick={() => send.send(`/dispatches/${no}/depart`, "POST")}
          >
            출발
          </button>
        )}
        {row.status === "DEPARTED" && (
          <button
            type="button"
            disabled={send.pending}
            onClick={() =>
              send.send(`/dispatches/${no}/arrive-at-plant`, "POST")
            }
          >
            공장 도착
          </button>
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

export function Inbound() {
  const [open, setOpen] = useState<string>();
  const [panel, setPanel] = useState(false);
  const [on, setOn] = useState(today());
  const [vehicleId, setVehicleId] = useState<number | null>(null);
  const [driverId, setDriverId] = useState<number | null>(null);
  const [stops, setStops] = useState<Draft[]>([EMPTY]);
  const list = useGet<Dispatch[]>("/inbound-dispatches");
  const source = useGet<InboundCandidates>("/inbound-candidates");
  const refs = useApiLists<
    [Vehicle[], Driver[], { code: string; name: string }[]]
  >(TMS, [
    "/vehicles?limit=200",
    "/drivers?limit=200",
    "/delivery-points?limit=200",
  ]);
  const send = useApiSend(TMS, () => {
    list.reload();
    source.reload();
  });
  const dirty = stops.some((s) => s.pickupPointCode || s.poNo);
  const guard = useDiscardGuard(panel && dirty);

  if (moduleOff(list.error))
    return (
      <EmptyState reason={MODULE_OFF} to="/workspace" action="내 공간으로" />
    );
  if (list.error) return <ErrorNotice error={list.error} />;
  if (!list.data || !refs.data) return <Loading />;

  const [vehicles, drivers, points] = refs.data;
  const free = (source.data?.orders ?? []).filter((o) => !o.dispatchNo);
  const freeNotices = (source.data?.notices ?? []).filter((n) => !n.dispatchNo);
  const rows = list.data.map((d) => ({ ...d, id: d.dispatchNo }));

  function close() {
    setPanel(false);
    setStops([EMPTY]);
    setVehicleId(null);
    setDriverId(null);
  }

  function setStop(index: number, patch: Partial<Draft>) {
    setStops(stops.map((s, i) => (i === index ? { ...s, ...patch } : s)));
  }

  const columns: Column<(typeof rows)[number]>[] = [
    { key: "id", label: "배차" },
    { key: "dispatchOn", label: "운행일" },
    { key: "vehicleNo", label: "차량" },
    { key: "driverName", label: "기사" },
    { key: "stopCount", label: "상차지" },
    {
      key: "completedAt",
      label: "공장 도착",
      render: (r) =>
        r.completedAt ? new Date(r.completedAt).toLocaleString("ko-KR") : "—",
    },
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
        id="R-05"
        title="조달 운송"
        subtitle="공급처에서 싣고 공장으로 들어오는 운행입니다"
        help="tms/r-05"
        actions={
          <button
            type="button"
            aria-pressed={panel}
            onClick={() =>
              guard.guard(() => (panel ? close() : setPanel(true)))
            }
          >
            조달 배차 만들기
          </button>
        }
      />
      <ScreenIntro>
        <p>
          <strong>공장 게이트 도착이 곧 운행 완료</strong>입니다. 방문은
          공급처에서 싣는 일이라, 차가 공장에 들어온 때가 그 운행이 끝난
          때입니다.{" "}
          <strong>WMS가 그 시각을 입고 예정의 도착으로 읽습니다</strong> — TMS는
          WMS를 바꾸지 않습니다.
        </p>
      </ScreenIntro>
      {source.data?.sourceOff === "erp" && (
        <p className="notice">
          ERP를 사용하지 않도록 설정해 발주를 읽을 수 없습니다. 입고 예정
          번호만으로도 배차할 수 있습니다.
        </p>
      )}
      {source.data && !source.data.noticesKnown && (
        <p className="notice">
          WMS를 사용하지 않아 입고 예정을 <strong>모릅니다</strong> — 없다는
          뜻이 아닙니다.
        </p>
      )}
      {rows.length ? (
        <DataTable
          rows={rows}
          columns={columns}
          caption="조달 배차"
          offset={0}
          total={rows.length}
          limit={rows.length}
          onPage={() => {}}
        />
      ) : (
        <EmptyState
          reason="조달 배차가 없습니다. 패널을 열어 상차지와 발주를 고르세요."
          action="조달 배차 만들기"
          onAction={() => setPanel(true)}
        />
      )}
      {panel && (
        <FormPanel
          title="조달 배차 만들기"
          wide
          guard={guard}
          onClose={close}
          onSubmit={async (event) => {
            event.preventDefault();
            const done = await send.send("/inbound-dispatches", "POST", {
              dispatchOn: on,
              vehicleId,
              driverId,
              stops: stops
                .filter((s) => s.pickupPointCode)
                .map((s) => ({
                  pickupPointCode: s.pickupPointCode,
                  poNo: s.poNo || null,
                  inboundNoticeNo: s.inboundNoticeNo || null,
                })),
            });
            if (done) close();
          }}
          actions={
            <button type="submit" disabled={send.pending || !vehicleId}>
              조달 배차 저장
            </button>
          }
        >
          <Field
            label="운행일"
            type="date"
            value={on}
            onChange={(event) => setOn(event.target.value)}
          />
          <RefSelect
            label="차량"
            value={vehicleId}
            rows={vehicles
              .filter((v) => v.isActive)
              .map((v) => ({ id: v.id, code: v.vehicleNo, name: v.vehicleNo }))}
            blank="차량을 고르세요"
            onChange={setVehicleId}
          />
          <RefSelect
            label="기사"
            value={driverId}
            rows={drivers.filter((d) => d.isActive)}
            blank="기사를 고르세요"
            onChange={setDriverId}
          />
          {stops.map((stop, index) => (
            <fieldset key={index} className="section-block">
              <legend>{index + 1}번 상차지</legend>
              <label className="field">
                상차지
                <select
                  value={stop.pickupPointCode}
                  aria-label={`${index + 1}번 상차지`}
                  onChange={(event) =>
                    setStop(index, { pickupPointCode: event.target.value })
                  }
                >
                  <option value="">고르세요</option>
                  {points.map((p) => (
                    <option key={p.code} value={p.code}>
                      {p.name} ({p.code})
                    </option>
                  ))}
                </select>
              </label>
              <label className="field">
                발주
                <select
                  value={stop.poNo}
                  aria-label={`${index + 1}번 발주`}
                  onChange={(event) => {
                    const po = free.find((o) => o.poNo === event.target.value);
                    setStop(index, {
                      poNo: event.target.value,
                      // 그 거래처의 상차지가 있으면 같이 채운다. 사람이 바꿀 수 있다.
                      ...(po?.pickupPointCode && !stop.pickupPointCode
                        ? { pickupPointCode: po.pickupPointCode }
                        : {}),
                    });
                  }}
                >
                  <option value="">없음</option>
                  {free.map((o) => (
                    <option key={o.poNo} value={o.poNo}>
                      {o.poNo} · {o.partnerName}
                    </option>
                  ))}
                </select>
              </label>
              <label className="field">
                입고 예정
                <select
                  value={stop.inboundNoticeNo}
                  aria-label={`${index + 1}번 입고 예정`}
                  onChange={(event) =>
                    setStop(index, { inboundNoticeNo: event.target.value })
                  }
                >
                  <option value="">없음</option>
                  {freeNotices.map((n) => (
                    <option key={n.noticeNo} value={n.noticeNo}>
                      {n.noticeNo} · {n.expectedOn ?? "예정일 없음"}
                    </option>
                  ))}
                </select>
              </label>
            </fieldset>
          ))}
          <button
            type="button"
            className="secondary"
            onClick={() => setStops([...stops, EMPTY])}
          >
            상차지 추가
          </button>
          {!!send.error && <ErrorNotice error={send.error} />}
          <p className="muted">
            방문마다 <strong>발주나 입고 예정 중 하나는 있어야</strong> 합니다.
            WMS가 차량·도착을 보려면 입고 예정 번호가 필요합니다.
          </p>
        </FormPanel>
      )}
      {open && (
        <DetailPanel
          title={`${open} 상세`}
          wide
          onClose={() => setOpen(undefined)}
        >
          <Detail
            no={open}
            onChanged={list.reload}
            onClose={() => setOpen(undefined)}
          />
        </DetailPanel>
      )}
    </>
  );
}
