// DSN-11 1h 채권·채무·자금: E-38~E-41
import { fireEvent, screen } from "@testing-library/react";
import { expect, it } from "vitest";
import { mount } from "./test-support";

it("연령 분석은 저장하지 않는다고 먼저 말한다", async () => {
  mount("/erp/aging");
  expect(await screen.findByRole("note")).toHaveTextContent(
    /저장하지 않습니다/,
  );
  expect(screen.getByRole("note")).toHaveTextContent(/연체가 아니라 '미도래'/);
});

it("만기를 모르는 잔액은 미도래 칸에 담긴다", async () => {
  mount("/erp/aging");
  expect(await screen.findByText("C-001 고객 가")).toBeVisible();
  // 값이 0뿐인 구간 열은 DataTable이 접는다. 담긴 칸만 보인다.
  expect(screen.getByText("미도래")).toBeVisible();
  expect(screen.getAllByText("1,827,800원").length).toBeGreaterThan(0);
});

it("상계할 짝이 없으면 단추가 잠기고 이유를 적는다", async () => {
  mount("/erp/aging");
  expect(await screen.findByRole("button", { name: "상계" })).toBeDisabled();
  expect(screen.getByRole("note")).toHaveTextContent(/상계할 수 없습니다/);
});

it("계좌 화면은 은행에서 가져오지 않는다고 말한다", async () => {
  mount("/erp/bank-accounts");
  expect(await screen.findByText(/은행에서 가져오지 않습니다/)).toBeVisible();
  expect(await screen.findByText("수금 입금(합성)")).toBeVisible();
});

it("카드 사용 내역은 전표·제외를 사람이 고른다", async () => {
  mount("/erp/corporate-cards");
  expect(await screen.findByText("합성문구 사무용품")).toBeVisible();
  expect(screen.getByRole("button", { name: "비용 전표" })).toBeVisible();
  expect(screen.getByRole("button", { name: "제외" })).toBeVisible();
});

it("비용 계정이 비면 고르라고 적는다", async () => {
  mount("/erp/corporate-cards");
  expect(await screen.findByText("고르세요")).toBeVisible();
});

it("자금 계획은 만기 예정액을 합쳐 잔고를 낸다", async () => {
  mount("/erp/cash-plan");
  expect(await screen.findByText("채권 만기")).toBeVisible();
  expect(screen.getByRole("note")).toHaveTextContent(/저장하지 않고/);
  fireEvent.click(screen.getByRole("button", { name: "예정 항목 등록" }));
  expect(screen.getByLabelText("예정일")).toBeVisible();
});
