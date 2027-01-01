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
