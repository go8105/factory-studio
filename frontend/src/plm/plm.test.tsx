// PLM-1c 화면 — PD-02 설계 품목·리비전 · PD-05 도면·문서 · PD-10 부품 분류.
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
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
