// R-01 배송 현황판 (DSN-23 F51) · R-14 운송 지표 (F52).
// 둘 다 **아무것도 저장하지 않는 조회**다. 원천이 꺼져 있으면 숫자를 지어내지 않고
// "모름"이라고 적는다 — 0%와 '모른다'는 다른 말이다.
import { useState } from "react";
import {
  Badge,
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
import { moduleOff, useGet } from "./hooks";
import {
  DIRECTION_LABEL,
  DISPATCH_LABEL,
  DISPATCH_TONE,
  MODULE_OFF,
  money,
  STOP_LABEL,
  thisMonth,
  today,
  type DispatchStatus,
  type StopStatus,
} from "./common";

type Running = {
  dispatchNo: string;
  direction: "OUTBOUND" | "INBOUND";
  status: DispatchStatus;
  vehicleNo: string;
  driverName: string;
  stopCount: number;
  finishedCount: number;
};
type BoardBody = {
  on: string;
  dispatches: Record<DispatchStatus, number>;
  stops: Record<StopStatus, number>;
  running: Running[];
};
type Metrics = {
  month: string;
  dispatchCount: number;
  finishedCount: number;
  deliveredCount: number;
  partialCount: number;
  failedCount: number;
  onTimeRate: string | null;
  freightAmount: string;
  averageLoadRate: string | null;
  leadTime: { hours: string | null; known: boolean; count: number };
  salesAmount: string | null;
  freightToSales: string | null;
  salesKnown: boolean;
};

const percent = (value: string | null) =>
  value === null ? "계산 불가" : `${value}%`;

export function Board() {
  const [on, setOn] = useState(today());
  const body = useGet<BoardBody>(`/board?on=${on}`);
  if (moduleOff(body.error))
    return (
      <EmptyState reason={MODULE_OFF} to="/workspace" action="내 공간으로" />
    );
  if (body.error) return <ErrorNotice error={body.error} retry={body.reload} />;
  if (!body.data) return <Loading />;
  const data = body.data;
  const runs = data.dispatches;
  const rows = data.running.map((r) => ({ ...r, id: r.dispatchNo }));
  const columns: Column<(typeof rows)[number]>[] = [
    { key: "id", label: "배차" },
    {
      key: "direction",
      label: "방향",
      render: (r) => DIRECTION_LABEL[r.direction],
    },
    { key: "vehicleNo", label: "차량" },
    { key: "driverName", label: "기사" },
    {
      key: "finishedCount",
      label: "방문",
      render: (r) => `${r.finishedCount} / ${r.stopCount}`,
    },
    {
      key: "status",
      label: "상태",
      render: (r) => (
        <Badge tone={DISPATCH_TONE[r.status]}>{DISPATCH_LABEL[r.status]}</Badge>
      ),
    },
  ];
  return (
    <>
      <PageTitle
        id="R-01"
        title="배송 현황판"
        subtitle="고른 날의 배차와 방문이 어디까지 갔는지 봅니다"
        help="tms/r-01"
        actions={
          <button type="button" className="secondary" onClick={body.reload}>
            새로 고침
          </button>
        }
      />
      <ScreenIntro>
        <p>
          <strong>운행일 기준 하루</strong>입니다. 취소한 배차와 방문은 세지
          않습니다. 아직 가는 중인 운행만 아래 표에 남습니다 — 끝난 운행은 R-04,
          조달은 R-05에서 봅니다.
        </p>
      </ScreenIntro>
      <div className="filter-bar">
        <Field
          label="운행일"
          type="date"
          value={on}
          onChange={(event) => setOn(event.target.value)}
        />
      </div>
      <div className="kpi-grid">
        <StatTile
          label="오늘 배차"
          value={String(
            runs.PLANNED + runs.LOADED + runs.DEPARTED + runs.COMPLETED,
          )}
          unit="건"
          note={`취소 ${runs.CANCELLED}건은 빼고 셉니다`}
        />
        <StatTile
          label="상차 전"
          value={String(runs.PLANNED)}
          unit="건"
          note="방문을 다 실으면 떠납니다"
        />
        <StatTile
          label="운행 중"
          value={String(runs.LOADED + runs.DEPARTED)}
          unit="건"
          note={`상차 완료 ${runs.LOADED} · 출발 ${runs.DEPARTED}`}
        />
        <StatTile
          label="운행 완료"
          value={String(runs.COMPLETED)}
          unit="건"
          note="운임은 이때 생깁니다"
        />
      </div>
      <div className="kpi-grid">
        <StatTile
          label="인수"
          value={String(data.stops.DELIVERED)}
          unit="곳"
          note="받은 사람 이름이 적혀 있습니다"
        />
        <StatTile
          label="부분 인수"
          value={String(data.stops.PARTIAL)}
          unit="곳"
          note="덜 간 것이 메모에 있습니다"
        />
        <StatTile
          label="실패"
          value={String(data.stops.FAILED)}
          unit="곳"
          note="그 출하지시는 다시 배차할 수 있습니다"
        />
        <StatTile
          label="남은 방문"
          value={String(
            data.stops.PENDING + data.stops.LOADED + data.stops.ARRIVED,
          )}
          unit="곳"
          note={`${STOP_LABEL.PENDING} ${data.stops.PENDING} · ${STOP_LABEL.LOADED} ${data.stops.LOADED} · ${STOP_LABEL.ARRIVED} ${data.stops.ARRIVED}`}
        />
      </div>
      {rows.length ? (
        <DataTable
          rows={rows}
          columns={columns}
          caption="아직 가는 중인 운행"
          offset={0}
          total={rows.length}
          limit={rows.length}
          onPage={() => {}}
        />
      ) : (
        <p className="notice">이 날 아직 가는 중인 운행이 없습니다.</p>
      )}
    </>
  );
}

export function Metrics() {
  const [month, setMonth] = useState(thisMonth());
  const body = useGet<Metrics>(`/metrics?month=${month}`);
  if (moduleOff(body.error))
    return (
      <EmptyState reason={MODULE_OFF} to="/workspace" action="내 공간으로" />
    );
  if (body.error) return <ErrorNotice error={body.error} retry={body.reload} />;
  if (!body.data) return <Loading />;
  const data = body.data;
  return (
    <>
      <PageTitle
        id="R-14"
        title="운송 지표"
        subtitle="한 달 운송을 네 가지로 봅니다"
        help="tms/r-14"
      />
      <ScreenIntro>
        <p>
          <strong>약속 시각 칸이 없으므로 정시는 '운행일 안에 인수'</strong>
          입니다. 원천이 꺼져 있거나 잴 것이 없으면{" "}
          <strong>0%가 아니라 "계산 불가"</strong>로 적습니다 — 0%는 "하나도 못
          했다"는 뜻이라 거짓말이 됩니다.
        </p>
      </ScreenIntro>
      <div className="filter-bar">
        <Field
          label="월"
          type="month"
          value={month}
          onChange={(event) => setMonth(event.target.value)}
        />
      </div>
      <div className="kpi-grid">
        <StatTile
          label="정시 배송률"
          value={percent(data.onTimeRate)}
          note={`끝난 방문 ${data.finishedCount}곳 · 인수 ${data.deliveredCount} · 부분 ${data.partialCount} · 실패 ${data.failedCount}`}
        />
        <StatTile
          label="평균 적재율"
          value={percent(data.averageLoadRate)}
          note="완료한 출하 운행의 실은 중량 ÷ 차량 한도"
        />
        <StatTile
          label="평균 리드타임"
          value={
            data.leadTime.hours === null
              ? data.leadTime.known
                ? "잴 것 없음"
                : "모름"
              : `${data.leadTime.hours}시간`
          }
          note={
            data.leadTime.known
              ? `피킹 완료 → 인수, ${data.leadTime.count}건`
              : "WMS를 사용하지 않아 피킹 시각을 모릅니다"
          }
        />
        <StatTile
          label="매출 대비 운송비"
          value={
            data.freightToSales === null
              ? "계산 불가"
              : `${data.freightToSales}%`
          }
          note={
            data.salesKnown
              ? `운송비 ${money(data.freightAmount)} ÷ 매출 ${money(data.salesAmount ?? "0")}`
              : "ERP를 사용하지 않아 매출을 모릅니다"
          }
        />
      </div>
      <div className="kpi-grid">
        <StatTile
          label="배차"
          value={String(data.dispatchCount)}
          unit="건"
          note="취소는 빼고 셉니다"
        />
        <StatTile
          label="운송비"
          value={money(data.freightAmount)}
          note="출하·조달을 합친 그 달 운행 비용"
        />
      </div>
    </>
  );
}
