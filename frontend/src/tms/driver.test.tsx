// TMS-1e 화면 — R-06 기사: 내 배송 · R-07 기사: 도착·인수·실패 (현장 단말 패턴 K).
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

const DRIVER = {
  id: 2,
  code: "DR-01",
  name: "기사 가",
  phone: null,
  carrierId: null,
  isActive: true,
};
const stop = (seq: number, extra: Record<string, unknown> = {}) => ({
  seq,
  kind: "DELIVERY",
  shipmentOrderNo: `SH-O-000${seq}`,
  poNo: null,
  inboundNoticeNo: null,
  weightKg: "174.6",
  status: "LOADED",
  loadedAt: "2026-12-26T01:00:00+00:00",
  arrivedAt: null,
  finishedAt: null,
  receiverName: null,
  failReason: null,
  note: null,
  pointCode: "DP-02",
  pointName: "고객 나 공장",
  address: "합성시 DP-02 1로",
  unloadNote: null,
  zoneCode: "Z-01",
  zoneName: "수도권",
  ...extra,
});
const run = (stops: unknown[], status = "DEPARTED") => ({
  dispatchNo: "DP-20261226-001",
  dispatchOn: "2026-12-26",
  direction: "OUTBOUND",
  status,
  loadedAt: "2026-12-26T01:00:00+00:00",
  departedAt: "2026-12-26T02:00:00+00:00",
  completedAt: null,
  totalWeightKg: "174.6",
  cancelReason: null,
  vehicleNo: "합성80가1234",
  ownership: "OWN",
  maxWeightKg: "5000.0",
  driverName: "기사 가",
  driverCode: "DR-01",
  stopCount: stops.length,
  pendingCount: 0,
  weightKg: "174.6",
  loadRate: "3.5",
  stops,
});

/** 기사 코드 칸에 코드를 넣고 들어간다. 두 화면이 같은 문을 쓴다. */
async function enter() {
  fireEvent.change(await screen.findByLabelText("기사 코드"), {
    target: { value: "DR-01" },
  });
  fireEvent.click(screen.getByRole("button", { name: "내 배송 보기" }));
}

it("R-06: 기사 코드를 넣어야 내 배송이 보인다", async () => {
  mount("/tms/my-deliveries", {
    [`GET ${T}/drivers`]: ok([DRIVER]),
    [`GET ${T}/my-dispatches`]: ok([run([stop(1)])]),
  });
  // 코드를 넣기 전에는 아무 배송도 묻지 않는다.
  expect(await screen.findByLabelText("기사 코드")).toBeVisible();
  expect(screen.queryByText("DP-20261226-001")).toBeNull();
  await enter();
  expect(await screen.findByText(/DP-20261226-001/)).toBeVisible();
  expect(screen.getByText("고객 나 공장")).toBeVisible();
  expect(screen.getByText("상차 완료")).toBeVisible();
});

it("R-07: 도착을 찍어야 배송을 끝낼 수 있다", async () => {
  const fetcher = mount("/tms/delivery-result", {
    [`GET ${T}/drivers`]: ok([DRIVER]),
    [`GET ${T}/my-dispatches`]: ok([run([stop(1)])]),
    [`POST ${T}/dispatches/DP-20261226-001/stops/1/arrive`]: ok(run([stop(1)])),
  });
  await enter();
  // 상차만 된 방문에는 '도착'뿐이다.
  expect(await screen.findByRole("button", { name: "도착" })).toBeVisible();
  expect(screen.queryByRole("button", { name: "배송 끝내기" })).toBeNull();
  fireEvent.click(screen.getByRole("button", { name: "도착" }));
  await waitFor(() => expect(sent(fetcher, "POST", "/arrive")).toHaveLength(1));
});

it("R-07: 인수는 받은 사람을, 실패는 사유를 묻는다", async () => {
  const fetcher = mount("/tms/delivery-result", {
    [`GET ${T}/drivers`]: ok([DRIVER]),
    [`GET ${T}/my-dispatches`]: ok([
      run([stop(1, { status: "ARRIVED", arrivedAt: "2026-12-26T03:00:00Z" })]),
    ]),
    [`POST ${T}/dispatches/DP-20261226-001/stops/1/finish`]: ok(run([stop(1)])),
  });
  await enter();
  fireEvent.click(await screen.findByRole("button", { name: "배송 끝내기" }));
  // 실패에는 인수자가 없다 — 칸 자체가 사라지고 사유 단추가 대신 나온다.
  fireEvent.click(screen.getByRole("button", { name: "실패" }));
  expect(screen.queryByLabelText("받은 사람")).toBeNull();
  expect(screen.getByRole("group", { name: "실패 사유" })).toBeVisible();
  fireEvent.click(screen.getByRole("button", { name: "인수" }));
  fireEvent.change(await screen.findByLabelText("받은 사람"), {
    target: { value: "공장장 가" },
  });
  fireEvent.click(screen.getByRole("button", { name: "기록" }));
  await waitFor(() => expect(sent(fetcher, "POST", "/finish")).toHaveLength(1));
  expect(
    JSON.parse(String(sent(fetcher, "POST", "/finish")[0][1]?.body)),
  ).toMatchObject({ result: "DELIVERED", receiverName: "공장장 가" });
});

it("R-07: 출발하지 않은 운행은 기록할 것이 없다고 말한다", async () => {
  mount("/tms/delivery-result", {
    [`GET ${T}/drivers`]: ok([DRIVER]),
    [`GET ${T}/my-dispatches`]: ok([run([stop(1)], "LOADED")]),
  });
  await enter();
  expect(await screen.findByText(/출발한 배송이 없습니다/)).toBeVisible();
});
