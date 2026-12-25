// R-03 배차 계획 — 차량 한 대의 하루 운행을 짠다 (UI-03 W 패턴, DSN-23 F12·F13·Q3).
// 사람이 고르고 순서를 정한다. **자동 배차는 범위 밖**이다(F15 제외).
// 적재율은 중량만 본다(D1 — 품목 부피를 가진 곳이 없다).
import { useState, type FormEvent } from "react";
import { useNavigate } from "react-router-dom";
import {
  Badge,
  DataTable,
  EmptyState,
  ErrorNotice,
  Field,
  Loading,
  PageTitle,
  ScreenIntro,
  type Column,
} from "../shared/components";
import { useApiSend } from "../shared/hooks";
import { loadWeight, picking } from "./Candidates";
import { fieldErrors, moduleOff, useGet } from "./hooks";
import {
  MODULE_OFF,
  OWNERSHIP_LABEL,
  TMS,
  today,
  weight,
  type Candidate,
  type Candidates,
  type Driver,
  type Vehicle,
} from "./common";

type Chosen = Candidate & { id: string };

/** 고른 방문의 중량 합과 '모르는 줄이 있는가'. 모르는 줄은 0으로 세고 사실만 알린다. */
function totals(rows: Chosen[]) {
  return {
    kg: rows.reduce((sum, r) => sum + Number(r.weightKg), 0),
    unknown: rows.some((r) => r.weightUnknown),
    unpicked: rows.filter((r) => r.pickingKnown && !r.pickedAt).length,
    noPoint: rows.filter((r) => !r.deliveryPointCode).length,
  };
}

export function Plan() {
  const navigate = useNavigate();
  const source = useGet<Candidates>("/dispatch-candidates");
  const vehicleList = useGet<Vehicle[]>("/vehicles?active=true");
  const driverList = useGet<Driver[]>("/drivers?active=true");
  const [on, setOn] = useState(today());
  const [vehicleId, setVehicleId] = useState("");
  const [driverId, setDriverId] = useState("");
  const [order, setOrder] = useState<string[]>([]);
  const send = useApiSend(TMS, () => {});

  if (moduleOff(source.error))
    return (
      <EmptyState reason={MODULE_OFF} to="/workspace" action="내 공간으로" />
    );
  if (source.error) return <ErrorNotice error={source.error} />;
  if (!source.data || !vehicleList.data || !driverList.data) return <Loading />;

  const free = source.data.rows.filter((r) => !r.dispatchNo);
  const byNo = new Map(free.map((r) => [r.shipmentOrderNo, r]));
  const chosen: Chosen[] = order
    .map((no) => byNo.get(no))
    .filter((r): r is Candidate => !!r)
    .map((r) => ({ ...r, id: r.shipmentOrderNo }));
  const sum = totals(chosen);
  const vehicle = vehicleList.data.find((v) => String(v.id) === vehicleId);
  const rate =
    vehicle && sum.kg > 0
      ? Math.round((sum.kg / Number(vehicle.maxWeightKg)) * 1000) / 10
      : null;
  const errors = fieldErrors(send.error);

  const move = (no: string, by: number) =>
    setOrder((list) => {
      const at = list.indexOf(no);
      const to = at + by;
      if (at < 0 || to < 0 || to >= list.length) return list;
      const next = [...list];
      next.splice(to, 0, ...next.splice(at, 1));
      return next;
    });

  async function submit(event: FormEvent) {
    event.preventDefault();
    const saved = await send.send<{ data: { dispatchNo: string } }>(
      "/dispatches",
      "POST",
      {
        dispatchOn: on,
        vehicleId: Number(vehicleId),
        driverId: Number(driverId),
        stops: chosen.map((r) => ({
          shipmentOrderNo: r.shipmentOrderNo,
          deliveryPointCode: r.deliveryPointCode,
        })),
      },
    );
    if (saved) navigate("/tms/dispatches");
  }

  if (!vehicleList.data.length || !driverList.data.length)
    return (
      <>
        <PageTitle id="R-03" title="배차 계획" help="tms/r-03" />
        <EmptyState
          reason="배차하려면 사용 중인 차량과 기사가 있어야 합니다."
          action="차량·기사 등록"
          to="/tms/vehicles"
        />
      </>
    );

  const columns: Column<Chosen>[] = [
    { key: "id", label: "출하지시" },
    {
      key: "partnerName",
      label: "거래처",
      render: (r) => `${r.partnerName} (${r.partnerCode})`,
    },
    {
      key: "deliveryPointCode",
      label: "배송지",
      render: (r) =>
        r.deliveryPointCode ? (
          `${r.deliveryPointName} (${r.deliveryPointCode})`
        ) : (
          <Badge tone="issue">배송지 없음</Badge>
        ),
    },
    { key: "weightKg", label: "중량", render: loadWeight },
    { key: "pickedAt", label: "피킹", render: picking },
    {
      key: "lines",
      label: "고르기",
      render: (r) => (
        <input
          type="checkbox"
          aria-label={`${r.shipmentOrderNo} 배차에 넣기`}
          checked={order.includes(r.shipmentOrderNo)}
          onChange={(event) =>
            setOrder((list) =>
              event.target.checked
                ? [...list, r.shipmentOrderNo]
                : list.filter((no) => no !== r.shipmentOrderNo),
            )
          }
        />
      ),
    },
  ];
  const chosenColumns: Column<Chosen>[] = [
    {
      key: "lines",
      label: "순서",
      render: (r) => order.indexOf(r.shipmentOrderNo) + 1,
    },
    { key: "id", label: "출하지시" },
    {
      key: "deliveryPointCode",
      label: "배송지",
      render: (r) =>
        `${r.deliveryPointName ?? "—"} (${r.deliveryPointCode ?? "—"})`,
    },
    { key: "weightKg", label: "중량", render: loadWeight },
    {
      key: "partnerCode",
      label: "순서 바꾸기",
      render: (r) => (
        <>
          <button
            type="button"
            className="link-button"
            aria-label={`${r.shipmentOrderNo} 위로`}
            onClick={() => move(r.shipmentOrderNo, -1)}
          >
            위로
          </button>{" "}
          <button
            type="button"
            className="link-button"
            aria-label={`${r.shipmentOrderNo} 아래로`}
            onClick={() => move(r.shipmentOrderNo, 1)}
          >
            아래로
          </button>
        </>
      ),
    },
  ];

  return (
    <>
      <PageTitle
        id="R-03"
        title="배차 계획"
        subtitle="차량 한 대의 하루 운행을 짭니다"
        help="tms/r-03"
      />
      <ScreenIntro>
        <p>
          <strong>사람이 고르고 순서를 정합니다.</strong> 자동 배차·경로
          최적화는 범위 밖입니다. 적재율은 <strong>중량만</strong> 봅니다 — 품목
          부피를 가진 곳이 아직 없습니다. 초과해도 막지 않고 경고만 합니다.
        </p>
      </ScreenIntro>
      <form onSubmit={submit} aria-label="배차 계획">
        <div className="field-row">
          <Field
            label="운행일"
            type="date"
            required
            value={on}
            error={errors.dispatchOn}
            onChange={(event) => setOn(event.target.value)}
          />
          <div className="field">
            <label htmlFor="plan-vehicle">차량</label>
            <select
              id="plan-vehicle"
              value={vehicleId}
              onChange={(event) => setVehicleId(event.target.value)}
            >
              <option value="">고르세요</option>
              {vehicleList.data.map((v) => (
                <option key={v.id} value={v.id}>
                  {v.vehicleNo} · {OWNERSHIP_LABEL[v.ownership]} ·{" "}
                  {weight(v.maxWeightKg)}
                </option>
              ))}
            </select>
            {errors.vehicleId && <small>{errors.vehicleId}</small>}
          </div>
          <div className="field">
            <label htmlFor="plan-driver">기사</label>
            <select
              id="plan-driver"
              value={driverId}
              onChange={(event) => setDriverId(event.target.value)}
            >
              <option value="">고르세요</option>
              {driverList.data.map((d) => (
                <option key={d.id} value={d.id}>
                  {d.name} ({d.code})
                </option>
              ))}
            </select>
            {errors.driverId && <small>{errors.driverId}</small>}
          </div>
        </div>

        <section className="section-block">
          <h3>배차 대상</h3>
          {free.length ? (
            <DataTable
              rows={free.map((r) => ({ ...r, id: r.shipmentOrderNo }))}
              columns={columns}
              caption="배차 대상"
              offset={0}
              total={free.length}
              limit={free.length}
              onPage={() => {}}
            />
          ) : (
            <EmptyState
              reason="배차할 수 있는 출하지시가 없습니다."
              action="배차 대상 보기"
              to="/tms/dispatch-candidates"
            />
          )}
        </section>

        <section className="section-block">
          <h3>이 차에 실을 것 {chosen.length}건</h3>
          {chosen.length ? (
            <DataTable
              rows={chosen}
              columns={chosenColumns}
              caption="방문 순서"
              offset={0}
              total={chosen.length}
              limit={chosen.length}
              onPage={() => {}}
            />
          ) : (
            <p className="muted">위에서 출하지시를 고르세요.</p>
          )}
          <p role="status">
            적재 중량 {weight(String(sum.kg))}
            {vehicle ? ` / ${weight(vehicle.maxWeightKg)}` : ""} ·{" "}
            {rate === null ? (
              <strong>적재율 계산 불가</strong>
            ) : (
              <>
                적재율 <strong>{rate}%</strong>
              </>
            )}
          </p>
          {rate !== null && rate > 100 && (
            <p role="alert" className="notice">
              적재 한도를 넘었습니다. 그래도 배차할 수 있지만 차가 다 싣지
              못합니다.
            </p>
          )}
          {sum.unknown && (
            <p role="alert" className="notice">
              단위 중량을 모르는 품목이 있어 적재율이 실제보다 낮게 나옵니다.
            </p>
          )}
          {sum.unpicked > 0 && (
            <p role="alert" className="notice">
              피킹하지 않은 출하지시가 {sum.unpicked}건 있습니다. 상차 전에
              창고에서 피킹을 마쳐야 합니다.
            </p>
          )}
        </section>

        {!!send.error && <ErrorNotice error={send.error} />}
        <div className="form-panel-foot">
          <button
            type="submit"
            disabled={
              send.pending ||
              !chosen.length ||
              !vehicleId ||
              !driverId ||
              sum.noPoint > 0
            }
          >
            배차 저장
          </button>
          {sum.noPoint > 0 && (
            <span className="muted">
              배송지가 없는 출하지시가 있습니다. R-12에서 그 거래처의 배송지를
              먼저 등록하세요.
            </span>
          )}
        </div>
      </form>
    </>
  );
}
