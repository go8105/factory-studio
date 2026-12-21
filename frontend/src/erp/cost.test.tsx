// DSN-11 1i 원가·예산·자산: E-27·E-28·E-42·E-43
import { fireEvent, screen } from "@testing-library/react";
import { expect, it } from "vitest";
import { mount } from "./test-support";

it("원가 계산은 어디서 수량을 읽는지 먼저 말한다", async () => {
  mount("/erp/cost-runs");
  expect(await screen.findByRole("note")).toHaveTextContent(/WMS/);
  expect(screen.getByRole("note")).toHaveTextContent(/MES 완제품 입고/);
  // 재료비 배부의 한계를 숨기지 않는다.
  expect(screen.getByRole("note")).toHaveTextContent(
    /재료비도 생산 수량 비율로 나눕니다/,
  );
});

it("작성 중인 원가만 확정·삭제 단추를 가진다", async () => {
  mount("/erp/cost-runs");
  expect(await screen.findByText("2026-08")).toBeVisible();
  expect(screen.getByRole("button", { name: "확정" })).toBeVisible();
  expect(screen.getByRole("button", { name: "삭제" })).toBeVisible();
});

it("보기를 누르면 평가와 배부를 함께 보여 준다", async () => {
  mount("/erp/cost-runs");
  fireEvent.click(await screen.findByRole("button", { name: "보기" }));
  expect(await screen.findByText("RM-001 원재료 가")).toBeVisible();
  expect(screen.getByText("제조원가 배부")).toBeVisible();
  expect(screen.getByText("16,608원")).toBeVisible();
});

it("이익 분석은 원가를 모르는 수량을 0원으로 보지 않는다", async () => {
  mount("/erp/profit");
  expect(await screen.findByText(/원가를 모르는 출고가/)).toBeVisible();
  expect(screen.getByText("원가 없음")).toBeVisible();
});

it("예산은 실적과 남은 예산을 함께 보여 준다", async () => {
  mount("/erp/budgets");
  fireEvent.click(await screen.findByRole("button", { name: "보기" }));
  expect(await screen.findByText("2026-08")).toBeVisible();
  expect(screen.getByText("-200,000원")).toBeVisible();
  expect(screen.getByText(/예산 2,000,000원 · 실적 1,200,000원/)).toBeVisible();
});

it("확정한 예산에는 편집 단추가 없다", async () => {
  mount("/erp/budgets");
  fireEvent.click(await screen.findByRole("button", { name: "보기" }));
  expect(await screen.findByText("2026-08")).toBeVisible();
  expect(screen.queryByRole("button", { name: "명세 편집" })).toBeNull();
  expect(screen.getByRole("button", { name: "새 버전" })).toBeVisible();
});

it("고정자산은 장부가와 상각 이력을 함께 보여 준다", async () => {
  mount("/erp/fixed-assets");
  expect(await screen.findByText("40,800,000원")).toBeVisible();
  expect(screen.getByText("JV-20260831-001")).toBeVisible();
  expect(screen.getByRole("button", { name: "상각 실행" })).toBeVisible();
});

it("고정자산 화면은 달 단위로만 센다고 적는다", async () => {
  mount("/erp/fixed-assets");
  expect(await screen.findByRole("note")).toHaveTextContent(
    /달 단위로만 셉니다/,
  );
});
