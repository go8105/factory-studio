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
