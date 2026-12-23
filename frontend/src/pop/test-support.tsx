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

export function mount(
  path: string,
  options: { session?: boolean; terminals?: unknown[] } = {},
) {
  const rows: Record<string, unknown> = {
    "/api/v1/pop/terminals": options.terminals ?? [terminal],
    "/api/v1/pop/operators": operators,
    "/api/v1/pop/sessions/current": options.session ? session : null,
  };
  const fetcher = vi
    .spyOn(globalThis, "fetch")
    .mockImplementation(async (input) => {
      const url = String(input).split("?")[0];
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
