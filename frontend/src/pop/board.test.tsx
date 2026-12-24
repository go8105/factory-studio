// POP-1f 조회·호출 화면 (T-02·T-16·T-17·T-22). 여기서 보는 것은 **현장이 다음에 할 수 있는
// 것**이다: 목표가 어디서 오는지, 이미 부른 사람을 또 부르지 않는지, 반영된 입력에는
// 되돌릴 단추를 내밀지 않는지.
import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { expect, it } from "vitest";
import {
  mount,
  session,
  warehouseSession,
  warehouseTerminal,
} from "./test-support";

const entry = {
  id: 1,
  entryNo: "PE-20261224-0001",
  entryKind: "ARRIVE",
  confirmedAt: "2026-12-24T01:00:00Z",
  barcodeValue: "LOT-0001",
  lotNo: "LOT-0001",
  equipmentCode: null,
  packingNo: null,
  itemCode: null,
  locationCode: null,
  toLocationCode: null,
  docNo: null,
  qty: null,
  goodQty: null,
  defectQty: null,
  unit: null,
  reasonCode: null,
  note: null,
  cancelsEntryNo: null,
  resubmitOfEntryNo: null,
  cancelledByEntryNo: null,
  lineCount: 0,
  importResult: null,
};

it("T-02 생산 단말은 이 공정의 다음 LOT을 보여 준다", async () => {
  mount("/pop/tasks");
  expect(await screen.findByText("LOT-0001")).toBeInTheDocument();
  expect(screen.getByText("1. 사출")).toBeInTheDocument();
  expect(screen.getByText("대기")).toBeInTheDocument();
});

it("T-02 창고 단말은 구역에서 기다리는 지시를 보여 준다", async () => {
  mount("/pop/tasks", {
    terminals: [warehouseTerminal],
    session: warehouseSession,
    tasks: {
      terminalCode: "T-WH1",
      terminalName: "창고 핸디",
      mode: "WAREHOUSE",
      locationCode: "R-A01",
      solutionOff: false,
      tasks: [
        {
          entryKind: "PUTAWAY",
          docNo: "PT-20261224-001",
          lineNo: null,
          lineId: null,
          itemCode: "RM-PBT",
          itemName: "PBT 수지",
          lotNo: "LOT-PUT",
          unit: "KG",
          qty: "20.000",
          fromLocation: "R-A01",
          toLocation: "R-A02",
        },
      ],
    },
  });
  const row = (await screen.findByText("PT-20261224-001")).closest("tr")!;
  expect(within(row).getByText("적치")).toBeInTheDocument();
  expect(within(row).getByText("R-A02")).toBeInTheDocument();
});

it("T-02는 솔루션이 꺼진 것과 할 일이 없는 것을 가른다", async () => {
  mount("/pop/tasks", {
    tasks: {
      terminalCode: "T-INJ1",
      terminalName: "사출 키오스크",
      mode: "PRODUCTION",
      locationCode: "INJ",
      solutionOff: true,
      tasks: [],
    },
  });
  expect(
    await screen.findByText(/MES를 사용하지 않습니다/),
  ).toBeInTheDocument();
});

it("T-16은 이미 올린 호출을 다시 부르지 않는다", async () => {
  mount("/pop/call", {
    session: true,
    calls: [
      {
        id: 3,
        callNo: "CL-20261224-001",
        callKind: "MATERIAL",
        status: "ACK",
        raisedAt: "2026-12-24T01:00:00Z",
        ackedAt: "2026-12-24T01:02:00Z",
        doneAt: null,
        responderName: "자재 반장",
        note: null,
        terminalCode: "T-INJ1",
        terminalName: "사출 키오스크",
        locationCode: "INJ",
        operatorCode: "OP-1001",
        operatorName: "현장 가",
      },
    ],
  });
  const buttons = within(
    await screen.findByRole("group", { name: "부를 사람" }),
  );
  const material = buttons.getByRole("button", { name: /자재/ });
  expect(material).toBeDisabled();
  expect(material).toHaveTextContent("오는 중");
  expect(buttons.getByRole("button", { name: "품질" })).toBeEnabled();
});

it("T-16 호출 단추는 그 종류를 올린다", async () => {
  const fetcher = mount("/pop/call", { session: true });
  const group = within(await screen.findByRole("group", { name: "부를 사람" }));
  await userEvent.click(group.getByRole("button", { name: "보전" }));
  await waitFor(() =>
    expect(
      fetcher.mock.calls.some(
        ([url, init]) =>
          String(url).endsWith("/pop/calls") &&
          (init as RequestInit)?.method === "POST" &&
          String((init as RequestInit)?.body).includes("MAINTENANCE"),
      ),
    ).toBe(true),
  );
});

it("T-17 반영된 입력에는 취소 단추가 없다", async () => {
  mount("/pop/my-entries", {
    session: true,
    entries: [
      {
        ...entry,
        importResult: {
          result: "APPLIED",
          rejectReason: null,
          importedAt: "2026-12-24T01:05:00Z",
        },
      },
    ],
  });
  expect(await screen.findByText("반영됨")).toBeInTheDocument();
  expect(screen.queryByRole("button", { name: "취소" })).toBeNull();
});

it("T-17 거부된 입력은 고쳐서 다시 낼 수 있다", async () => {
  mount("/pop/my-entries", {
    session: true,
    entries: [
      {
        ...entry,
        entryKind: "COMPLETE",
        goodQty: "90.000",
        defectQty: "10.000",
        importResult: {
          result: "REJECTED",
          rejectReason: "양품+불량이 투입 수량과 다릅니다.",
          importedAt: "2026-12-24T01:05:00Z",
        },
      },
    ],
  });
  await userEvent.click(
    await screen.findByRole("button", { name: "다시 제출" }),
  );
  expect(screen.getByLabelText("양품")).toHaveValue("90");
  expect(screen.getByLabelText("불량")).toHaveValue("10");
  expect(screen.getByText(/PE-20261224-0001 다시 제출/)).toBeInTheDocument();
});

it("T-17 명세가 붙은 입력은 여기서 다시 내지 않는다", async () => {
  mount("/pop/my-entries", {
    session: true,
    entries: [
      {
        ...entry,
        entryKind: "COMPLETE",
        lineCount: 2,
        importResult: {
          result: "REJECTED",
          rejectReason: "불량 수량이 맞지 않습니다.",
          importedAt: "2026-12-24T01:05:00Z",
        },
      },
    ],
  });
  expect(await screen.findByText(/거부 —/)).toBeInTheDocument();
  expect(screen.queryByRole("button", { name: "다시 제출" })).toBeNull();
});

it("T-22는 이름을 적어야 호출을 받는다", async () => {
  mount("/pop/calls", {
    calls: [
      {
        id: 4,
        callNo: "CL-20261224-002",
        callKind: "QUALITY",
        status: "OPEN",
        raisedAt: "2026-12-24T01:00:00Z",
        ackedAt: null,
        doneAt: null,
        responderName: null,
        note: "치수가 이상합니다",
        terminalCode: "T-INJ1",
        terminalName: "사출 키오스크",
        locationCode: "INJ",
        operatorCode: "OP-1001",
        operatorName: session.operatorName,
      },
    ],
  });
  const take = await screen.findByRole("button", { name: "받기" });
  expect(take).toBeDisabled();
  await userEvent.type(screen.getByLabelText("받는 사람"), "품질 가");
  expect(take).toBeEnabled();
});
