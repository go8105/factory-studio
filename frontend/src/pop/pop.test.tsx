// DSN-22 1c 현장 단말: T-01 시작·교대, T-20 단말·작업자 관리
import { fireEvent, screen, waitFor } from "@testing-library/react";
import { expect, it } from "vitest";
import { mount } from "./test-support";

it("아무도 서 있지 않으면 바코드를 찍으라고 말한다", async () => {
  mount("/pop/station");
  expect(await screen.findByText("작업자 바코드를 찍으세요")).toBeVisible();
  // 커서는 자료가 온 뒤 다시 잡힌다. 병렬 실행에서는 그 사이를 기다려야 한다.
  await waitFor(() =>
    expect(screen.getByLabelText("작업자 바코드")).toHaveFocus(),
  );
});

it("서 있는 사람은 크게, 언제부터인지와 함께 보인다", async () => {
  mount("/pop/station", { session: true });
  expect(await screen.findByText("현장 가")).toBeVisible();
  expect(screen.getByText(/부터 서 있습니다/)).toBeVisible();
  expect(screen.getByRole("button", { name: "단말 닫기" })).toBeVisible();
});

it("서 있는 사람이 있으면 단추가 '교대'가 된다", async () => {
  mount("/pop/station", { session: true });
  expect(await screen.findByRole("button", { name: "교대" })).toBeVisible();
});

it("스캐너가 없어도 골라 넣을 수 있다", async () => {
  mount("/pop/station");
  const pick = await screen.findByRole("button", { name: "OP-1001 현장 가" });
  fireEvent.click(pick);
  expect(screen.getByLabelText("작업자 바코드")).toHaveValue("OP-1001");
});

it("숫자판은 찍은 글자를 스캔 칸에 넣는다", async () => {
  mount("/pop/station");
  fireEvent.click(await screen.findByRole("button", { name: "1" }));
  fireEvent.click(screen.getByRole("button", { name: "2" }));
  expect(screen.getByLabelText("작업자 바코드")).toHaveValue("12");
  fireEvent.click(screen.getByRole("button", { name: "←" }));
  expect(screen.getByLabelText("작업자 바코드")).toHaveValue("1");
});

it("창고 작업자는 생산 단말의 고르기 목록에 없다", async () => {
  mount("/pop/station");
  expect(
    await screen.findByRole("button", { name: "OP-1001 현장 가" }),
  ).toBeVisible();
  expect(screen.queryByRole("button", { name: "OP-2001 창고 다" })).toBeNull();
});

it("단말이 없으면 먼저 등록하라고 말한다", async () => {
  mount("/pop/station", { terminals: [] });
  expect(await screen.findByText(/사용 중인 단말이 없습니다/)).toBeVisible();
});

it("관리 화면은 단말과 작업자를 함께 보여 준다", async () => {
  mount("/pop/terminals");
  expect(await screen.findByText("T-INJ1")).toBeVisible();
  expect(await screen.findByText("OP-1001")).toBeVisible();
  // 두 기준정보가 한 화면에 있다는 것은 작업자 쪽 안내로 확인한다.
  // 화면 안내는 접힌 <details> 안이라 '보인다'가 아니라 '있다'로 본다.
  expect(
    screen.getByText(/MES 작업자와 코드가 같아도 다른 행입니다/),
  ).toBeInTheDocument();
});
