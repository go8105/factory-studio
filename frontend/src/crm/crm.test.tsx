// CRM-1c 화면 — CR-02 잠재 고객 · CR-03 고객사 · CR-10 영업 담당자.
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { expect, it, vi } from "vitest";
import { App } from "../app/App";

const C = "/api/v1/crm";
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

const lead = (over: Record<string, unknown> = {}) => ({
  id: 1,
  leadNo: "LD-20261230-001",
  companyName: "합성전자",
  contactName: "김담당",
  phone: "02-000-0001",
  email: null,
  source: "EXHIBITION",
  interest: "커넥터 C100",
  status: "QUALIFIED",
  closedAt: null,
  disqualifyReason: null,
  campaignId: null,
  campaignName: null,
  repId: 1,
  repCode: "R-001",
  repName: "영업 가",
  convertedAccountId: null,
  accountCode: null,
  accountName: null,
  ...over,
});
const REPS = [
  {
    id: 1,
    code: "R-001",
    name: "영업 가",
    erpEmployeeCode: null,
    hrEmployeeCode: "E-001",
    isActive: true,
  },
];

it("CR-02 자격 확인 전에는 전환 단추가 없다", async () => {
  mount("/crm/leads", {
    [`GET ${C}/leads`]: ok([lead({ status: "CONTACTED" })]),
    [`GET ${C}/sales-reps`]: ok(REPS),
  });
  fireEvent.click(await screen.findByRole("button", { name: "진행" }));
  expect(
    await screen.findByRole("button", { name: "자격 확인" }),
  ).toBeVisible();
  expect(screen.queryByRole("button", { name: "고객사로 전환" })).toBeNull();
});

it("CR-02 전환은 고객사 코드만 새로 받는다", async () => {
  const fetcher = mount("/crm/leads", {
    [`GET ${C}/leads`]: ok([lead()]),
    [`GET ${C}/sales-reps`]: ok(REPS),
    [`POST ${C}/leads/1/convert`]: ok(lead({ status: "CONVERTED" }), 201),
  });
  fireEvent.click(await screen.findByRole("button", { name: "진행" }));
  fireEvent.click(await screen.findByRole("button", { name: "고객사로 전환" }));
  const code = await screen.findByLabelText("고객사 코드");
  // 코드를 적기 전에는 누를 수 없다.
  expect(screen.getByRole("button", { name: "전환 확정" })).toBeDisabled();
  fireEvent.change(code, { target: { value: "a-001" } });
  fireEvent.click(screen.getByRole("button", { name: "전환 확정" }));
  await waitFor(() =>
    expect(sent(fetcher, "POST", "/convert")).toHaveLength(1),
  );
  // 대문자로 올라간다. 이름·연락처는 리드에서 따라오므로 보내지 않는다.
  expect(
    JSON.parse(String(sent(fetcher, "POST", "/convert")[0][1]!.body)),
  ).toEqual({
    code: "A-001",
    industry: null,
    businessNo: null,
    address: null,
  });
});

it("CR-02 실격은 사유를 적어야 누를 수 있다", async () => {
  mount("/crm/leads", {
    [`GET ${C}/leads`]: ok([lead({ status: "NEW" })]),
    [`GET ${C}/sales-reps`]: ok(REPS),
  });
  fireEvent.click(await screen.findByRole("button", { name: "진행" }));
  fireEvent.click(await screen.findByRole("button", { name: "실격" }));
  const reason = await screen.findByLabelText("실격 사유");
  expect(screen.getByRole("button", { name: "실격 확정" })).toBeDisabled();
  fireEvent.change(reason, { target: { value: "예산 없음" } });
  expect(screen.getByRole("button", { name: "실격 확정" })).toBeEnabled();
});

it("CR-03 ERP 거래처가 없으면 '아직 없음'으로 말한다", async () => {
  mount("/crm/accounts", {
    [`GET ${C}/accounts`]: ok([
      {
        id: 1,
        code: "A-001",
        name: "합성전자",
        industry: "전자부품",
        businessNo: null,
        address: null,
        tags: "커넥터",
        repId: 1,
        erpPartnerCode: null,
        isActive: true,
      },
    ]),
    [`GET ${C}/sales-reps`]: ok(REPS),
  });
  expect(await screen.findByText("아직 없음")).toBeVisible();
  // 안내는 공통 ScreenIntro(접힌 details) 안이라 펼치기 전에는 보이지 않는다.
  expect(
    screen.getByText(/ERP 거래처 코드는 여기서 적지 않습니다/),
  ).toBeInTheDocument();
});

// ── CRM-1d — CR-04 영업 기회 · CR-05 파이프라인 ──────────────────────────────

const opp = (over: Record<string, unknown> = {}) => ({
  id: 1,
  oppNo: "OPP-20261230-001",
  title: "커넥터 연간 계약",
  stage: "QUOTE",
  probability: 60,
  amount: "12000000",
  currency: "KRW",
  expectedCloseOn: "2027-03-31",
  competitor: null,
  lostReason: null,
  erpOrderNo: null,
  closedAt: null,
  accountId: 1,
  accountCode: "A-001",
  accountName: "합성전자",
  erpPartnerCode: null,
  repId: 1,
  repCode: "R-001",
  repName: "영업 가",
  campaignId: null,
  campaignName: null,
  itemCount: 1,
  openRequestNo: null,
  stageSince: "2026-12-01T00:00:00Z",
  ...over,
});
const ITEM = {
  id: 1,
  lineNo: 1,
  itemCode: "FG-C100",
  itemName: "커넥터 C100",
  qty: "1000.000",
  targetPrice: "800.0000",
};

it("CR-04 수주는 ERP 수주 번호를 적어야 누를 수 있다", async () => {
  mount("/crm/opportunities", {
    [`GET ${C}/opportunities`]: ok([opp()]),
    [`GET ${C}/accounts`]: ok([]),
    [`GET ${C}/sales-reps`]: ok(REPS),
    [`GET ${C}/opportunities/OPP-20261230-001`]: ok({
      ...opp(),
      items: [ITEM],
      history: [
        {
          id: 1,
          fromStage: null,
          toStage: "DISCOVERY",
          changedAt: "2026-12-01T00:00:00Z",
        },
      ],
      requests: [],
    }),
  });
  fireEvent.click(await screen.findByRole("button", { name: "품목·단계" }));
  fireEvent.click(await screen.findByRole("button", { name: "수주" }));
  const order = await screen.findByLabelText("ERP 수주 번호");
  expect(screen.getByRole("button", { name: "수주 확정" })).toBeDisabled();
  fireEvent.change(order, { target: { value: "SO-0001" } });
  expect(screen.getByRole("button", { name: "수주 확정" })).toBeEnabled();
});

it("CR-04 견적 단계가 아니면 견적 요청 단추가 없다", async () => {
  mount("/crm/opportunities", {
    [`GET ${C}/opportunities`]: ok([
      opp({ stage: "PROPOSAL", probability: 40 }),
    ]),
    [`GET ${C}/accounts`]: ok([]),
    [`GET ${C}/sales-reps`]: ok(REPS),
    [`GET ${C}/opportunities/OPP-20261230-001`]: ok({
      ...opp({ stage: "PROPOSAL", probability: 40 }),
      items: [ITEM],
      history: [],
      requests: [],
    }),
  });
  fireEvent.click(await screen.findByRole("button", { name: "품목·단계" }));
  expect(await screen.findByText("관심 품목 1")).toBeVisible();
  expect(screen.queryByRole("button", { name: "견적 요청" })).toBeNull();
});

it("CR-05 칸반은 열린 다섯 단계만 세우고 정체를 표시한다", async () => {
  mount("/crm/pipeline", {
    [`GET ${C}/pipeline`]: ok({
      month: null,
      staleDays: 30,
      stages: [
        { stage: "DISCOVERY", probability: 10, rows: [] },
        { stage: "QUALIFY", probability: 20, rows: [] },
        {
          stage: "PROPOSAL",
          probability: 40,
          rows: [
            {
              ...opp({ stage: "PROPOSAL", probability: 40 }),
              stageDays: 45,
              stale: true,
            },
          ],
        },
        { stage: "QUOTE", probability: 60, rows: [] },
        { stage: "NEGOTIATION", probability: 80, rows: [] },
      ],
    }),
  });
  expect(await screen.findByText("45일 정체")).toBeVisible();
  // 수주·실주 칸은 없다.
  expect(screen.queryByRole("region", { name: "수주" })).toBeNull();
  // 안내문과 합계 줄 둘 다 "예측"을 쓴다. 합계 금액으로 좁힌다.
  expect(screen.getByText("12,000,000원")).toBeVisible();
  expect(screen.getByText("4,800,000원")).toBeVisible();
});

// ── CRM-1e — CR-06 활동·할 일 · CR-07 고객 문의 · CR-08 캠페인 ───────────────

it("CR-07 품질이 아닌 문의에는 QMS 단추가 없다", async () => {
  const inquiry = {
    id: 1,
    inquiryNo: "INQ-20261230-001",
    kind: "DELIVERY",
    subject: "납기 문의",
    content: "언제 나가나요?",
    itemCode: null,
    lotNo: null,
    receivedAt: "2026-12-30T01:00:00Z",
    status: "OPEN",
    answer: null,
    answeredAt: null,
    closedAt: null,
    accountId: 1,
    accountCode: "A-001",
    accountName: "합성전자",
    erpPartnerCode: null,
    contactId: null,
    contactName: null,
  };
  mount("/crm/inquiries", {
    [`GET ${C}/inquiries`]: ok([inquiry]),
    [`GET ${C}/accounts`]: ok([]),
  });
  fireEvent.click(await screen.findByRole("button", { name: "진행" }));
  expect(await screen.findByRole("button", { name: "답변" })).toBeVisible();
  expect(screen.queryByRole("button", { name: "QMS 클레임으로" })).toBeNull();
});

it("CR-07 접수된 품질 문의만 QMS로 넘긴다", async () => {
  const quality = {
    id: 2,
    inquiryNo: "INQ-20261230-002",
    kind: "QUALITY",
    subject: "치수 불량",
    content: "핀 간격이 규격을 벗어납니다.",
    itemCode: "FG-C100",
    lotNo: "LT-0001",
    receivedAt: "2026-12-30T01:00:00Z",
    status: "OPEN",
    answer: null,
    answeredAt: null,
    closedAt: null,
    accountId: 1,
    accountCode: "A-001",
    accountName: "합성전자",
    erpPartnerCode: null,
    contactId: null,
    contactName: null,
  };
  const fetcher = mount("/crm/inquiries", {
    [`GET ${C}/inquiries`]: ok([quality]),
    [`GET ${C}/accounts`]: ok([]),
    [`POST ${C}/inquiries/2/transfer`]: ok({
      ...quality,
      status: "TRANSFERRED",
    }),
  });
  fireEvent.click(await screen.findByRole("button", { name: "진행" }));
  fireEvent.click(
    await screen.findByRole("button", { name: "QMS 클레임으로" }),
  );
  await waitFor(() =>
    expect(sent(fetcher, "POST", "/transfer")).toHaveLength(1),
  );
});

it("CR-08 리드가 없으면 전환율은 0%가 아니라 '없음'이다", async () => {
  mount("/crm/campaigns", {
    [`GET ${C}/campaigns`]: ok([
      {
        id: 1,
        code: "CP-2027",
        name: "2027 전시회",
        kind: "EXHIBITION",
        startOn: "2027-01-10",
        endOn: null,
        budget: "5000000",
      },
    ]),
    [`GET ${C}/campaigns/1/performance`]: ok({
      campaignId: 1,
      leadCount: 0,
      convertedCount: 0,
      conversionRate: null,
      opportunityCount: 0,
      wonAmount: "0",
    }),
  });
  fireEvent.click(await screen.findByRole("button", { name: "성과" }));
  expect(await screen.findByText("없음 (아직 리드가 없습니다)")).toBeVisible();
});

// ── CRM-1f — CR-01 대시보드 · CR-09 실적·예측 · 고객 360 ──────────────────────

const DASHBOARD = {
  today: "2026-12-30",
  month: "2026-12",
  pipeline: {
    openCount: 2,
    openAmount: "12000000",
    weighted: "7200000",
    wonAmount: "0",
  },
  openLeads: 1,
  openTasks: 3,
  lateTasks: 1,
  openInquiries: 2,
  staleOpps: 1,
  staleDays: 30,
  unlinkedAccounts: 0,
  erpOff: false,
  wonSuggestions: [],
  recent: [],
};

it("CR-01 ERP가 꺼지면 수주를 '모른다'고 적는다", async () => {
  mount("/crm/dashboard", {
    [`GET ${C}/dashboard`]: ok({
      ...DASHBOARD,
      erpOff: true,
      wonSuggestions: [],
    }),
  });
  expect(await screen.findByText(/수주를 모릅니다/)).toBeVisible();
});

it("CR-01 수주 확인 제안은 짐작인지 밝힌다", async () => {
  mount("/crm/dashboard", {
    [`GET ${C}/dashboard`]: ok({
      ...DASHBOARD,
      wonSuggestions: [
        {
          orderNo: "SO-0001",
          orderedOn: "2026-12-20",
          amount: "12000000",
          partnerCode: "C-001",
          partnerName: "가온전자",
          oppId: 1,
          oppNo: "OPP-20261230-001",
          oppTitle: "커넥터 연간 계약",
          oppAmount: "12000000",
          stage: "QUOTE",
          certain: false,
        },
      ],
    }),
  });
  expect(await screen.findByText("거래처가 같아 골랐습니다")).toBeVisible();
});

it("CR-09 닫힌 기회가 없으면 전환율은 0%가 아니라 '없음'이다", async () => {
  mount("/crm/performance", {
    [`GET ${C}/performance`]: ok({
      months: ["2026-12"],
      reps: [
        {
          id: 1,
          code: "SR-01",
          name: "박영업",
          openCount: 2,
          openAmount: "12000000",
          weighted: "7200000",
          wonCount: 0,
          wonAmount: "0",
          lostCount: 0,
          winRate: null,
        },
      ],
      forecast: [
        {
          month: "2026-12",
          openCount: 2,
          openAmount: "12000000",
          weighted: "7200000",
          wonAmount: "0",
        },
      ],
      byStage: {},
      staleDays: 30,
    }),
  });
  expect(await screen.findByText("없음 (닫힌 기회 없음)")).toBeVisible();
});

it("고객 360은 거래처가 없으면 ERP를 읽지 않고 안내한다", async () => {
  mount("/crm/accounts", {
    [`GET ${C}/accounts`]: ok([
      {
        id: 1,
        code: "C-001",
        name: "가온전자",
        industry: "전자부품",
        businessNo: null,
        address: null,
        tags: null,
        erpPartnerCode: null,
        repId: null,
        isActive: true,
      },
    ]),
    [`GET ${C}/sales-reps`]: ok([]),
    [`GET ${C}/partner-links`]: ok({ sourceOff: null, rows: [] }),
    [`GET ${C}/accounts/1/contacts`]: ok([]),
    [`GET ${C}/accounts/1/360`]: ok({
      accountId: 1,
      code: "C-001",
      name: "가온전자",
      erpPartnerCode: null,
      erpOff: false,
      trade: null,
      yearSales: null,
      grade: null,
      qmsOff: false,
      claims: [],
      tmsOff: false,
      deliveries: [],
    }),
  });
  fireEvent.click(await screen.findByRole("button", { name: "담당자" }));
  expect(await screen.findByText(/ERP 거래처가 아직 없습니다/)).toBeVisible();
});
