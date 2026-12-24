// POP 화면 검사용 흉내 서버. `/sessions/current`가 **두 개**라는 것에 주의한다 —
// core(로그인 세션)와 pop(단말 세션)이 같은 꼬리를 쓰므로 경로 전체로 가른다.
import { render } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { vi } from "vitest";
import { App } from "../app/App";

export const terminal = {
  id: 1,
  code: "T-INJ1",
  name: "사출 키오스크",
  kind: "KIOSK",
  mode: "PRODUCTION",
  locationCode: "INJ",
  isActive: true,
};
export const operators = [
  {
    id: 1,
    code: "OP-1001",
    name: "현장 가",
    role: "PRODUCTION",
    hrEmployeeCode: null,
    isActive: true,
  },
  {
    id: 2,
    code: "OP-2001",
    name: "창고 다",
    role: "WAREHOUSE",
    hrEmployeeCode: "E-2001",
    isActive: true,
  },
];
export const session = {
  id: 9,
  startedAt: "2026-12-23T00:10:00Z",
  endedAt: null,
  terminalCode: "T-INJ1",
  terminalName: "사출 키오스크",
  terminalKind: "KIOSK",
  terminalMode: "PRODUCTION",
  locationCode: "INJ",
  operatorCode: "OP-1001",
  operatorName: "현장 가",
  operatorRole: "PRODUCTION",
};

export const warehouseTerminal = {
  id: 2,
  code: "T-WH1",
  name: "창고 핸디",
  kind: "HANDY",
  mode: "WAREHOUSE",
  locationCode: "R-A01",
  isActive: true,
};
export const warehouseSession = {
  ...session,
  id: 11,
  terminalCode: "T-WH1",
  terminalName: "창고 핸디",
  terminalKind: "HANDY",
  terminalMode: "WAREHOUSE",
  locationCode: "R-A01",
  operatorCode: "OP-2001",
  operatorName: "창고 다",
  operatorRole: "WAREHOUSE",
};

const task = {
  entryKind: "RECEIVE",
  docNo: "IN-20261224-001",
  lineNo: 1,
  lineId: null,
  itemCode: "RM-PBT",
  itemName: "PBT 수지",
  lotNo: null,
  unit: "KG",
  qty: "100.000",
  fromLocation: null,
  toLocation: "R-A01",
};
/** 창고 스캔 답: 품목을 찍으면 그 품목이 걸린 입고 예정이 따라온다. */
export const scannedItem = {
  barcode: "RM-PBT",
  targetKind: "ITEM",
  result: "OK",
  message: null,
  code: "RM-PBT",
  label: "PBT 수지",
  state: "true",
  allowed: ["RECEIVE", "COUNT"],
  plan: { found: true, tasks: [task] },
};
/** 위치를 찍으면 그 위치에서 **셀 줄**만 온다 — 장부 수량은 오지 않는다. */
export const scannedLocation = {
  ...scannedItem,
  barcode: "R-A01",
  targetKind: "LOCATION",
  code: "R-A01",
  label: "A-01 선반",
  allowed: ["PUTAWAY", "PICK", "COUNT", "MOVE"],
  plan: {
    found: true,
    tasks: [
      {
        ...task,
        entryKind: "COUNT",
        docNo: "CT-20261224-001",
        lineNo: null,
        lineId: 7,
        qty: null,
        fromLocation: "R-A01",
        toLocation: null,
      },
    ],
  },
};
/** 창고 LOT: 검수가 낸 적치 작업 하나가 걸려 있다. */
export const scannedWarehouseLot = {
  ...scannedItem,
  barcode: "LOT-PUT",
  targetKind: "LOT",
  code: "LOT-PUT",
  label: "LOT-PUT",
  state: "AVAILABLE",
  allowed: ["PUTAWAY", "PICK", "ISSUE", "COUNT", "MOVE"],
  plan: {
    found: true,
    tasks: [
      {
        ...task,
        entryKind: "PUTAWAY",
        docNo: "PT-20261224-001",
        lotNo: "LOT-PUT",
        qty: "20.000",
        fromLocation: "R-A01",
        toLocation: "R-A02",
      },
    ],
  },
};

export const lookups = {
  equipments: [{ code: "EQ-INJ-01", name: "사출기 1호" }],
  defectCodes: [{ code: "D-SHORT", name: "미성형" }],
  reasonCodes: [{ code: "DT-JAM", name: "자재 걸림" }],
};
/** 스캔 응답 기본값: 진행 중인 LOT. 화면마다 필요한 것만 덮어쓴다. */
export const scanned = {
  barcode: "LOT-0001",
  targetKind: "LOT",
  result: "OK",
  message: null,
  code: "LOT-0001",
  label: "LOT-0001",
  state: "in_progress",
  allowed: ["COMPLETE", "ISSUE", "INSPECT"],
  plan: {
    found: true,
    lotNo: "LOT-0001",
    unit: "EA",
    running: { sequenceNo: 1, processName: "사출", inputQty: "1000" },
    next: null,
    inspectionItems: [
      {
        seq: 1,
        name: "외경",
        method: "RANGE",
        lowerLimit: "9.9",
        upperLimit: "10.1",
        unit: "mm",
      },
    ],
  },
};

/** 생산 단말의 할 일 한 줄. MES 발행 지시에서 온다(T-02). */
export const workTask = {
  orderNo: "WO-20261224-001",
  itemCode: "FG-100",
  itemName: "커넥터 C100",
  planQty: "1000.000",
  unit: "EA",
  planEndDate: "2026-12-26",
  priority: 5,
  lotNo: "LOT-0001",
  lotStatus: "ready",
  sequenceNo: 1,
  processCode: "INJ",
  processName: "사출",
  equipmentCode: null,
  state: "WAITING",
};

export function mount(
  path: string,
  options: {
    /** true면 생산 단말 세션, 객체면 그 세션을 그대로 준다. */
    session?: boolean | object;
    terminals?: unknown[];
    scan?: unknown;
    /** 두 번째 스캔(보조 스캔)의 답. 없으면 첫 답을 다시 준다. */
    scan2?: unknown;
    entries?: unknown[];
    tasks?: unknown;
    calls?: unknown[];
    report?: unknown;
    board?: unknown;
    scans?: unknown[];
  } = {},
) {
  let scans = 0;
  const rows: Record<string, unknown> = {
    "/api/v1/pop/terminals": options.terminals ?? [terminal],
    "/api/v1/pop/operators": operators,
    "/api/v1/pop/sessions/current":
      options.session === true ? session : (options.session ?? null),
    "/api/v1/pop/lookups": lookups,
    "/api/v1/pop/entries": options.entries ?? [],
    "/api/v1/pop/tasks": options.tasks ?? {
      terminalCode: "T-INJ1",
      terminalName: "사출 키오스크",
      mode: "PRODUCTION",
      locationCode: "INJ",
      solutionOff: false,
      tasks: [workTask],
    },
    "/api/v1/pop/calls": options.calls ?? [],
    "/api/v1/pop/daily-report": options.report ?? {
      terminalCode: "T-INJ1",
      terminalName: "사출 키오스크",
      mode: "PRODUCTION",
      date: "2026-12-24",
      rows: [],
    },
    "/api/v1/pop/board": options.board ?? { date: "2026-12-24", lines: [] },
    "/api/v1/pop/scans": options.scans ?? [],
  };
  const fetcher = vi
    .spyOn(globalThis, "fetch")
    .mockImplementation(async (input, init) => {
      const url = String(input).split("?")[0];
      if (init?.method === "POST" && url.includes("/pop/calls")) {
        return new Response(
          JSON.stringify({ data: { callNo: "CL-20261224-001" } }),
          { status: 201 },
        );
      }
      if (init?.method === "POST" && url.endsWith("/pop/entries/cancel")) {
        return new Response(
          JSON.stringify({ data: { entryNo: "PE-20261224-0009" } }),
          { status: 201 },
        );
      }
      if (init?.method === "POST" && url.endsWith("/pop/scans")) {
        scans += 1;
        const answer =
          scans > 1 && options.scan2
            ? options.scan2
            : (options.scan ?? scanned);
        return new Response(JSON.stringify({ data: answer }));
      }
      if (url.endsWith("/workspace/menus"))
        return new Response(
          JSON.stringify({
            data: { menuIds: [], sidebarMode: "all", version: 1 },
          }),
        );
      if (url.endsWith("/core/sessions/current"))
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
      if (url in rows) {
        const data = rows[url];
        return new Response(
          JSON.stringify({
            data,
            page: Array.isArray(data)
              ? { offset: 0, limit: 200, total: data.length }
              : undefined,
          }),
        );
      }
      return new Response(JSON.stringify({ data: [] }));
    });
  render(
    <MemoryRouter initialEntries={[path]}>
      <App />
    </MemoryRouter>,
  );
  return fetcher;
}
