import { useState, type FormEvent } from "react";
import {
  Badge,
  DataTable,
  EmptyState,
  ErrorNotice,
  Field,
  FormPanel,
  Loading,
  PageTitle,
  type Column,
  useDiscardGuard,
} from "../shared/components";
import {
  fieldErrors,
  ITEMS,
  labels,
  ModuleOff,
  moduleOff,
  PARTNERS,
  qty,
  useLists,
  useSend,
  won,
  type Item,
  type Partner,
} from "./common";
import {
  byShipOrder,
  DELIVERY_LABEL,
  DELIVERY_TONE,
  FAIL_LABEL,
  type ShipOrder,
  type TransportDeliveries,
} from "./ShipmentOrders";

type ShipmentLine = {
  id: number;
  shipmentOrderLineId: number;
  packingNo: string | null;
  shippedQty: string;
  itemId: number;
  shippedUom: string;
};
type Shipment = {
  id: number;
  shipmentNo: string;
  shipmentOrderId: number;
  shipOrderNo: string;
  orderNo: string;
  partnerId: number;
  shippedAt: string;
  salesRecordId: number | null;
  supplyAmount: string | null;
  taxAmount: string | null;
  totalAmount: string | null;
  lines: ShipmentLine[];
};

export function Shipments() {
  const { data, error, reload } = useLists<
    [Shipment[], ShipOrder[], Partner[], Item[], TransportDeliveries]
  >([
    "/shipments",
    "/shipment-orders",
    PARTNERS,
    ITEMS,
    "/transport-deliveries",
  ]);
  const { send, pending, error: saveError, setError } = useSend(reload);
  const [selectedId, setSelectedId] = useState<number>();
  const [panelOpen, setPanelOpen] = useState(false);
  const [create, setCreate] = useState({ shipmentNo: "", shipmentOrderId: 0 });
  const [packing, setPacking] = useState<Record<number, string>>({});
  const [troubleOnly, setTroubleOnly] = useState(false);

  const [shipments, shipOrders, partners, items, deliveries] = data ?? [
    undefined,
    [],
    [],
    [],
    undefined,
  ];
  // 배송은 TMS가 적는다. ERP는 읽기만 하고 매출 취소·반품은 사람이 고른다(DSN-23 Q1).
  const delivered = byShipOrder(deliveries?.rows ?? []);
  // 손댈 거리 = 부분 인수·실패. 인수 완료와 '아직 결과 없음'은 가린다.
  const rows = (shipments ?? []).filter((s) => {
    const done = delivered.get(s.shipOrderNo);
    return !troubleOnly || (done != null && done.status !== "DELIVERED");
  });
  const name = labels(partners, items);
  const errors = fieldErrors(saveError);
  const selected = shipments?.find((s) => s.id === selectedId);
  const open = shipOrders.filter((s) => s.status === "open");
  const target = open.find((s) => s.id === create.shipmentOrderId);

  const dirty =
    panelOpen &&
    (create.shipmentNo !== "" ||
      create.shipmentOrderId !== 0 ||
      Object.values(packing).some((v) => v !== ""));
  const guard = useDiscardGuard(dirty);

  if (moduleOff(error)) return <ModuleOff />;

  function openCreate() {
    setError(undefined);
    setCreate({ shipmentNo: "", shipmentOrderId: 0 });
    setPacking({});
    setPanelOpen(true);
  }

  function closeCreate() {
    setPanelOpen(false);
    setCreate({ shipmentNo: "", shipmentOrderId: 0 });
    setPacking({});
    setError(undefined);
  }

  // 저장 직후에는 방금 저장한 폼이 아직 '변경됨'으로 보이므로 가드 없이 고른다(UI-02 검토).
  function choose(id: number | undefined) {
    setSelectedId(id);
    setError(undefined);
  }
  function select(id: number | undefined) {
    guard.guard(() => choose(id));
  }

  async function submit(event: FormEvent) {
    event.preventDefault();
    if (pending || !target) return;
    const created = await send<Shipment>("/shipments", "POST", {
      shipmentNo: create.shipmentNo.trim().toUpperCase(),
      shipmentOrderId: target.id,
      lines: target.lines.map((l) => ({
        shipmentOrderLineId: l.id,
        packingNo: (packing[l.id] ?? "").trim() || null,
      })),
    });
    if (created) {
      setCreate({ shipmentNo: "", shipmentOrderId: 0 });
      setPacking({});
      setPanelOpen(false);
      choose(created.id);
    }
  }

  const columns: Column<Shipment>[] = [
    { key: "shipmentNo", label: "출하번호" },
    {
      key: "id",
      label: "관리",
      render: (r) => (
        <button
          type="button"
          className="link-button"
          aria-pressed={r.id === selectedId}
          onClick={() => select(r.id)}
        >
          명세 {r.lines.length}
        </button>
      ),
    },
    { key: "shipOrderNo", label: "출하지시" },
    { key: "orderNo", label: "수주" },
    {
      key: "partnerId",
      label: "거래처",
      render: (r) => name.partner(r.partnerId),
    },
    {
      key: "shippedAt",
      label: "출하 시각",
      render: (r) => new Date(r.shippedAt).toLocaleString(),
    },
    {
      key: "totalAmount",
      label: "매출(합계)",
      render: (r) => (r.totalAmount ? won(r.totalAmount) : "-"),
    },
    {
      key: "shipmentOrderId",
      label: "배송",
      render: (r) => {
        const done = delivered.get(r.shipOrderNo);
        // 꺼진 TMS는 '아직 안 갔다'가 아니라 '모른다'다.
        if (!done) return deliveries?.sourceOff ? "모름" : "-";
        const why = done.failReason
          ? ` (${FAIL_LABEL[done.failReason] ?? done.failReason})`
          : "";
        return (
          <>
            <Badge tone={DELIVERY_TONE[done.status]}>
              {DELIVERY_LABEL[done.status] + why}
            </Badge>{" "}
            {done.receiverName ?? done.note ?? done.vehicleNo}
          </>
        );
      },
    },
  ];
  const lineColumns: Column<ShipmentLine>[] = [
    { key: "itemId", label: "품목", render: (r) => name.item(r.itemId) },
    {
      key: "shippedQty",
      label: "출하 수량",
      render: (r) => `${qty(r.shippedQty)} ${r.shippedUom}`,
    },
    {
      key: "packingNo",
      label: "패킹번호",
      render: (r) => r.packingNo ?? "-",
    },
  ];
  const draftColumns: Column<ShipOrder["lines"][number]>[] = [
    { key: "itemId", label: "품목", render: (r) => name.item(r.itemId) },
    {
      key: "orderQty",
      label: "출하 수량",
      render: (r) => `${qty(r.orderQty)} ${r.unit}`,
    },
    {
      key: "id",
      label: "패킹번호 (선택)",
      render: (r) => (
        <input
          aria-label={`${r.lineNo}행 패킹번호`}
          maxLength={40}
          placeholder="예: PL-0101"
          value={packing[r.id] ?? ""}
          onChange={(e) => setPacking({ ...packing, [r.id]: e.target.value })}
        />
      ),
    },
  ];

  return (
    <div className="page-fill">
      <PageTitle
        id="E-06"
        title="출하"
        subtitle="출하지시를 출하 확정하고, 같은 순간 매출을 인식합니다"
        help="erp/e-06"
        actions={
          <>
            <label className="inline-check">
              <input
                type="checkbox"
                checked={troubleOnly}
                onChange={(e) => setTroubleOnly(e.target.checked)}
              />
              배송 문제만
            </label>
            <button
              type="button"
              aria-pressed={panelOpen}
              onClick={() =>
                guard.guard(() => (panelOpen ? closeCreate() : openCreate()))
              }
            >
              출하 확정
            </button>
          </>
        }
      />
      <p className="muted">
        MES와 독립이므로 패킹번호는 직접 입력합니다(선택). 실제 운영에서는
        인터페이스로 연계합니다. 오타를 막을 수 없고, ERP 안에서 이미 출하한
        번호만 거부합니다. 품목·수량만으로도 출하가 성립하며, 확정하면 매출과
        매출채권이 함께 생깁니다.
      </p>
      <ErrorNotice error={Object.keys(errors).length ? undefined : saveError} />
      <ErrorNotice error={error} retry={reload} />
      {!shipments ? (
        !error && <Loading />
      ) : (
        <div className="split-view fill">
          <section className="fill">
            <div className="section-block">
              <DataTable
                rows={rows}
                columns={columns}
                caption="출하 목록"
                offset={0}
                total={rows.length}
                limit={rows.length || 1}
                onPage={() => undefined}
                empty={
                  troubleOnly ? (
                    <EmptyState
                      reason="부분 인수·실패한 배송이 없습니다. 결과는 TMS 기사 화면(R-07)에서 들어옵니다."
                      action="전체 보기"
                      onAction={() => setTroubleOnly(false)}
                    />
                  ) : (
                    <EmptyState
                      reason="출하 이력이 없습니다. 패널을 열어 미출하 지시를 출하하세요."
                      action="출하 확정"
                      onAction={() => guard.guard(openCreate)}
                    />
                  )
                }
              />
            </div>

            {selected && (
              <section className="section-block" aria-label="출하 명세">
                <div className="section-heading">
                  <h2>{selected.shipmentNo} 명세</h2>
                </div>
                <p className="muted">
                  매출: 공급가액 {won(selected.supplyAmount ?? "0")} · 세액{" "}
                  {won(selected.taxAmount ?? "0")} · 합계{" "}
                  {won(selected.totalAmount ?? "0")}
                </p>
                <DataTable
                  rows={selected.lines}
                  columns={lineColumns}
                  caption={`${selected.shipmentNo} 출하 명세`}
                  offset={0}
                  total={selected.lines.length}
                  limit={selected.lines.length || 1}
                  onPage={() => undefined}
                />
              </section>
            )}
          </section>

          {panelOpen && (
            <FormPanel
              title="출하 확정"
              guard={guard}
              onClose={() => guard.guard(closeCreate)}
              onSubmit={(e) => void submit(e)}
              actions={
                <>
                  <button
                    type="submit"
                    disabled={pending || !target}
                    aria-busy={pending}
                  >
                    출하 확정
                  </button>
                  <button
                    type="button"
                    className="secondary"
                    onClick={() => guard.guard(closeCreate)}
                  >
                    취소
                  </button>
                </>
              }
            >
              <Field
                label="출하번호"
                value={create.shipmentNo}
                required
                maxLength={40}
                placeholder="예: SH-0101"
                error={errors.shipmentNo}
                onChange={(e) =>
                  setCreate({
                    ...create,
                    shipmentNo: e.target.value.toUpperCase(),
                  })
                }
              />
              <div className="field">
                <label htmlFor="shipment-order">출하지시</label>
                <select
                  id="shipment-order"
                  value={create.shipmentOrderId || ""}
                  onChange={(e) => {
                    setCreate({
                      ...create,
                      shipmentOrderId: Number(e.target.value),
                    });
                    setPacking({});
                  }}
                >
                  <option value="">미출하 지시 선택</option>
                  {open.map((s) => (
                    <option key={s.id} value={s.id}>
                      {s.shipOrderNo} · {s.orderNo} ·{" "}
                      {name.partner(s.partnerId)}
                    </option>
                  ))}
                </select>
              </div>
              {target && (
                <DataTable
                  rows={target.lines}
                  columns={draftColumns}
                  caption={`${target.shipOrderNo} 출하 명세`}
                  offset={0}
                  total={target.lines.length}
                  limit={target.lines.length || 1}
                  onPage={() => undefined}
                />
              )}
              {errors.lines && <p className="notice">{errors.lines}</p>}
            </FormPanel>
          )}
        </div>
      )}
    </div>
  );
}
