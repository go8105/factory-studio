// TMS-1d 화면 — R-02 배차 대상 · R-03 배차 계획 · R-04 배차 상세·상차.
import {
  fireEvent,
  render,
  screen,
  waitFor,
  within,
} from "@testing-library/react";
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

const candidate = (no: string, extra: Record<string, unknown> = {}) => ({
  shipmentOrderNo: no,
  partnerCode: "C-002",
  partnerName: "고객 나",
  dueOn: "2026-12-30",
  lines: [{ lineNo: 1, itemCode: "FG-C100", qty: "100.000", unit: "EA" }],
  weightKg: "4.5",
  weightUnknown: false,
  pickedAt: null,
  pickingKnown: true,
  dispatchNo: null,
  deliveryPointCode: "DP-02",
  deliveryPointName: "고객 나 공장",
  ...extra,
});
const CANDIDATES = {
  sourceOff: null,
  rows: [candidate("SH-O-0005"), candidate("SH-O-0006", { weightKg: "9.0" })],
};
const VEHICLE = {
  id: 1,
  vehicleNo: "합성80가1234",
  ownership: "OWN",
  carrierId: null,
  tonnage: "5.0",
  maxWeightKg: "100.0",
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

it("R-02 배차 대상: 피킹 전과 중량 모름을 배지로 알린다", async () => {
  mount("/tms/dispatch-candidates", {
    [`GET ${T}/dispatch-candidates`]: ok({
      sourceOff: null,
      rows: [
        candidate("SH-O-0005"),
        candidate("SH-O-0006", {
          weightUnknown: true,
          pickedAt: "2026-12-24T01:00:00+00:00",
          dispatchNo: "DP-20261226-001",
        }),
      ],
    }),
  });
  expect(await screen.findByText("SH-O-0005")).toBeVisible();
  expect(screen.getByText("피킹 전")).toBeVisible();
  expect(screen.getByText("피킹 완료")).toBeVisible();
  // 모르는 중량은 0kg이 아니라 배지로 말한다.
  expect(screen.getByText("중량 모름")).toBeVisible();
  expect(screen.getByText("4.5kg")).toBeVisible();
  expect(screen.getByText("DP-20261226-001")).toBeVisible();
});

it("R-02: ERP가 꺼져 있으면 빈 목록이 아니라 원천을 말한다", async () => {
  mount("/tms/dispatch-candidates", {
    [`GET ${T}/dispatch-candidates`]: ok({ sourceOff: "erp", rows: [] }),
  });
  expect(
    await screen.findByText(/ERP를 사용하지 않도록 설정했습니다/),
  ).toBeVisible();
});

it("R-03 배차 계획: 고른 순서대로 보내고 적재율을 계산한다", async () => {
  const fetcher = mount("/tms/dispatch-plan", {
    [`GET ${T}/dispatch-candidates`]: ok(CANDIDATES),
    [`GET ${T}/vehicles`]: ok([VEHICLE]),
    [`GET ${T}/drivers`]: ok([DRIVER]),
    [`POST ${T}/dispatches`]: ok({ dispatchNo: "DP-20261226-001" }, 201),
  });
  fireEvent.click(await screen.findByLabelText("SH-O-0006 배차에 넣기"));
  fireEvent.click(screen.getByLabelText("SH-O-0005 배차에 넣기"));
  fireEvent.change(screen.getByLabelText("차량"), { target: { value: "1" } });
  fireEvent.change(screen.getByLabelText("기사"), { target: { value: "2" } });
  // 9.0 + 4.5 = 13.5kg, 차 한도 100kg → 13.5%
  expect(await screen.findByRole("status")).toHaveTextContent("적재율 13.5%");
  fireEvent.click(screen.getByLabelText("SH-O-0005 위로"));
  fireEvent.click(screen.getByRole("button", { name: "배차 저장" }));
  await waitFor(() =>
    expect(sent(fetcher, "POST", "/dispatches")).toHaveLength(1),
  );
  expect(body(sent(fetcher, "POST", "/dispatches")[0]).stops).toEqual([
    { shipmentOrderNo: "SH-O-0005", deliveryPointCode: "DP-02" },
    { shipmentOrderNo: "SH-O-0006", deliveryPointCode: "DP-02" },
  ]);
});

it("R-03: 적재 한도를 넘으면 경고하고도 저장은 막지 않는다", async () => {
  mount("/tms/dispatch-plan", {
    [`GET ${T}/dispatch-candidates`]: ok({
      sourceOff: null,
      rows: [candidate("SH-O-0005", { weightKg: "150.0" })],
    }),
    [`GET ${T}/vehicles`]: ok([VEHICLE]),
    [`GET ${T}/drivers`]: ok([DRIVER]),
  });
  fireEvent.click(await screen.findByLabelText("SH-O-0005 배차에 넣기"));
  fireEvent.change(screen.getByLabelText("차량"), { target: { value: "1" } });
  fireEvent.change(screen.getByLabelText("기사"), { target: { value: "2" } });
  expect(await screen.findByText(/적재 한도를 넘었습니다/)).toBeVisible();
  expect(screen.getByRole("button", { name: "배차 저장" })).toBeEnabled();
});

const DISPATCH = {
  dispatchNo: "DP-20261226-001",
  dispatchOn: "2026-12-26",
  direction: "OUTBOUND",
  status: "PLANNED",
  loadedAt: null,
  departedAt: null,
  completedAt: null,
  totalWeightKg: null,
  cancelReason: null,
  vehicleNo: "합성80가1234",
  ownership: "OWN",
  maxWeightKg: "100.0",
  driverName: "기사 가",
  driverCode: "DR-01",
  stopCount: 2,
  pendingCount: 2,
  weightKg: "13.5",
  loadRate: "13.5",
};
const stop = (seq: number, extra: Record<string, unknown> = {}) => ({
  seq,
  kind: "DELIVERY",
  shipmentOrderNo: `SH-O-000${seq + 4}`,
  poNo: null,
  inboundNoticeNo: null,
  weightKg: "4.5",
  status: "PENDING",
  loadedAt: null,
  arrivedAt: null,
  finishedAt: null,
  receiverName: null,
  failReason: null,
  note: null,
  pointCode: "DP-02",
  pointName: "고객 나 공장",
  address: "합성시 1로 1",
  unloadNote: null,
  zoneCode: "Z-01",
  zoneName: "수도권",
  ...extra,
});

it("R-04 배차 상세: 상차 전 방문만 상차 버튼을 준다", async () => {
  const fetcher = mount("/tms/dispatches", {
    [`GET ${T}/dispatches`]: ok([DISPATCH]),
    [`GET ${T}/dispatches/DP-20261226-001`]: ok({
      ...DISPATCH,
      pendingCount: 1,
      stops: [stop(1, { status: "LOADED" }), stop(2)],
    }),
    [`POST ${T}/dispatches/DP-20261226-001/stops/2/load`]: ok(DISPATCH),
  });
  fireEvent.click(await screen.findByRole("button", { name: "상세" }));
  const table = await screen.findByRole("table", { name: /방문/ });
  const buttons = within(table).getAllByRole("button", { name: "상차" });
  expect(buttons).toHaveLength(1);
  expect(screen.getByText(/남은 상차 1건/)).toBeVisible();
  fireEvent.click(buttons[0]);
  await waitFor(() =>
    expect(sent(fetcher, "POST", "/stops/2/load")).toHaveLength(1),
  );
});

it("R-04: 다 실은 배차만 출발할 수 있고, 취소에는 사유가 필요하다", async () => {
  const loaded = { ...DISPATCH, status: "LOADED", pendingCount: 0 };
  const fetcher = mount("/tms/dispatches", {
    [`GET ${T}/dispatches`]: ok([loaded]),
    [`GET ${T}/dispatches/DP-20261226-001`]: ok({
      ...loaded,
      stops: [stop(1, { status: "LOADED" }), stop(2, { status: "LOADED" })],
    }),
    [`POST ${T}/dispatches/DP-20261226-001/cancel`]: ok(loaded),
  });
  fireEvent.click(await screen.findByRole("button", { name: "상세" }));
  expect(await screen.findByRole("button", { name: "출발" })).toBeEnabled();
  fireEvent.click(screen.getByRole("button", { name: "배차 취소" }));
  const confirm = screen.getByRole("button", { name: "배차 취소 확정" });
  expect(confirm).toBeDisabled();
  fireEvent.change(screen.getByLabelText("취소 사유"), {
    target: { value: "차량 고장" },
  });
  fireEvent.click(confirm);
  await waitFor(() => expect(sent(fetcher, "POST", "/cancel")).toHaveLength(1));
  expect(body(sent(fetcher, "POST", "/cancel")[0])).toEqual({
    reason: "차량 고장",
  });
});
