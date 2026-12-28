// TMS-1f 화면 — R-05 조달 운송 · R-08 운행 비용 · R-09 운송사 정산.
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { expect, it, vi } from "vitest";
import { App } from "../app/App";

const T = "/api/v1/tms";
type Reply = { status: number; body?: unknown };
const ok = (data: unknown, status = 200): Reply => ({
  status,
  body: {
    data,
    page: {
      offset: 0,
      limit: 20,
      total: Array.isArray(data) ? data.length : 1,
    },
  },
});

function mount(path: string, replies: Record<string, Reply> = {}) {
  const fetcher = vi
    .spyOn(globalThis, "fetch")
    .mockImplementation(async (input, init) => {
      const url = String(input).split("?")[0];
      const reply = replies[`${init?.method ?? "GET"} ${url}`];
      if (reply)
        return new Response(JSON.stringify(reply.body), {
          status: reply.status,
        });
      if (url.endsWith("/sessions/current"))
        return new Response(
          JSON.stringify({
            data: {
              actorKind: "GUEST",
              workspaceId: 1,
              generationId: 2,
              roles: ["GUEST"],
              expiresAt: "2099-01-01T00:00:00Z",
              csrfToken: "csrf-test",
            },
          }),
        );
      return new Response(
        JSON.stringify({ data: [], page: { offset: 0, limit: 20, total: 0 } }),
      );
    });
  render(
    <MemoryRouter initialEntries={[path]}>
      <App />
    </MemoryRouter>,
  );
  return fetcher;
}
const sent = (
  fetcher: ReturnType<typeof mount>,
  method: string,
  suffix: string,
) =>
  fetcher.mock.calls.filter(
    ([url, init]) =>
      (init?.method ?? "GET") === method &&
      String(url).split("?")[0].endsWith(suffix),
  );
const body = (call: unknown[]) =>
  JSON.parse(String((call[1] as RequestInit).body));

const VEHICLE = {
  id: 1,
  vehicleNo: "합성80가1234",
  ownership: "HIRED",
  carrierId: 4,
  tonnage: "5.0",
  maxWeightKg: "5000.0",
  maxVolumeM3: "20.00",
  isActive: true,
};
const DRIVER = {
  id: 2,
  code: "DR-01",
  name: "기사 가",
  phone: null,
  carrierId: null,
  isActive: true,
};
const POINT = {
  id: 3,
  code: "SP-01",
  partnerCode: "V-001",
  name: "공급사 라 공장",
  address: "합성시 라로 1",
  zoneId: 9,
  unloadNote: null,
  isActive: true,
};
const CARRIER = {
  id: 4,
  code: "CR-01",
  name: "합성운송",
  erpPartnerCode: "V-001",
  phone: null,
  isActive: true,
};
const CANDIDATES = {
  sourceOff: null,
  noticesKnown: true,
  orders: [
    {
      poNo: "PO-SEED-0001",
      partnerCode: "V-001",
      partnerName: "공급사 라",
      dueOn: "2026-12-30",
      lines: [],
      dispatchNo: null,
      pickupPointCode: "SP-01",
      pickupPointName: "공급사 라 공장",
    },
  ],
  notices: [
    {
      noticeNo: "IN-20261226-001",
      expectedOn: "2026-12-30",
      partnerRef: "DEMO-SUPPLIER",
      vehicleNo: null,
      lines: [],
      dispatchNo: null,
    },
  ],
};
const dispatch = (extra: Record<string, unknown> = {}) => ({
  dispatchNo: "DP-20261226-001",
  dispatchOn: "2026-12-26",
  direction: "INBOUND",
  status: "DEPARTED",
  loadedAt: "2026-12-26T01:00:00+00:00",
  departedAt: "2026-12-26T02:00:00+00:00",
  completedAt: null,
  totalWeightKg: "0.0",
  cancelReason: null,
  vehicleNo: "합성80가1234",
  ownership: "HIRED",
  maxWeightKg: "5000.0",
  driverName: "기사 가",
  driverCode: "DR-01",
  stopCount: 1,
  pendingCount: 0,
  weightKg: "0.0",
  loadRate: null,
  ...extra,
});

it("R-05: 발주를 고르면 그 거래처의 상차지가 함께 채워진다", async () => {
  const fetcher = mount("/tms/inbound-dispatches", {
    [`GET ${T}/inbound-dispatches`]: ok([]),
    [`GET ${T}/inbound-candidates`]: ok(CANDIDATES),
    [`GET ${T}/vehicles`]: ok([VEHICLE]),
    [`GET ${T}/drivers`]: ok([DRIVER]),
    [`GET ${T}/delivery-points`]: ok([POINT]),
    [`POST ${T}/inbound-dispatches`]: ok(dispatch({ status: "PLANNED" }), 201),
  });
  fireEvent.click(
    await screen.findByRole("button", { name: "조달 배차 만들기" }),
  );
  fireEvent.change(await screen.findByLabelText("차량"), {
    target: { value: "1" },
  });
  fireEvent.change(screen.getByLabelText("기사"), { target: { value: "2" } });
  fireEvent.change(screen.getByLabelText("1번 발주"), {
    target: { value: "PO-SEED-0001" },
  });
  // 상차지를 고르지 않았는데도 거래처로 이어 준다.
  expect(screen.getByLabelText("1번 상차지")).toHaveValue("SP-01");
  fireEvent.click(screen.getByRole("button", { name: "조달 배차 저장" }));
  await waitFor(() =>
    expect(sent(fetcher, "POST", "/inbound-dispatches")).toHaveLength(1),
  );
  expect(body(sent(fetcher, "POST", "/inbound-dispatches")[0])).toMatchObject({
    stops: [
      {
        pickupPointCode: "SP-01",
        poNo: "PO-SEED-0001",
        inboundNoticeNo: null,
      },
    ],
  });
});

it("R-05: 출발한 조달 운행만 공장 도착을 찍는다", async () => {
  const fetcher = mount("/tms/inbound-dispatches", {
    [`GET ${T}/inbound-dispatches`]: ok([dispatch()]),
    [`GET ${T}/inbound-candidates`]: ok(CANDIDATES),
    [`GET ${T}/vehicles`]: ok([VEHICLE]),
    [`GET ${T}/drivers`]: ok([DRIVER]),
    [`GET ${T}/delivery-points`]: ok([POINT]),
    [`GET ${T}/dispatches/DP-20261226-001`]: ok(
      dispatch({
        stops: [
          {
            seq: 1,
            kind: "PICKUP",
            shipmentOrderNo: null,
            poNo: "PO-SEED-0001",
            inboundNoticeNo: "IN-20261226-001",
            weightKg: "0.0",
            status: "LOADED",
            loadedAt: "2026-12-26T01:00:00+00:00",
            arrivedAt: null,
            finishedAt: null,
            receiverName: null,
            failReason: null,
            note: null,
            pointCode: "SP-01",
            pointName: "공급사 라 공장",
            address: "합성시 라로 1",
            unloadNote: null,
            zoneCode: "Z-01",
            zoneName: "수도권",
          },
        ],
      }),
    ),
    [`POST ${T}/dispatches/DP-20261226-001/arrive-at-plant`]: ok(
      dispatch({ status: "COMPLETED" }),
    ),
  });
  fireEvent.click(await screen.findByRole("button", { name: "상세" }));
  fireEvent.click(await screen.findByRole("button", { name: "공장 도착" }));
  await waitFor(() =>
    expect(sent(fetcher, "POST", "/arrive-at-plant")).toHaveLength(1),
  );
});

it("R-05: WMS가 꺼져 있으면 입고 예정을 '모른다'고 말한다", async () => {
  mount("/tms/inbound-dispatches", {
    [`GET ${T}/inbound-dispatches`]: ok([]),
    [`GET ${T}/inbound-candidates`]: ok({
      ...CANDIDATES,
      noticesKnown: false,
      notices: [],
    }),
    [`GET ${T}/vehicles`]: ok([VEHICLE]),
    [`GET ${T}/drivers`]: ok([DRIVER]),
    [`GET ${T}/delivery-points`]: ok([POINT]),
  });
  expect(
    await screen.findByText(/입고 예정을/, { exact: false }),
  ).toBeVisible();
});

it("R-08: 운임 줄이 없으면 0원이 아니라 운임표가 없다고 말한다", async () => {
  mount("/tms/charges", {
    [`GET ${T}/dispatches`]: ok([
      dispatch({ direction: "OUTBOUND", status: "COMPLETED" }),
    ]),
    [`GET ${T}/inbound-dispatches`]: ok([]),
    [`GET ${T}/dispatches/DP-20261226-001/charges`]: ok({
      dispatchNo: "DP-20261226-001",
      status: "COMPLETED",
      ownership: "HIRED",
      rows: [],
      totalAmount: "0",
      currency: "KRW",
      settlementNo: null,
      locked: false,
    }),
  });
  fireEvent.click(await screen.findByRole("button", { name: "비용" }));
  expect(await screen.findByText(/운임 줄이 없습니다/)).toBeVisible();
});

it("R-08: 확정된 정산에 들어간 배차는 비용을 더하지 못한다", async () => {
  mount("/tms/charges", {
    [`GET ${T}/dispatches`]: ok([
      dispatch({ direction: "OUTBOUND", status: "COMPLETED" }),
    ]),
    [`GET ${T}/inbound-dispatches`]: ok([]),
    [`GET ${T}/dispatches/DP-20261226-001/charges`]: ok({
      dispatchNo: "DP-20261226-001",
      status: "COMPLETED",
      ownership: "HIRED",
      rows: [
        {
          id: 1,
          kind: "BASE",
          amount: "120000.00",
          currency: "KRW",
          note: "기본 운임",
        },
      ],
      totalAmount: "120000.00",
      currency: "KRW",
      settlementNo: "ST-202612-001",
      locked: true,
    }),
  });
  fireEvent.click(await screen.findByRole("button", { name: "비용" }));
  expect(await screen.findByText(/정산을 먼저 취소하세요/)).toBeVisible();
  expect(screen.queryByRole("form", { name: "비용 추가" })).toBeNull();
});

it("R-09: 운송사와 달을 고르면 대상 합계를 먼저 보여 준다", async () => {
  const fetcher = mount("/tms/settlements", {
    [`GET ${T}/settlements`]: ok([]),
    [`GET ${T}/carriers`]: ok([CARRIER]),
    [`GET ${T}/settlement-targets`]: ok({
      month: "2026-12",
      rows: [
        {
          dispatchNo: "DP-20261226-001",
          dispatchOn: "2026-12-26",
          direction: "OUTBOUND",
          amount: "150000.00",
        },
      ],
      totalAmount: "150000.00",
      currency: "KRW",
    }),
    [`POST ${T}/settlements`]: ok({ settlementNo: "ST-202612-001" }, 201),
  });
  fireEvent.change(await screen.findByLabelText("운송사"), {
    target: { value: "4" },
  });
  fireEvent.change(screen.getByLabelText("정산 월"), {
    target: { value: "2026-12" },
  });
  expect(await screen.findByRole("status")).toHaveTextContent(
    "대상 1건 · 150,000원",
  );
  fireEvent.click(screen.getByRole("button", { name: "정산서 만들기" }));
  await waitFor(() =>
    expect(sent(fetcher, "POST", "/settlements")).toHaveLength(1),
  );
  expect(body(sent(fetcher, "POST", "/settlements")[0])).toEqual({
    carrierId: 4,
    settleMonth: "2026-12",
  });
});
