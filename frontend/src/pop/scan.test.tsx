// DSN-22 1d 생산 스캔: T-03~T-09는 한 엔진이고 선언만 다르다.
import { fireEvent, screen, waitFor } from "@testing-library/react";
import { expect, it } from "vitest";
import {
  mount,
  scanned,
  scannedItem,
  scannedLocation,
  scannedWarehouseLot,
  warehouseSession,
  warehouseTerminal,
} from "./test-support";

async function scan(path: string, allowed?: string[]) {
  const fetcher = mount(path, {
    session: true,
    scan: allowed ? { ...scanned, state: "ready", allowed } : scanned,
  });
  const box = await screen.findByLabelText(/라벨|바코드|번호/);
  fireEvent.change(box, { target: { value: "LOT-0001" } });
  fireEvent.click(screen.getByRole("button", { name: "확인" }));
  return fetcher;
}

it("작업자가 서 있지 않으면 입력을 받지 않는다", async () => {
  mount("/pop/arrive");
  expect(await screen.findByText(/먼저 시작·교대/)).toBeVisible();
  expect(screen.queryByLabelText("LOT 라벨")).toBeNull();
});

it("거부된 스캔은 사유를 보여 주고 확정 카드를 열지 않는다", async () => {
  mount("/pop/arrive", {
    session: true,
    scan: {
      ...scanned,
      result: "REJECT",
      message: "등록되지 않은 바코드입니다.",
    },
  });
  const box = await screen.findByLabelText("LOT 라벨");
  fireEvent.change(box, { target: { value: "NOPE" } });
  fireEvent.click(screen.getByRole("button", { name: "확인" }));
  expect(await screen.findByRole("alert")).toHaveTextContent(
    "등록되지 않은 바코드입니다.",
  );
  expect(screen.queryByRole("button", { name: "확정" })).toBeNull();
});

it("할 수 있는 것만 단추로 나온다 — 진행 중 LOT에는 시작이 없다", async () => {
  await scan("/pop/work");
  expect(await screen.findByRole("button", { name: "확정" })).toBeVisible();
  expect(screen.queryByRole("button", { name: "작업 시작" })).toBeNull();
});

it("완료 화면은 투입 수량을 미리 채운다", async () => {
  await scan("/pop/work");
  expect(await screen.findByLabelText("양품")).toHaveValue("1000");
  expect(screen.getByLabelText("불량")).toHaveValue("0");
  expect(screen.getByText(/사출 투입 1,000/)).toBeVisible();
});

it("확정은 스캔한 코드를 주 칸에 담아 보낸다", async () => {
  const fetcher = await scan("/pop/arrive", ["ARRIVE", "START"]);
  fireEvent.click(await screen.findByRole("button", { name: "확정" }));
  await waitFor(() => {
    const call = fetcher.mock.calls.find(
      ([url, init]) =>
        String(url).endsWith("/pop/entries") && init?.method === "POST",
    );
    expect(JSON.parse(String(call?.[1]?.body))).toMatchObject({
      entryKind: "ARRIVE",
      lotNo: "LOT-0001",
    });
  });
});

it("검사 화면은 기준 범위와 함께 항목을 보여 준다", async () => {
  await scan("/pop/inspection");
  expect(await screen.findByLabelText(/외경 \(9.9~10.1 mm\)/)).toBeVisible();
  expect(screen.getByRole("button", { name: "초물" })).toBeVisible();
});

it("최근 입력은 반영 결과를 그대로 보여 준다", async () => {
  mount("/pop/arrive", {
    session: true,
    entries: [
      {
        id: 1,
        entryNo: "PE-20261223-0001",
        entryKind: "ARRIVE",
        confirmedAt: "2026-12-23T01:00:00Z",
        lotNo: "LOT-0001",
        packingNo: null,
        qty: null,
        goodQty: null,
        defectQty: null,
        importResult: {
          result: "REJECTED",
          rejectReason: "다음에 시작할 공정이 없습니다.",
          importedAt: "2026-12-23T01:01:00Z",
        },
      },
    ],
  });
  expect(await screen.findByText("PE-20261223-0001")).toBeVisible();
  expect(
    screen.getByText(/거부 — 다음에 시작할 공정이 없습니다./),
  ).toBeVisible();
});

it("보조 스캔이 거부되면 확정하지 못한다 — 오투입은 그 자리에서 막는다", async () => {
  mount("/pop/issue", {
    session: true,
    scan2: {
      ...scanned,
      result: "REJECT",
      message: "등록되지 않은 바코드입니다.",
    },
  });
  const box = await screen.findByLabelText("작업 LOT 라벨");
  fireEvent.change(box, { target: { value: "LOT-0001" } });
  fireEvent.click(screen.getByRole("button", { name: "확인" }));
  const material = await screen.findByLabelText("자재 LOT");
  fireEvent.change(material, { target: { value: "NOPE" } });
  fireEvent.keyDown(material, { key: "Enter" });
  expect(await screen.findByRole("alert")).toHaveTextContent(
    "등록되지 않은 바코드입니다.",
  );
  expect(screen.getByRole("button", { name: "확정" })).toBeDisabled();
});

// ---- 1e 창고 스캔: 같은 엔진, 선언만 다르다 (T-10~T-15) ----

async function warehouse(path: string, scan: unknown, label: RegExp) {
  const fetcher = mount(path, {
    session: warehouseSession,
    terminals: [warehouseTerminal],
    scan,
  });
  const box = await screen.findByLabelText(label);
  fireEvent.change(box, { target: { value: "X" } });
  fireEvent.click(screen.getByRole("button", { name: "확인" }));
  return fetcher;
}

it("창고 화면은 창고 단말만 고른다", async () => {
  mount("/pop/receiving", { session: true });
  expect(await screen.findByText(/사용 중인 창고 단말이/)).toBeVisible();
});

it("입고 검수는 찍은 품목이 걸린 예정과 수량을 보여 준다", async () => {
  await warehouse("/pop/receiving", scannedItem, /품목 바코드/);
  expect(await screen.findByText(/IN-20261224-001/)).toBeVisible();
  // 지시가 하나뿐이면 현장이 고를 것이 없다 — 수량은 미리 차 있다.
  expect(screen.getByLabelText("합격 수량")).toHaveValue("100");
});

it("실사는 장부 수량을 보여 주지 않고 셀 줄만 준다", async () => {
  await warehouse("/pop/counting", scannedLocation, /위치 바코드/);
  expect(await screen.findByLabelText(/PBT 수지 \(KG\)/)).toHaveValue("");
  expect(screen.queryByLabelText(/장부/)).toBeNull();
});

it("적치 확정은 찍은 보관 위치를 함께 보낸다", async () => {
  const fetcher = await warehouse(
    "/pop/putaway",
    scannedWarehouseLot,
    /LOT 라벨/,
  );
  const place = await screen.findByLabelText("보관 위치");
  fireEvent.change(place, { target: { value: "r-a02" } });
  fireEvent.click(screen.getAllByRole("button", { name: "확인" })[1]);
  fireEvent.click(await screen.findByRole("button", { name: "확정" }));
  await waitFor(() => {
    const call = fetcher.mock.calls.find(
      ([url, init]) =>
        String(url).endsWith("/pop/entries") && init?.method === "POST",
    );
    expect(JSON.parse(String(call?.[1]?.body))).toMatchObject({
      entryKind: "PUTAWAY",
      lotNo: "LOT-PUT",
      toLocationCode: "R-A02",
    });
  });
});
