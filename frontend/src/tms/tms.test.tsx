// TMS-1c 화면 — R-10 차량·기사 · R-12 배송지·권역 · R-13 운임표.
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
const fail = (fields: Record<string, string>): Reply => ({
  status: 400,
  body: {
    error: {
      code: "VALIDATION_FAILED",
      message: "입력값을 확인해 주세요.",
      details: { fields },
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

const CARRIERS = [
  {
    id: 7,
    code: "CR-01",
    name: "합성운수",
    erpPartnerCode: "P-TRANS",
    phone: null,
    isActive: true,
  },
];

it("R-10 차량: 자차·용차와 적재 한도를 보여 주고 운송사를 이름으로 읽는다", async () => {
  mount("/tms/vehicles", {
    [`GET ${T}/carriers`]: ok(CARRIERS),
    [`GET ${T}/vehicles`]: ok([
      {
        id: 1,
        vehicleNo: "합성80가1234",
        ownership: "HIRED",
        carrierId: 7,
        tonnage: "5.0",
        maxWeightKg: "5000.0",
        maxVolumeM3: "20.00",
        isActive: true,
      },
    ]),
  });
  expect(await screen.findByText("합성80가1234")).toBeVisible();
  expect(screen.getByText("용차")).toBeVisible();
  expect(screen.getByText("합성운수 (CR-01)")).toBeVisible();
  // 뒤에 붙는 0을 떼고 단위를 붙인다.
  expect(screen.getByText("5톤")).toBeVisible();
  expect(screen.getByText("5,000kg")).toBeVisible();
});

it("R-10 차량 등록: 고른 운송사를 숫자 id로 보낸다", async () => {
  const fetcher = mount("/tms/vehicles", {
    [`GET ${T}/carriers`]: ok(CARRIERS),
    [`GET ${T}/vehicles`]: ok([]),
    [`POST ${T}/vehicles`]: ok({ id: 2 }, 201),
  });
  fireEvent.click(await screen.findByRole("button", { name: "차량 등록" }));
  fireEvent.change(screen.getByLabelText("차량 번호"), {
    target: { value: "합성80가5678" },
  });
  fireEvent.change(screen.getByLabelText("구분"), {
    target: { value: "HIRED" },
  });
  fireEvent.change(await screen.findByLabelText("운송사"), {
    target: { value: "7" },
  });
  fireEvent.click(screen.getByRole("button", { name: "등록" }));
  await waitFor(() =>
    expect(sent(fetcher, "POST", "/vehicles")).toHaveLength(1),
  );
  expect(body(sent(fetcher, "POST", "/vehicles")[0])).toMatchObject({
    vehicleNo: "합성80가5678",
    ownership: "HIRED",
    carrierId: 7,
  });
});

it("R-10 기사: 소속을 비우면 자사로 읽는다", async () => {
  mount("/tms/vehicles", {
    [`GET ${T}/carriers`]: ok(CARRIERS),
    [`GET ${T}/drivers`]: ok([
      {
        id: 3,
        code: "DR-01",
        name: "기사 가",
        phone: null,
        carrierId: null,
        isActive: true,
      },
    ]),
  });
  fireEvent.click(await screen.findByRole("tab", { name: "기사" }));
  expect(await screen.findByText("기사 가")).toBeVisible();
  expect(screen.getByText("자사")).toBeVisible();
});

it("R-12 배송지: 권역을 고르지 않으면 선택 상자에 오류가 붙는다", async () => {
  mount("/tms/delivery-points", {
    [`GET ${T}/zones`]: ok([
      { id: 4, code: "Z-01", name: "수도권", isActive: true },
    ]),
    [`GET ${T}/delivery-points`]: ok([]),
    [`POST ${T}/delivery-points`]: fail({
      zoneId: "현재 공간의 권역을 선택하세요.",
    }),
  });
  fireEvent.click(await screen.findByRole("button", { name: "배송지 등록" }));
  for (const [label, value] of [
    ["코드", "DP-01"],
    ["배송지명", "합성전자"],
    ["ERP 거래처 코드", "C-001"],
    ["주소", "합성시 1로 1"],
  ] as const)
    fireEvent.change(screen.getByLabelText(label), { target: { value } });
  fireEvent.click(screen.getByRole("button", { name: "등록" }));
  expect(
    await screen.findByText("현재 공간의 권역을 선택하세요."),
  ).toBeVisible();
});

it("R-13 운임표: 최신 적용일이 먼저 오고 권역 이름을 읽는다", async () => {
  mount("/tms/freight-rates", {
    [`GET ${T}/zones`]: ok([
      { id: 4, code: "Z-01", name: "수도권", isActive: true },
    ]),
    [`GET ${T}/freight-rates`]: ok([
      {
        id: 1,
        zoneId: 4,
        tonnage: "5.0",
        baseRate: "160000.00",
        extraStopRate: "20000.00",
        waitingRatePerHour: "15000.00",
        validFrom: "2027-01-01",
      },
      {
        id: 2,
        zoneId: 4,
        tonnage: "5.0",
        baseRate: "150000.00",
        extraStopRate: "20000.00",
        waitingRatePerHour: "15000.00",
        validFrom: "2026-12-01",
      },
    ]),
  });
  const rows = await screen.findAllByRole("row");
  expect(rows[1]).toHaveTextContent("2027-01-01");
  expect(rows[1]).toHaveTextContent("수도권 (Z-01)");
  expect(rows[1]).toHaveTextContent("160,000원");
  expect(rows[2]).toHaveTextContent("2026-12-01");
});
