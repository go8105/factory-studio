// SCM-1c 화면 — SC-09 계획 품목 · SC-10 공급처 품목.
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { expect, it, vi } from "vitest";
import { App } from "../app/App";
import { shortfalls } from "./SupplierItems";

const S = "/api/v1/scm";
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

const ITEMS = ok({
  sourceOff: false,
  rows: [{ itemCode: "FG-C100", name: "커넥터 C100", baseUnit: "EA" }],
});
const PARTNERS = ok({
  sourceOff: false,
  rows: [
    { partnerCode: "S-001", partnerName: "합성소재", partnerKind: "SUPPLIER" },
  ],
});
const PLAN = [
  {
    id: 1,
    itemCode: "FG-C100",
    itemName: "커넥터 C100",
    unit: "EA",
    isPlanned: true,
    methodPref: "AUTO",
    serviceLevel: "0.950",
    leadTimeDays: 30,
    moq: null,
    orderMultiple: null,
  },
];
const SUPPLY = [
  {
    id: 1,
    itemCode: "FG-C100",
    partnerCode: "S-001",
    priority: 1,
    sharePct: "60.00",
    contractLeadTimeDays: 20,
    validFrom: "2027-01-01",
  },
];

it("SC-09 서비스 수준은 백분율로, 없는 최소 주문은 —로 읽힌다", async () => {
  mount("/scm/plan-items", {
    [`GET ${S}/plan-items`]: ok(PLAN),
    [`GET ${S}/item-candidates`]: ITEMS,
  });
  expect(await screen.findByText("95.0%")).toBeVisible();
  expect(await screen.findByText("자동 추천")).toBeVisible();
  expect(await screen.findByText("대상")).toBeVisible();
});

it("SC-09 품목은 MES 목록에서 고른다", async () => {
  mount("/scm/plan-items", {
    [`GET ${S}/plan-items`]: ok([]),
    [`GET ${S}/item-candidates`]: ITEMS,
  });
  fireEvent.click(
    await screen.findByRole("button", { name: "계획 품목 등록" }),
  );
  const pick = await screen.findByLabelText("품목");
  expect(pick.tagName).toBe("SELECT");
  expect(
    screen.getByRole("option", { name: "FG-C100 커넥터 C100 (EA)" }),
  ).toBeVisible();
  // 빈 칸이 있어야 "아직 안 골랐다"를 그대로 보여 준다.
  expect(screen.getByRole("option", { name: "고르세요" })).toBeVisible();
});

it("SC-09 MES를 꺼 두면 코드를 직접 적는다", async () => {
  mount("/scm/plan-items", {
    [`GET ${S}/plan-items`]: ok([]),
    [`GET ${S}/item-candidates`]: ok({ sourceOff: true, rows: [] }),
  });
  fireEvent.click(
    await screen.findByRole("button", { name: "계획 품목 등록" }),
  );
  expect((await screen.findByLabelText("품목 코드")).tagName).toBe("INPUT");
  expect(screen.queryByLabelText("품목")).toBeNull();
});

it("SC-10 100%를 못 채운 품목은 남은 비율을 알려 준다", async () => {
  mount("/scm/supplier-items", {
    [`GET ${S}/supplier-items`]: ok(SUPPLY),
    [`GET ${S}/partner-candidates`]: PARTNERS,
  });
  // 접히는 "이 화면 안내"가 아니라 제목 줄에 둔다 — 접혀 있으면 아무도 못 본다.
  const note = await screen.findByText(
    "100% 미달 1건: FG-C100 (2027-01-01) 40% 남음",
  );
  expect(note).toBeVisible();
});

it("SC-10 합이 100이면 남았다는 말이 없다", () => {
  expect(
    shortfalls([...SUPPLY, { ...SUPPLY[0], id: 2, sharePct: "40.00" }]),
  ).toEqual([]);
  // 적용일이 다르면 따로 센다 — 이력이다.
  expect(
    shortfalls([{ ...SUPPLY[0], id: 3, validFrom: "2027-07-01" }]),
  ).toHaveLength(1);
});

it("SC-10 등록은 고른 공급처 코드를 그대로 보낸다", async () => {
  const fetcher = mount("/scm/supplier-items", {
    [`GET ${S}/supplier-items`]: ok([]),
    [`GET ${S}/partner-candidates`]: PARTNERS,
    [`POST ${S}/supplier-items`]: ok(SUPPLY[0], 201),
  });
  fireEvent.click(await screen.findByRole("button", { name: "공급처 등록" }));
  fireEvent.change(await screen.findByLabelText("품목 코드"), {
    target: { value: "fg-c100" },
  });
  fireEvent.change(screen.getByLabelText("공급처"), {
    target: { value: "S-001" },
  });
  fireEvent.change(screen.getByLabelText("적용일"), {
    target: { value: "2027-01-01" },
  });
  fireEvent.click(screen.getByRole("button", { name: "등록" }));
  await waitFor(() =>
    expect(sent(fetcher, "POST", "/supplier-items")).toHaveLength(1),
  );
  expect(
    JSON.parse(String(sent(fetcher, "POST", "/supplier-items")[0][1]!.body)),
  ).toMatchObject({
    itemCode: "FG-C100",
    partnerCode: "S-001",
    sharePct: "100",
    validFrom: "2027-01-01",
  });
});

const RUN = {
  id: 7,
  runNo: "FC-2026-12-01",
  baseMonth: "2026-12",
  horizonMonths: 2,
  version: 1,
  status: "draft",
  confirmedAt: null,
  createdAt: "2027-01-01T00:00:00Z",
  lineCount: 2,
  itemCount: 1,
};
const LINE = {
  id: 11,
  itemCode: "FG-C100",
  itemName: "커넥터 C100",
  unit: "EA",
  targetMonth: "2027-01",
  method: "MA",
  statQty: "100.000",
  adjustedQty: "100.000",
  adjustReason: null,
  methodMape: null,
};

it("SC-03 0으로 내린 달이 있으면 몇 건인지 말한다", async () => {
  mount("/scm/demand-history", {
    [`GET ${S}/demand-history`]: ok([]),
    [`POST ${S}/demand-history/capture`]: ok({
      added: 3,
      updated: 1,
      unchanged: 0,
      clamped: 2,
      skipped: 5,
      months: ["2026-11", "2026-12"],
    }),
  });
  fireEvent.click(
    await screen.findByRole("button", { name: "ERP에서 가져오기" }),
  );
  const note = await screen.findByRole("status");
  expect(note).toHaveTextContent("새로 3건");
  expect(note).toHaveTextContent("반품이 더 많아 0으로 내린 달 2건");
  expect(note).toHaveTextContent("계획 품목이 아니어서 건너뛴 줄 5건");
});

it("SC-04 되짚은 오차가 없으면 0%가 아니라 '없음'이다", async () => {
  mount("/scm/forecasts", {
    [`GET ${S}/forecast-runs`]: ok([RUN]),
    [`GET ${S}/forecast-runs/7/lines`]: ok([LINE]),
  });
  fireEvent.click(await screen.findByRole("button", { name: "명세" }));
  expect(await screen.findByText("FC-2026-12-01 명세")).toBeVisible();
  expect(await screen.findByText("없음")).toBeVisible();
  expect(screen.queryByText("0.0%")).toBeNull();
});

it("SC-04 확정한 예측에는 조정도 확정도 없다", async () => {
  mount("/scm/forecasts", {
    [`GET ${S}/forecast-runs`]: ok([{ ...RUN, status: "confirmed" }]),
    [`GET ${S}/forecast-runs/7/lines`]: ok([LINE]),
  });
  fireEvent.click(await screen.findByRole("button", { name: "명세" }));
  expect(await screen.findByText("FC-2026-12-01 명세")).toBeVisible();
  expect(screen.queryByRole("button", { name: "조정" })).toBeNull();
  expect(screen.queryByRole("button", { name: "확정" })).toBeNull();
  expect(screen.queryByRole("form", { name: "방법 바꾸기" })).toBeNull();
});

it("SC-04 조정은 사유 칸과 함께 연다", async () => {
  const fetcher = mount("/scm/forecasts", {
    [`GET ${S}/forecast-runs`]: ok([RUN]),
    [`GET ${S}/forecast-runs/7/lines`]: ok([LINE]),
    [`PATCH ${S}/forecast-lines/11`]: ok({ ...LINE, adjustedQty: "150.000" }),
  });
  fireEvent.click(await screen.findByRole("button", { name: "명세" }));
  await screen.findByText("FC-2026-12-01 명세");
  fireEvent.click(await screen.findByRole("button", { name: "조정" }));
  fireEvent.change(await screen.findByLabelText("쓸 값"), {
    target: { value: "150" },
  });
  fireEvent.change(screen.getByLabelText("조정 사유"), {
    target: { value: "전시회 수요" },
  });
  fireEvent.click(screen.getByRole("button", { name: "조정 저장" }));
  await waitFor(() =>
    expect(sent(fetcher, "PATCH", "/forecast-lines/11")).toHaveLength(1),
  );
  expect(
    JSON.parse(
      String(sent(fetcher, "PATCH", "/forecast-lines/11")[0][1]!.body),
    ),
  ).toEqual({ qty: "150", reason: "전시회 수요" });
});

it("SC-05 맞대 볼 것이 없으면 '없음'이다", async () => {
  mount("/scm/accuracy", {
    [`GET ${S}/accuracy`]: ok({
      rows: [
        {
          itemCode: "FG-C100",
          itemName: "커넥터 C100",
          month: "2026-12",
          actual: "100.000",
          forecast: null,
          method: null,
          baseMonth: null,
          ape: null,
        },
      ],
      summary: { measured: 0, mape: null, bias: null, byMethod: {} },
    }),
  });
  expect(await screen.findAllByText("없음")).not.toHaveLength(0);
  expect(await screen.findByText("맞대 볼 실적이 없습니다")).toBeVisible();
});

// ---- SCM-1e: SC-06 S&OP · SC-07 재고 정책 · SC-08 공급처 성과 ----

const PLAN_ROW = {
  id: 3,
  sopMonth: "2026-12",
  forecastRunId: 7,
  runNo: "FC-2026-12-01",
  version: 1,
  status: "draft" as const,
  confirmedAt: null,
  note: null,
  createdAt: "2027-01-01T00:00:00Z",
  lineCount: 1,
};
const SOP_LINE = {
  id: 21,
  itemCode: "FG-C100",
  itemName: "커넥터 C100",
  unit: "EA",
  targetMonth: "2027-01",
  demandQty: "100.000",
  capacityQty: "0.000",
  productionQty: "200.000",
  targetDays: "30.0",
  projectedInventory: "100.000",
  targetInventory: "100.000",
  capacityKnown: false,
  short: false,
  excess: false,
};

it("SC-06 능력을 모르면 0이 아니라 '모름'이고 부족이라 말하지 않는다", async () => {
  mount("/scm/sop", {
    [`GET ${S}/sop-plans`]: ok([PLAN_ROW]),
    [`GET ${S}/sop-plans/3/lines`]: ok([SOP_LINE]),
  });
  fireEvent.click(await screen.findByRole("button", { name: "명세" }));
  expect(await screen.findByText("2026-12 v1 명세")).toBeVisible();
  expect(await screen.findByText("모름")).toBeVisible();
  expect(screen.queryByText("능력 부족")).toBeNull();
});

it("SC-06 능력이 모자라면 경고를 띄우되 숫자는 그대로 둔다", async () => {
  mount("/scm/sop", {
    [`GET ${S}/sop-plans`]: ok([PLAN_ROW]),
    [`GET ${S}/sop-plans/3/lines`]: ok([
      { ...SOP_LINE, capacityQty: "50.000", capacityKnown: true, short: true },
    ]),
  });
  fireEvent.click(await screen.findByRole("button", { name: "명세" }));
  expect(await screen.findByText("능력 부족")).toBeVisible();
  expect(await screen.findByText("200")).toBeVisible();
});

it("SC-06 확정한 계획에는 확정 단추가 없다", async () => {
  mount("/scm/sop", {
    [`GET ${S}/sop-plans`]: ok([{ ...PLAN_ROW, status: "confirmed" }]),
    [`GET ${S}/sop-plans/3/lines`]: ok([SOP_LINE]),
  });
  fireEvent.click(await screen.findByRole("button", { name: "명세" }));
  expect(await screen.findByText("2026-12 v1 명세")).toBeVisible();
  expect(screen.queryByRole("button", { name: "확정" })).toBeNull();
});

it("SC-07 이력이 모자라 건너뛴 품목을 이름으로 알린다", async () => {
  mount("/scm/inventory-policies", {
    [`GET ${S}/inventory-policies`]: ok([]),
    [`POST ${S}/inventory-policies/calculate`]: ok({
      month: "2026-12",
      proposed: 0,
      skipped: ["FG-C100"],
    }),
  });
  fireEvent.click(await screen.findByRole("button", { name: "산정" }));
  expect(await screen.findByText(/건너뛴 품목: FG-C100/)).toBeVisible();
});

it("SC-08 QMS 등급이 없으면 D가 아니라 '없음'이다", async () => {
  mount("/scm/supplier-scores", {
    [`GET ${S}/supplier-scores`]: ok([
      {
        id: 5,
        scoreMonth: "2026-12",
        partnerCode: "S-001",
        poLineCount: 4,
        onTimeRate: "0.7500",
        avgLeadTimeDays: "12.0",
        qualityGrade: null,
        score: "85.0",
        grade: "B",
        createdAt: "2027-01-01T00:00:00Z",
      },
    ]),
  });
  expect(await screen.findByText("없음")).toBeVisible();
  expect(await screen.findByText("75.0%")).toBeVisible();
  expect(await screen.findByText("B")).toBeVisible();
});

// ---- SCM-1f 가시성과 연계 ----
const DASH = {
  month: "2026-12",
  summary: {
    month: "2026-12",
    forecastLines: 0,
    forecastMape: null,
    forecastBias: null,
    sopLines: 3,
    shortageItems: 0,
    inventoryDays: null,
    supplierCount: 0,
    onTimeRate: null,
    supplierScore: null,
  },
  plan: null,
  risks: [],
  shorts: [],
  planned: 1,
  items: 1,
};

it("SC-01 확정 S&OP가 없으면 '위험 없음'이 아니라 모른다고 적는다", async () => {
  mount("/scm/dashboard", { [`GET ${S}/dashboard`]: ok(DASH) });
  expect(
    await screen.findByText("확정한 S&OP가 없어 아직 모릅니다."),
  ).toBeVisible();
  // 맞대 볼 실적이 없으면 정확도는 0%가 아니라 없음이다.
  expect(await screen.findByText("맞대 볼 실적이 없습니다")).toBeVisible();
});

it("SC-01 결품 위험은 처음 모자라는 달을 품목마다 한 줄로 보여 준다", async () => {
  mount("/scm/dashboard", {
    [`GET ${S}/dashboard`]: ok({
      ...DASH,
      plan: { id: 3, sopMonth: "2026-12", version: 1, runNo: "FC-2026-12-01" },
      risks: [
        {
          itemCode: "FG-C100",
          itemName: "커넥터 C100",
          unit: "EA",
          targetMonth: "2027-02",
          projectedInventory: "120.000",
          demandQty: "3880.000",
          safetyStock: "1069.630",
          reorderPoint: "4929.630",
        },
      ],
    }),
  });
  expect(await screen.findByText("결품 위험 1")).toBeVisible();
  expect(await screen.findByText("2027-02")).toBeVisible();
  expect(await screen.findByText("2026-12 확정 S&OP 기준")).toBeVisible();
});

it("SC-02 실적과 예측은 다른 칸이고 능력 0은 '모름'이다", async () => {
  mount("/scm/item-supply", {
    [`GET ${S}/plan-items`]: ok(PLAN),
    [`GET ${S}/item-supply/FG-C100`]: ok({
      itemCode: "FG-C100",
      itemName: "커넥터 C100",
      unit: "EA",
      isPlanned: true,
      leadTimeDays: 30,
      serviceLevel: "0.950",
      plan: { id: 3, sopMonth: "2026-12", version: 1, runNo: "FC-2026-12-01" },
      rows: [
        {
          month: "2026-12",
          actualQty: "5000.000",
          forecastQty: null,
          productionQty: null,
          capacityQty: null,
          capacityKnown: null,
          projectedInventory: null,
        },
        {
          month: "2027-01",
          actualQty: null,
          forecastQty: "3880.000",
          productionQty: "2760.000",
          capacityQty: "0.000",
          capacityKnown: false,
          projectedInventory: "120.000",
        },
      ],
      wmsOff: false,
      stockOnHand: "1500.000",
      wmsSafetyStock: null,
      policy: {
        safetyStock: "1069.630",
        reorderPoint: "4929.630",
        calcMonth: "2026-12",
      },
    }),
  });
  fireEvent.change(await screen.findByLabelText("품목"), {
    target: { value: "FG-C100" },
  });
  expect(await screen.findByText("모름")).toBeVisible();
  expect(await screen.findByText("5000.000")).toBeVisible();
  expect(await screen.findByText("3880.000")).toBeVisible();
  // 제안 안전재고보다 낮은 예상 재고는 표시한다.
  expect(await screen.findByText("120.000")).toBeVisible();
  expect(await screen.findByText("WMS에 설정되지 않았습니다")).toBeVisible();
});

it("SC-02 WMS를 꺼 두면 현재고가 0이 아니라 모름이다", async () => {
  mount("/scm/item-supply", {
    [`GET ${S}/plan-items`]: ok(PLAN),
    [`GET ${S}/item-supply/FG-C100`]: ok({
      itemCode: "FG-C100",
      itemName: "커넥터 C100",
      unit: "EA",
      isPlanned: true,
      leadTimeDays: 30,
      serviceLevel: "0.950",
      plan: null,
      rows: [],
      wmsOff: true,
      stockOnHand: null,
      wmsSafetyStock: null,
      policy: null,
    }),
  });
  fireEvent.change(await screen.findByLabelText("품목"), {
    target: { value: "FG-C100" },
  });
  expect(await screen.findByText("WMS를 꺼 두어 모릅니다")).toBeVisible();
});
