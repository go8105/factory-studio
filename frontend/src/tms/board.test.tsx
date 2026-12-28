// TMS-1g 화면 — R-01 배송 현황판 · R-14 운송 지표.
import { render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { expect, it, vi } from "vitest";
import { App } from "../app/App";

const T = "/api/v1/tms";
type Reply = { status: number; body?: unknown };
const ok = (data: unknown): Reply => ({ status: 200, body: { data } });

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

const BOARD = {
  on: "2026-12-28",
  dispatches: {
    PLANNED: 1,
    LOADED: 1,
    DEPARTED: 2,
    COMPLETED: 3,
    CANCELLED: 4,
  },
  stops: {
    PENDING: 1,
    LOADED: 2,
    ARRIVED: 1,
    DELIVERED: 5,
    PARTIAL: 1,
    FAILED: 2,
  },
  running: [
    {
      dispatchNo: "DP-20261228-001",
      direction: "OUTBOUND",
      status: "DEPARTED",
      vehicleNo: "합성80가1234",
      driverName: "기사 가",
      stopCount: 3,
      finishedCount: 1,
    },
  ],
};

const metrics = (extra: Record<string, unknown> = {}) => ({
  month: "2026-12",
  dispatchCount: 3,
  finishedCount: 2,
  deliveredCount: 1,
  partialCount: 1,
  failedCount: 0,
  onTimeRate: "100.0",
  freightAmount: "290000.00",
  averageLoadRate: "3.5",
  leadTime: { hours: "5.2", known: true, count: 2 },
  salesAmount: "10000000",
  freightToSales: "2.90",
  salesKnown: true,
  ...extra,
});

it("R-01: 취소는 오늘 배차 수에서 빠지고 따로 적힌다", async () => {
  mount("/tms/board", { [`GET ${T}/board`]: ok(BOARD) });
  // 1 + 1 + 2 + 3 = 7건, 취소 4건은 빼고 센다.
  const total = await screen.findByRole("region", { name: "오늘 배차" });
  expect(total).toHaveTextContent("7");
  expect(total).toHaveTextContent("취소 4건은 빼고 셉니다");
  expect(screen.getByRole("region", { name: "운행 중" })).toHaveTextContent(
    "3",
  );
  expect(screen.getByRole("region", { name: "남은 방문" })).toHaveTextContent(
    "4",
  );
  expect(screen.getByText("DP-20261228-001")).toBeVisible();
  expect(screen.getByText("1 / 3")).toBeVisible();
});

it("R-01: 가는 중인 운행이 없으면 빈 표 대신 그렇게 말한다", async () => {
  mount("/tms/board", {
    [`GET ${T}/board`]: ok({ ...BOARD, running: [] }),
  });
  expect(
    await screen.findByText(/아직 가는 중인 운행이 없습니다/),
  ).toBeVisible();
});

it("R-14: 지표 넷을 보여 준다", async () => {
  mount("/tms/metrics", { [`GET ${T}/metrics`]: ok(metrics()) });
  expect(
    await screen.findByRole("region", { name: "정시 배송률" }),
  ).toHaveTextContent("100.0%");
  expect(screen.getByRole("region", { name: "평균 적재율" })).toHaveTextContent(
    "3.5%",
  );
  expect(
    screen.getByRole("region", { name: "평균 리드타임" }),
  ).toHaveTextContent("5.2시간");
  expect(
    screen.getByRole("region", { name: "매출 대비 운송비" }),
  ).toHaveTextContent("2.90%");
});

it("R-14: 원천이 꺼져 있으면 0%가 아니라 모름·계산 불가다", async () => {
  mount("/tms/metrics", {
    [`GET ${T}/metrics`]: ok(
      metrics({
        onTimeRate: null,
        averageLoadRate: null,
        leadTime: { hours: null, known: false, count: 0 },
        salesAmount: null,
        freightToSales: null,
        salesKnown: false,
      }),
    ),
  });
  expect(
    await screen.findByRole("region", { name: "평균 리드타임" }),
  ).toHaveTextContent("모름");
  expect(
    screen.getByRole("region", { name: "매출 대비 운송비" }),
  ).toHaveTextContent("계산 불가");
  expect(screen.getByRole("region", { name: "정시 배송률" })).toHaveTextContent(
    "계산 불가",
  );
  expect(
    screen.getByRole("region", { name: "평균 리드타임" }),
  ).toHaveTextContent("WMS를 사용하지 않아");
});

it("R-14: WMS는 켜져 있는데 잴 것이 없으면 그렇게 적는다", async () => {
  mount("/tms/metrics", {
    [`GET ${T}/metrics`]: ok(
      metrics({ leadTime: { hours: null, known: true, count: 0 } }),
    ),
  });
  expect(
    await screen.findByRole("region", { name: "평균 리드타임" }),
  ).toHaveTextContent("잴 것 없음");
});
