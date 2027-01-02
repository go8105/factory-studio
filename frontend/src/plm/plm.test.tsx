// PLM-1c 화면 — PD-02 설계 품목·리비전 · PD-05 도면·문서 · PD-10 부품 분류.
import {
  fireEvent,
  render,
  screen,
  waitFor,
  within,
} from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { expect, it, vi } from "vitest";
import { App } from "../app/App";

const P = "/api/v1/plm";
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

const CLASSES = [
  { id: 1, code: "MECH", name: "기구", parentId: null },
  { id: 2, code: "MECH-CONN", name: "커넥터", parentId: 1 },
];
const PARTS = [
  {
    id: 10,
    partNo: "PT-0001",
    name: "커넥터 하우징",
    classId: 2,
    unit: "EA",
    isActive: true,
  },
];
const revision = (over: Record<string, unknown> = {}) => ({
  id: 20,
  partId: 10,
  rev: "A",
  status: "WORKING",
  material: "PBT",
  unitWeightKg: "0.0450",
  dimensions: null,
  color: null,
  surface: null,
  specNote: null,
  releasedAt: null,
  obsoletedAt: null,
  ecoNo: null,
  bomLineCount: 0,
  ...over,
});

it("PD-10 상위 분류는 이름으로 보이고 맨 위는 '맨 위'다", async () => {
  mount("/plm/part-classes", { [`GET ${P}/part-classes`]: ok(CLASSES) });
  expect(await screen.findByText("MECH-CONN")).toBeVisible();
  expect(screen.getByText("기구 (MECH)")).toBeVisible();
  expect(screen.getByText("맨 위")).toBeVisible();
});

it("PD-02 리비전을 고르면 사양을 고칠 수 있다", async () => {
  const fetcher = mount("/plm/parts", {
    [`GET ${P}/parts`]: ok(PARTS),
    [`GET ${P}/part-classes`]: ok(CLASSES),
    [`GET ${P}/parts/10/revisions`]: ok([revision()]),
    [`PATCH ${P}/part-revisions/20`]: ok(revision({ material: "PA66" })),
  });
  fireEvent.click(await screen.findByRole("button", { name: "리비전" }));
  fireEvent.click(await screen.findByRole("button", { name: "A" }));
  const material = await screen.findByLabelText("재질");
  expect(material).toHaveValue("PBT");
  fireEvent.change(material, { target: { value: "PA66" } });
  fireEvent.click(screen.getByRole("button", { name: "사양 저장" }));
  await waitFor(() =>
    expect(sent(fetcher, "PATCH", "/part-revisions/20")).toHaveLength(1),
  );
});

it("PD-02 배포한 리비전은 사양 칸 대신 안내를 보여 준다", async () => {
  mount("/plm/parts", {
    [`GET ${P}/parts`]: ok(PARTS),
    [`GET ${P}/part-classes`]: ok(CLASSES),
    [`GET ${P}/parts/10/revisions`]: ok([
      revision({
        status: "RELEASED",
        ecoNo: "ECO-0001",
        releasedAt: "2026-12-20T03:00:00Z",
      }),
    ]),
  });
  fireEvent.click(await screen.findByRole("button", { name: "리비전" }));
  fireEvent.click(await screen.findByRole("button", { name: "A" }));
  expect(
    await screen.findByText(/배포한 리비전은 고칠 수 없습니다/),
  ).toBeVisible();
  expect(screen.queryByLabelText("재질")).toBeNull();
  expect(screen.getByText("ECO-0001")).toBeVisible();
});

it("PD-05 작업 중 리비전만 상태를 옮길 수 있다", async () => {
  const fetcher = mount("/plm/documents", {
    [`GET ${P}/documents`]: ok([
      { id: 5, docNo: "DWG-0001", title: "하우징 도면", docKind: "DRAWING" },
    ]),
    [`GET ${P}/documents/5/revisions`]: ok([
      {
        id: 30,
        documentId: 5,
        rev: "B",
        status: "WORKING",
        description: "치수 수정",
        releasedAt: null,
        ecoNo: null,
      },
      {
        id: 29,
        documentId: 5,
        rev: "A",
        status: "OBSOLETE",
        description: null,
        releasedAt: "2026-11-01T00:00:00Z",
        ecoNo: "ECO-0001",
      },
    ]),
    [`POST ${P}/document-revisions/30/move`]: ok({}),
  });
  fireEvent.click(await screen.findByRole("button", { name: "리비전" }));
  expect(await screen.findByText("치수 수정")).toBeVisible();
  // 폐기본에는 옮기는 단추가 없다 — 작업 중 한 줄에만 있다.
  const moves = screen.getAllByRole("button", { name: "검토로" });
  expect(moves).toHaveLength(1);
  fireEvent.click(moves[0]);
  await waitFor(() =>
    expect(sent(fetcher, "POST", "/document-revisions/30/move")).toHaveLength(
      1,
    ),
  );
});

// PLM-1d — PD-03 E-BOM 편집 · PD-04 전개·역전개·비교.
const REVS = [revision()];
const LINE = {
  id: 40,
  lineNo: 1,
  childPartId: 11,
  childPartNo: "PT-MID",
  childName: "하위 조립",
  childUnit: "EA",
  childReleasedRev: null,
  qty: "2.000000",
  unit: "EA",
  note: null,
  substitutes: [],
};

/** 선택 상자는 목록을 불러온 **뒤에** 바꿔야 한다 — 옵션이 없으면 값이 붙지 않는다.
 *  같은 글자의 옵션이 두 상자에 있을 수 있으므로 그 상자 안에서만 찾는다. */
async function pick(label: string, option: string, value: string) {
  const select = await screen.findByLabelText(label);
  await waitFor(() =>
    expect(within(select).getByRole("option", { name: option })).toBeTruthy(),
  );
  fireEvent.change(select, { target: { value } });
}
const PART_OPTION = "커넥터 하우징 (PT-0001)";

it("PD-03 하위 배포본이 없으면 '없음'으로 알린다", async () => {
  mount("/plm/bom", {
    [`GET ${P}/parts`]: ok(PARTS),
    [`GET ${P}/parts/10/revisions`]: ok(REVS),
    [`GET ${P}/part-revisions/20/bom`]: ok([LINE]),
  });
  await pick("설계 품목", PART_OPTION, "10");
  await pick("리비전", "A (작업 중)", "20");
  expect(await screen.findByText("PT-MID")).toBeVisible();
  expect(screen.getByText("없음")).toBeVisible();
  expect(screen.getByRole("button", { name: "구성 넣기" })).toBeVisible();
});

it("PD-03 배포한 리비전은 읽기만 된다", async () => {
  mount("/plm/bom", {
    [`GET ${P}/parts`]: ok(PARTS),
    [`GET ${P}/parts/10/revisions`]: ok([
      revision({ status: "RELEASED", ecoNo: "ECO-0001" }),
    ]),
    [`GET ${P}/part-revisions/20/bom`]: ok([LINE]),
  });
  await pick("설계 품목", PART_OPTION, "10");
  await pick("리비전", "A (배포)", "20");
  expect(
    await screen.findByText(/배포한 리비전이라 읽기만 합니다/),
  ).toBeVisible();
  expect(screen.queryByRole("button", { name: "구성 넣기" })).toBeNull();
});

it("PD-04 전개가 멈춘 자리를 센다", async () => {
  mount("/plm/explode", {
    [`GET ${P}/parts`]: ok(PARTS),
    [`GET ${P}/parts/10/revisions`]: ok(REVS),
    [`GET ${P}/part-revisions/20/explode`]: ok({
      rev: "A",
      status: "WORKING",
      maxLevel: 6,
      blockedCount: 1,
      rows: [
        {
          id: "0001",
          level: 1,
          partNo: "PT-MID",
          name: "하위 조립",
          qty: "2.000000",
          unit: "EA",
          releasedRev: null,
          childCount: 0,
        },
      ],
    }),
  });
  await pick("설계 품목", PART_OPTION, "10");
  await pick("리비전", "A (작업 중)", "20");
  expect(await screen.findByText(/1곳에서 멈췄습니다/)).toBeVisible();
  expect(screen.getByText("없음 — 여기서 멈춤")).toBeVisible();
});

it("PD-04 비교는 달라진 것만 보여 준다", async () => {
  mount("/plm/explode", {
    [`GET ${P}/parts`]: ok(PARTS),
    [`GET ${P}/parts/10/revisions`]: ok([
      revision(),
      revision({ id: 21, rev: "B" }),
    ]),
    [`GET ${P}/bom-compare`]: ok({
      left: { rev: "A", status: "RELEASED" },
      right: { rev: "B", status: "WORKING" },
      rows: [
        {
          id: "PT-LEAF",
          partNo: "PT-LEAF",
          name: "핀",
          leftQty: "4.000000",
          rightQty: null,
          unit: "EA",
          change: "REMOVED",
        },
      ],
    }),
  });
  fireEvent.click(await screen.findByRole("tab", { name: "리비전 비교" }));
  await pick("설계 품목", PART_OPTION, "10");
  await pick("왼쪽 리비전", "A (작업 중)", "20");
  await pick("오른쪽 리비전", "B (작업 중)", "21");
  expect(await screen.findByText("삭제")).toBeVisible();
  expect(screen.getByText("PT-LEAF")).toBeVisible();
});

// PLM-1e — PD-06 설계 변경 요청 · PD-07 설계 변경 지시.
const ECR = {
  id: 50,
  ecrNo: "ECR-20261229-001",
  title: "핀 재질 변경",
  reason: "원가 절감",
  requestedBy: "설계 가",
  requestedOn: "2026-12-20",
  status: "OPEN",
  decidedAt: null,
  decisionNote: null,
  ecoNo: null,
};
const eco = (over: Record<string, unknown> = {}) => ({
  id: 60,
  ecoNo: "ECO-20261229-001",
  ecrId: null,
  ecrNo: null,
  title: "초판 배포",
  description: "PBT → PA66",
  effectiveOn: null,
  status: "DRAFT",
  reviewerName: null,
  approvedAt: null,
  releasedAt: null,
  impactNote: null,
  cancelReason: null,
  itemCount: 1,
  ...over,
});
const ITEM = {
  id: 70,
  partRevisionId: 20,
  documentRevisionId: null,
  changeNote: "초판",
  partNo: "PT-MID",
  partName: "하위 조립",
  partRev: "A",
  partStatus: "WORKING",
  docNo: null,
  docTitle: null,
  docRev: null,
  docStatus: null,
};

it("PD-06 수락 단추는 없고 반려만 있다", async () => {
  mount("/plm/change-requests", { [`GET ${P}/ecrs`]: ok([ECR]) });
  expect(await screen.findByText("ECR-20261229-001")).toBeVisible();
  expect(screen.getByRole("button", { name: "반려" })).toBeVisible();
  expect(screen.queryByRole("button", { name: "수락" })).toBeNull();
  fireEvent.click(screen.getByRole("button", { name: "반려" }));
  const note = await screen.findByLabelText("반려 사유");
  // 사유를 적기 전에는 누를 수 없다.
  expect(screen.getAllByRole("button", { name: "반려" })[1]).toBeDisabled();
  fireEvent.change(note, { target: { value: "이번 분기 보류" } });
  expect(screen.getAllByRole("button", { name: "반려" })[1]).toBeEnabled();
});

it("PD-07 승인 전에는 배포 단추가 없다", async () => {
  mount("/plm/changes", {
    [`GET ${P}/ecos`]: ok({ rows: [eco()], approvals: {} }),
    [`GET ${P}/ecrs`]: ok([]),
    [`GET ${P}/draft-revisions`]: ok([]),
    [`GET ${P}/ecos/ECO-20261229-001`]: ok({
      ...eco(),
      items: [ITEM],
      impact: { parents: [], workOrders: {}, sourceOff: null },
      approval: null,
    }),
  });
  fireEvent.click(await screen.findByRole("button", { name: "대상·영향" }));
  expect(
    await screen.findByRole("button", { name: "검토 올리기" }),
  ).toBeVisible();
  expect(screen.queryByRole("button", { name: "배포" })).toBeNull();
});

it("PD-07 MES를 끄면 진행 작업지시는 0건이 아니라 '모름'이다", async () => {
  mount("/plm/changes", {
    [`GET ${P}/ecos`]: ok({
      rows: [eco({ status: "APPROVED" })],
      approvals: {},
    }),
    [`GET ${P}/ecrs`]: ok([]),
    [`GET ${P}/draft-revisions`]: ok([]),
    [`GET ${P}/ecos/ECO-20261229-001`]: ok({
      ...eco({ status: "APPROVED", reviewerName: "검토자 가" }),
      items: [ITEM],
      impact: {
        parents: [{ id: 1, partNo: "PT-TOP", name: "조립품", level: 1 }],
        workOrders: null,
        sourceOff: "mes",
      },
      approval: null,
    }),
  });
  fireEvent.click(await screen.findByRole("button", { name: "대상·영향" }));
  expect(await screen.findByRole("button", { name: "배포" })).toBeVisible();
  expect(screen.getByText(/MES를 사용하지 않습니다/)).toBeVisible();
  expect(screen.getByText(/PT-TOP/)).toBeVisible();
});

it("PD-07 품목과 문서의 리비전 id가 겹쳐도 고른 것이 들어간다", async () => {
  // plm.part_revision과 plm.document_revision은 각자 1번을 갖는다.
  const fetcher = mount("/plm/changes", {
    [`GET ${P}/ecos`]: ok({ rows: [eco({ itemCount: 0 })], approvals: {} }),
    [`GET ${P}/ecrs`]: ok([]),
    [`GET ${P}/draft-revisions`]: ok([
      {
        id: 1,
        kind: "DOCUMENT",
        code: "DWG-0001",
        name: "하우징 도면",
        rev: "A",
        status: "WORKING",
      },
      {
        id: 1,
        kind: "PART",
        code: "PT-0001",
        name: "커넥터 하우징",
        rev: "A",
        status: "WORKING",
      },
    ]),
    [`GET ${P}/ecos/ECO-20261229-001`]: ok({
      ...eco({ itemCount: 0 }),
      items: [],
      impact: { parents: [], workOrders: {}, sourceOff: null },
      approval: null,
    }),
    [`POST ${P}/ecos/ECO-20261229-001/items`]: ok([]),
  });
  fireEvent.click(await screen.findByRole("button", { name: "대상·영향" }));
  const select = await screen.findByLabelText("배포할 리비전");
  fireEvent.change(select, { target: { value: "PART:1" } });
  fireEvent.click(screen.getByRole("button", { name: "대상 넣기" }));
  await waitFor(() => expect(sent(fetcher, "POST", "/items")).toHaveLength(1));
  expect(
    JSON.parse(String(sent(fetcher, "POST", "/items")[0][1]!.body)),
  ).toEqual({ partRevisionId: 1 });
});

// ── PLM-1f — PD-08 개발 프로젝트·게이트 · PD-09 설계 원가 ────────────────────

const gate = (over: Record<string, unknown> = {}) => ({
  id: 80,
  projectId: 90,
  gateKind: "PLAN",
  seq: 1,
  plannedOn: "2026-02-04",
  status: "OPEN",
  decidedAt: null,
  note: null,
  deliverables: [],
  ...over,
});
const project = (over: Record<string, unknown> = {}) => ({
  id: 90,
  projectNo: "PRJ-20261229-001",
  name: "커넥터 신제품",
  targetPartId: null,
  targetPartNo: null,
  targetPartName: null,
  ownerName: "설계 가",
  startOn: "2026-01-05",
  targetOn: "2026-05-05",
  status: "ACTIVE",
  passedCount: 0,
  currentGate: "PLAN",
  ...over,
});
const GATES = [
  gate({
    deliverables: [
      {
        id: 100,
        gateId: 80,
        seq: 1,
        name: "개발 기획서",
        isRequired: true,
        doneAt: null,
        documentRevisionId: null,
        docNo: null,
        docTitle: null,
        docRev: null,
      },
    ],
  }),
  gate({ id: 81, gateKind: "DESIGN", seq: 2, plannedOn: "2026-03-06" }),
  gate({ id: 82, gateKind: "PROTO", seq: 3, plannedOn: "2026-04-05" }),
  gate({ id: 83, gateKind: "MASS", seq: 4, plannedOn: "2026-05-05" }),
];

it("PD-08 판정한 게이트의 산출물은 잠긴다", async () => {
  mount("/plm/projects", {
    [`GET ${P}/projects`]: ok([project({ passedCount: 1 })]),
    [`GET ${P}/projects/90`]: ok({
      ...project({ passedCount: 1, currentGate: "DESIGN" }),
      gates: [
        { ...GATES[0], status: "PASSED", decidedAt: "2026-02-04T01:00:00Z" },
        ...GATES.slice(1),
      ],
    }),
  });
  fireEvent.click(await screen.findByRole("button", { name: "게이트" }));
  const plan = await screen.findByLabelText("기획");
  // 통과한 게이트에는 판정 단추도, 산출물 체크상자도 없다.
  expect(within(plan).queryByRole("button", { name: "통과" })).toBeNull();
  expect(within(plan).queryByRole("checkbox")).toBeNull();
  expect(
    within(await screen.findByLabelText("설계")).getByRole("button", {
      name: "통과",
    }),
  ).toBeVisible();
});

it("PD-08 불합격은 사유를 적어야 누를 수 있다", async () => {
  mount("/plm/projects", {
    [`GET ${P}/projects`]: ok([project()]),
    [`GET ${P}/projects/90`]: ok({ ...project(), gates: GATES }),
  });
  fireEvent.click(await screen.findByRole("button", { name: "게이트" }));
  const plan = await screen.findByLabelText("기획");
  fireEvent.click(within(plan).getByRole("button", { name: "불합격" }));
  const note = await screen.findByLabelText("불합격 사유");
  expect(screen.getByRole("button", { name: "불합격 확정" })).toBeDisabled();
  fireEvent.change(note, { target: { value: "자료 부족" } });
  expect(screen.getByRole("button", { name: "불합격 확정" })).toBeEnabled();
});

const rollup = (over: Record<string, unknown> = {}) => ({
  id: 110,
  partRevisionId: 20,
  partId: 10,
  partNo: "PT-0001",
  partName: "커넥터 하우징",
  rev: "A",
  revStatus: "WORKING",
  version: 1,
  status: "draft",
  materialCost: "6980.00",
  currency: "KRW",
  missingPriceCount: 1,
  calculatedAt: "2026-12-29T01:00:00Z",
  confirmedAt: null,
  lineCount: 3,
  ...over,
});

it("PD-09 단가 없는 부품은 0원이 아니라 '단가 없음'이다", async () => {
  mount("/plm/costs", {
    [`GET ${P}/parts`]: ok(PARTS),
    [`GET ${P}/parts/10/cost-rollups`]: ok([rollup()]),
    [`GET ${P}/cost-rollups/110`]: ok({
      ...rollup(),
      lines: [
        {
          id: 1,
          partId: 11,
          partNo: "RM-PBT",
          name: "PBT 수지",
          unit: "KG",
          level: 1,
          extendedQty: "2.000000",
          unitCost: "3400.0000",
          cost: "6800.00",
        },
        {
          id: 2,
          partId: 12,
          partNo: "PT-NEW",
          name: "신규 부품",
          unit: "EA",
          level: 1,
          extendedQty: "1.000000",
          unitCost: null,
          cost: null,
        },
      ],
    }),
  });
  await pick("설계 품목", PART_OPTION, "10");
  fireEvent.click(await screen.findByRole("button", { name: "명세" }));
  expect(await screen.findByText("단가 없음")).toBeVisible();
  expect(
    screen.getByText(/단가 없는 부품 1건은 합에서 빠졌습니다/),
  ).toBeVisible();
  // 목록과 명세 양쪽에 같은 재료비가 선다.
  expect(screen.getAllByText("6,980원").length).toBeGreaterThan(0);
});

it("PD-09 확정한 원가에는 확정·지우기 단추가 없다", async () => {
  mount("/plm/costs", {
    [`GET ${P}/parts`]: ok(PARTS),
    [`GET ${P}/parts/10/cost-rollups`]: ok([
      rollup({ status: "confirmed", confirmedAt: "2026-12-29T02:00:00Z" }),
    ]),
    [`GET ${P}/cost-rollups/110`]: ok({
      ...rollup({ status: "confirmed", confirmedAt: "2026-12-29T02:00:00Z" }),
      lines: [],
    }),
  });
  await pick("설계 품목", PART_OPTION, "10");
  fireEvent.click(await screen.findByRole("button", { name: "명세" }));
  expect((await screen.findAllByText("확정")).length).toBeGreaterThan(0);
  expect(screen.queryByRole("button", { name: "확정" })).toBeNull();
  expect(screen.queryByRole("button", { name: "지우기" })).toBeNull();
});

// ── PLM-1g — PD-01 개요 · PD-11 가져가기 현황 · 가져오기 판 ──────────────────

it("PD-11 끈 솔루션 칸은 '안 가져감'이 아니라 '모름'이다", async () => {
  mount("/plm/takeaway", {
    [`GET ${P}/takeaway`]: ok({
      sourceOff: ["wms"],
      parts: [
        {
          partNo: "FG-C100",
          name: "커넥터 C100",
          rev: "B",
          releasedAt: "2026-12-01T00:00:00Z",
          mes: { localCode: "FG-C100", revision: "A", current: false },
          erp: { localCode: "FG-C100", revision: "B", current: true },
          wms: null,
          bom: null,
        },
      ],
      ecos: [],
    }),
  });
  expect(await screen.findByText("FG-C100")).toBeVisible();
  // MES는 옛 리비전을 들고 있고, WMS는 꺼져 있어 '모름'이다.
  expect(screen.getByText(/A 옛 리비전/)).toBeVisible();
  expect(screen.getByText("모름")).toBeVisible();
  expect(screen.getByText(/사용하지 않는 솔루션: WMS/)).toBeVisible();
});

it("PD-01 승인만 끝난 지시를 따로 보여 준다", async () => {
  mount("/plm/overview", {
    [`GET ${P}/overview`]: ok({
      month: "2026-12",
      partCount: 7,
      releasedCount: 6,
      draftCount: 2,
      documentCount: 3,
      openEcrCount: 1,
      openEcoCount: 1,
      activeProjectCount: 1,
      overdueGateCount: 0,
      confirmedCostCount: 0,
      releasedThisMonth: 0,
      releasedEcoThisMonth: 0,
      waitingEcos: [
        {
          ecoNo: "ECO-20261229-001",
          title: "하우징 두께 변경",
          effectiveOn: "2027-01-10",
          itemCount: 1,
        },
      ],
    }),
  });
  expect(await screen.findByText("ECO-20261229-001")).toBeVisible();
  expect(screen.getByText("배포 기다리는 지시")).toBeVisible();
});

it("가져오기 판은 받을 수 없는 단위를 이유와 함께 막는다", async () => {
  const fetcher = mount("/wms/items", {
    "GET /api/v1/wms/plm-candidates": ok({
      sourceOff: null,
      rows: [
        {
          partNo: "RM-PBT",
          name: "PBT 수지",
          unit: "KG",
          rev: "A",
          releasedAt: null,
          material: "PBT",
          dimensions: null,
          localCode: null,
          localRevision: null,
          blockedReason: null,
          state: "NEW",
        },
        {
          partNo: "RM-TAPE",
          name: "테이프",
          unit: "ROLL",
          rev: "A",
          releasedAt: null,
          material: null,
          dimensions: null,
          localCode: null,
          localRevision: null,
          blockedReason: "단위는 EA, KG 중 하나여야 합니다.",
          state: "BLOCKED",
        },
      ],
    }),
    "POST /api/v1/wms/plm-imports": ok({
      created: 1,
      updated: 0,
      same: 0,
      blocked: 0,
    }),
  });
  expect(await screen.findByLabelText("RM-PBT 고르기")).toBeEnabled();
  // 받을 수 없는 줄은 고를 수조차 없고, 왜인지 적혀 있다.
  expect(screen.getByLabelText("RM-TAPE 고르기")).toBeDisabled();
  expect(screen.getByText(/단위는 EA, KG 중 하나여야 합니다./)).toBeVisible();

  // W-03에는 SCM 안전재고 판도 있다 — 단추는 PLM 판 안에서 고른다.
  const panel = screen.getByRole("region", { name: "PLM에서 가져오기" });
  fireEvent.click(
    within(panel).getByRole("button", { name: "가져올 것 모두 고르기" }),
  );
  fireEvent.click(within(panel).getByRole("button", { name: "1건 가져오기" }));
  await waitFor(() =>
    expect(sent(fetcher, "POST", "/plm-imports")).toHaveLength(1),
  );
  expect(
    JSON.parse(String(sent(fetcher, "POST", "/plm-imports")[0][1]!.body)),
  ).toEqual({ partNos: ["RM-PBT"] });
});
