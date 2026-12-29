// FS-019c E-05 출하지시 · E-06 출하. 검증 항목별로 테스트를 나눈다.
import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { expect, it } from "vitest";
import { mount } from "./test-support";

const E = "/api/v1/erp";
const list = (data: unknown[]) => ({ status: 200, body: { data } });
const order = {
  id: 5,
  orderNo: "SO-0005",
  partnerId: 1,
  orderedOn: "2026-09-10",
  dueOn: "2026-09-30",
  status: "shipping",
  quotationId: null,
  quoteNo: null,
  quoteRevisionNo: null,
  shipmentOrderCount: 1,
  totalAmount: "12000",
  lines: [
    {
      id: 51,
      lineNo: 1,
      itemId: 2,
      orderQty: "10.000",
      unit: "EA",
      unitPrice: "1200.0000",
      amount: "12000",
      instructedQty: "6.000",
      shippedQty: "0",
    },
  ],
};
const shipOrder = (status = "open") => ({
  id: 9,
  shipOrderNo: "SH-O-0009",
  salesOrderId: 5,
  orderNo: "SO-0005",
  partnerId: 1,
  orderedOn: "2026-09-20",
  status,
  cancelReason: null,
  shipmentId: null,
  shipmentNo: null,
  lines: [
    {
      id: 91,
      salesOrderLineId: 51,
      orderQty: "6.000",
      lineNo: 1,
      itemId: 2,
      unit: "EA",
    },
  ],
});
const postBody = (fetcher: ReturnType<typeof mount>) => {
  const call = fetcher.mock.calls.find(([, init]) => init?.method === "POST")!;
  return { url: String(call[0]), body: JSON.parse(String(call[1]?.body)) };
};

it("출하지시 기본 수량은 남은 수량이다", async () => {
  const fetcher = mount("/erp/shipment-orders", {
    [`GET ${E}/shipment-orders`]: list([]),
    [`GET ${E}/sales-orders`]: list([order]),
    [`POST ${E}/shipment-orders`]: { status: 201, body: { data: shipOrder() } },
  });
  fireEvent.click(
    await screen.findByRole("button", { name: "출하지시 만들기" }),
  );
  const form = await screen.findByRole("form", { name: "출하지시 만들기" });
  fireEvent.change(within(form).getByLabelText("출하지시번호"), {
    target: { value: "sh-o-9" },
  });
  fireEvent.change(within(form).getByLabelText("수주"), {
    target: { value: "5" },
  });
  expect(within(form).getByLabelText("1행 지시 수량")).toHaveValue("4");
  fireEvent.click(within(form).getByRole("button", { name: "출하지시" }));
  await waitFor(() =>
    expect(postBody(fetcher).body.lines).toEqual([
      { salesOrderLineId: 51, orderQty: "4" },
    ]),
  );
  expect(postBody(fetcher).body.shipOrderNo).toBe("SH-O-9");
});

it("미출하 지시 취소는 사유가 있어야 한다", async () => {
  mount("/erp/shipment-orders", {
    [`GET ${E}/shipment-orders`]: list([shipOrder()]),
    [`GET ${E}/sales-orders`]: list([order]),
  });
  fireEvent.click(await screen.findByRole("button", { name: "명세 1" }));
  const cancel = screen.getByRole("button", { name: "지시 취소" });
  expect(cancel).toBeDisabled();
  fireEvent.change(screen.getByLabelText("취소 사유"), {
    target: { value: "변경" },
  });
  expect(cancel).toBeEnabled();
});

it("출하 완료 지시는 취소 버튼이 없다", async () => {
  mount("/erp/shipment-orders", {
    [`GET ${E}/shipment-orders`]: list([shipOrder("shipped")]),
    [`GET ${E}/sales-orders`]: list([order]),
  });
  fireEvent.click(await screen.findByRole("button", { name: "명세 1" }));
  expect(screen.queryByRole("button", { name: "지시 취소" })).toBeNull();
});

it("출하 화면은 패킹번호 수기 입력 이유를 적는다", async () => {
  mount("/erp/shipments", {
    [`GET ${E}/shipments`]: list([]),
    [`GET ${E}/shipment-orders`]: list([shipOrder()]),
  });
  expect(await screen.findByText(/패킹번호는 직접 입력합니다/)).toBeVisible();
});

it("출하 확정은 패킹번호만 보내고 빈 값은 null이다", async () => {
  const fetcher = mount("/erp/shipments", {
    [`GET ${E}/shipments`]: list([]),
    [`GET ${E}/shipment-orders`]: list([shipOrder()]),
    [`POST ${E}/shipments`]: { status: 201, body: { data: {} } },
  });
  fireEvent.click(await screen.findByRole("button", { name: "출하 확정" }));
  const form = await screen.findByRole("form", { name: "출하 확정" });
  fireEvent.change(within(form).getByLabelText("출하번호"), {
    target: { value: "sh-9" },
  });
  fireEvent.change(within(form).getByLabelText("출하지시"), {
    target: { value: "9" },
  });
  expect(within(form).getByText("6 EA")).toBeVisible();
  fireEvent.click(within(form).getByRole("button", { name: "출하 확정" }));
  await waitFor(() =>
    expect(postBody(fetcher).body).toEqual({
      shipmentNo: "SH-9",
      shipmentOrderId: 9,
      lines: [{ shipmentOrderLineId: 91, packingNo: null }],
    }),
  );
});

it("출하 명세는 인식된 매출 금액을 보여 준다", async () => {
  mount("/erp/shipments", {
    [`GET ${E}/shipments`]: list([
      {
        id: 1,
        shipmentNo: "SH-0001",
        shipmentOrderId: 9,
        shipOrderNo: "SH-O-0009",
        orderNo: "SO-0005",
        partnerId: 1,
        shippedAt: "2026-09-20T01:00:00Z",
        salesRecordId: 3,
        supplyAmount: "7200.00",
        taxAmount: "720.00",
        totalAmount: "7920.00",
        lines: [
          {
            id: 1,
            shipmentOrderLineId: 91,
            packingNo: "PL-1",
            shippedQty: "6.000",
            itemId: 2,
            shippedUom: "EA",
          },
        ],
      },
    ]),
    [`GET ${E}/shipment-orders`]: list([]),
  });
  fireEvent.click(await screen.findByRole("button", { name: "명세 1" }));
  expect(
    screen.getByText(/공급가액 7,200원 · 세액 720원 · 합계 7,920원/),
  ).toBeVisible();
  expect(screen.getByText("PL-1")).toBeVisible();
});

// DSN-23 Q1 — TMS가 차에 실었다는 사실만 읽는다. 확정은 사람이 여기서 한다.
const loads = (rows: unknown[], sourceOff: string | null = null) => ({
  status: 200,
  body: { data: { sourceOff, rows } },
});

it("출하 확정 대기만 켜면 차에 실린 미출하 지시만 남는다", async () => {
  mount("/erp/shipment-orders", {
    [`GET ${E}/shipment-orders`]: list([
      shipOrder(),
      { ...shipOrder(), id: 10, shipOrderNo: "SH-O-0010" },
    ]),
    [`GET ${E}/sales-orders`]: list([order]),
    [`GET ${E}/transport-loads`]: loads([
      {
        shipmentOrderNo: "SH-O-0009",
        dispatchNo: "DP-20261226-001",
        vehicleNo: "합성80가1234",
        loadedAt: "2026-12-26T01:00:00+00:00",
      },
    ]),
  });
  expect(
    await screen.findByText("합성80가1234 · DP-20261226-001 상차 완료"),
  ).toBeVisible();
  expect(screen.getByText("SH-O-0010")).toBeVisible();
  fireEvent.click(screen.getByLabelText("출하 확정 대기만"));
  await waitFor(() => expect(screen.queryByText("SH-O-0010")).toBeNull());
  expect(screen.getByText("SH-O-0009")).toBeVisible();
});

it("TMS를 쓰지 않으면 운송 칸은 '-'가 아니라 '모름'이다", async () => {
  mount("/erp/shipment-orders", {
    [`GET ${E}/shipment-orders`]: list([shipOrder()]),
    [`GET ${E}/sales-orders`]: list([order]),
    [`GET ${E}/transport-loads`]: loads([], "tms"),
  });
  expect(await screen.findByText("모름")).toBeVisible();
});

// TMS-1h 납품 확인(DSN-23 Q1) — ERP는 배송 결과를 읽기만 하고 상태는 사람이 바꾼다.
const delivery = (shipmentOrderNo: string, rest: Record<string, unknown>) => ({
  shipmentOrderNo,
  dispatchNo: "DP-20261226-001",
  vehicleNo: "합성80가1234",
  receiverName: null,
  failReason: null,
  note: null,
  finishedAt: "2026-12-26T05:00:00+00:00",
  ...rest,
});
const shipped = (id: number, shipOrderNo: string, shipmentNo: string) => ({
  id,
  shipmentNo,
  shipmentOrderId: id,
  shipOrderNo,
  orderNo: "SO-0005",
  partnerId: 1,
  shippedAt: "2026-09-20T01:00:00Z",
  salesRecordId: 3,
  supplyAmount: "7200.00",
  taxAmount: "720.00",
  totalAmount: "7920.00",
  lines: [],
});

it("배송 문제만 켜면 부분 인수·실패한 출하만 남는다", async () => {
  mount("/erp/shipments", {
    [`GET ${E}/shipments`]: list([
      shipped(1, "SH-O-0009", "SH-0001"),
      shipped(2, "SH-O-0010", "SH-0002"),
    ]),
    [`GET ${E}/shipment-orders`]: list([]),
    [`GET ${E}/transport-deliveries`]: loads([
      delivery("SH-O-0009", {
        status: "DELIVERED",
        receiverName: "공장장 가",
      }),
      delivery("SH-O-0010", {
        status: "FAILED",
        failReason: "REFUSED",
        note: "인수 거부",
      }),
    ]),
  });
  expect(await screen.findByText("인수")).toBeVisible();
  expect(screen.getByText("배송 실패 (거부)")).toBeVisible();
  fireEvent.click(screen.getByLabelText("배송 문제만"));
  await waitFor(() => expect(screen.queryByText("SH-0001")).toBeNull());
  expect(screen.getByText("SH-0002")).toBeVisible();
});

it("실패한 배송은 상차 목록에서 빠져도 E-05 운송 칸에 남는다", async () => {
  mount("/erp/shipment-orders", {
    [`GET ${E}/shipment-orders`]: list([shipOrder()]),
    [`GET ${E}/sales-orders`]: list([order]),
    [`GET ${E}/transport-loads`]: loads([]),
    [`GET ${E}/transport-deliveries`]: loads([
      delivery("SH-O-0009", { status: "FAILED", failReason: "ABSENT" }),
    ]),
  });
  expect(
    await screen.findByText("합성80가1234 · 배송 실패 (부재)"),
  ).toBeVisible();
});
