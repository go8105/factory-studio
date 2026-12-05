// DSN-11 1g 세무: E-36 진행 단계·E-37 집계
import { fireEvent, screen } from "@testing-library/react";
import { expect, it } from "vitest";
import { mount } from "./test-support";

const E = "/api/v1/erp";
const list = (data: unknown[]) => ({ status: 200, body: { data } });
const invoice = (over: Record<string, unknown> = {}) => ({
  id: 8,
  salesRecordId: 3,
  partnerId: 1,
  status: "failed",
  approvalNo: "SYNTH-TI-0003",
  issuedOn: "2026-09-10",
  totalAmount: "3990580.00",
  recognizedAt: "2026-09-09T01:00:00Z",
  shipmentNo: "SH-0003",
  businessNo: null,
  transmitMessage:
    "거래처 사업자등록번호가 없어 국세청이 자료를 받지 않습니다.",
  cancelledAt: null,
  ...over,
});

it("국세청에 보내지 않는다고 먼저 말한다", async () => {
  mount("/erp/tax-invoices", { [`GET ${E}/tax-invoices`]: list([]) });
  expect(await screen.findByRole("note")).toHaveTextContent(
    /국세청에 보내지 않습니다/,
  );
});

it("전송 실패는 사유와 사업자등록번호 없음을 함께 보여 준다", async () => {
  mount("/erp/tax-invoices", { [`GET ${E}/tax-invoices`]: list([invoice()]) });
  expect(await screen.findByText("전송실패")).toBeVisible();
  expect(screen.getByText(/국세청이 자료를 받지 않습니다/)).toBeVisible();
  expect(screen.getByText(/E-15에서 채우세요/)).toBeVisible();
  expect(screen.getByRole("button", { name: "재전송" })).toBeVisible();
});

it("전송 중인 것만 결과를 받는다", async () => {
  mount("/erp/tax-invoices", {
    [`GET ${E}/tax-invoices`]: list([invoice({ status: "transmitting" })]),
  });
  expect(
    await screen.findByRole("button", { name: "결과 받기" }),
  ).toBeVisible();
  expect(screen.queryByRole("button", { name: "전송" })).toBeNull();
});

it("매입 탭은 전표와의 차이를 적는다", async () => {
  mount("/erp/tax-invoices", { [`GET ${E}/tax-invoices`]: list([]) });
  fireEvent.click(await screen.findByRole("button", { name: "매입" }));
  expect(await screen.findByText("PI-0002")).toBeVisible();
  expect(screen.getByText("-1,000원")).toBeVisible();
  expect(screen.getByRole("button", { name: "국세청 조회" })).toBeVisible();
});

it("부가세 집계는 신고 전송이 없다고 말한다", async () => {
  mount("/erp/vat-returns");
  expect(await screen.findByRole("note")).toHaveTextContent(
    /신고 전송은 없습니다/,
  );
  // 안내 문구는 목록보다 먼저 그려진다. 금액은 기다려서 본다.
  expect(await screen.findByText("132,280원")).toBeVisible();
});

it("사업자등록번호가 빈 합계표 줄은 '없음'으로 보인다", async () => {
  mount("/erp/vat-returns");
  expect(await screen.findByText("없음")).toBeVisible();
});
