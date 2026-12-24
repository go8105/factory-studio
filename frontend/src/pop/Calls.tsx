// T-22 호출 현황 (DSN-22 F34). 부른 사람은 현장이고, 받는 사람은 여기 있다.
// 받지 않은 호출은 끝낼 수 없다 — 아무도 가지 않았는데 끝날 수는 없다.
import { useState } from "react";
import {
  Badge,
  type Column,
  DataTable,
  ErrorNotice,
  Loading,
  PageTitle,
} from "../shared/components";
import {
  type Call,
  CALL_LABEL,
  CALL_STATUS,
  ModuleOff,
  moduleOff,
  useLists,
  useSend,
} from "./common";

const TONE = { OPEN: "issue", ACK: "warning", DONE: "normal" } as const;
const since = (from: string, to: string | null) =>
  to === null
    ? ""
    : `${Math.max(0, Math.round((Date.parse(to) - Date.parse(from)) / 60000))}분`;

export function Calls() {
  const [status, setStatus] = useState("");
  const { data, error, reload } = useLists<[Call[]]>([
    `/calls?limit=200${status ? `&status=${status}` : ""}`,
  ]);
  const rows = data?.[0] ?? [];
  const { send, pending, error: saveError } = useSend(reload);
  const [responder, setResponder] = useState("");
  if (moduleOff(error)) return <ModuleOff />;

  const columns: Column<Call>[] = [
    {
      key: "raisedAt",
      label: "부른 때",
      render: (r) => new Date(r.raisedAt).toLocaleString("ko-KR"),
    },
    { key: "callNo", label: "번호" },
    {
      key: "callKind",
      label: "부른 곳",
      render: (r) => CALL_LABEL[r.callKind],
    },
    {
      key: "terminalCode",
      label: "단말",
      render: (r) => `${r.terminalName} · ${r.locationCode}`,
    },
    { key: "operatorName", label: "부른 사람" },
    { key: "note", label: "남긴 말", render: (r) => r.note ?? "-" },
    {
      key: "status",
      label: "상태",
      render: (r) => (
        <Badge tone={TONE[r.status]}>{CALL_STATUS[r.status]}</Badge>
      ),
    },
    {
      key: "responderName",
      label: "받은 사람",
      render: (r) =>
        r.responderName
          ? `${r.responderName} ${since(r.raisedAt, r.ackedAt)}`
          : "-",
    },
    {
      key: "doneAt",
      label: "처리",
      render: (r) =>
        r.status === "OPEN" ? (
          <button
            type="button"
            className="link-button"
            disabled={pending || !responder.trim()}
            onClick={() =>
              void send(`/calls/${r.callNo}/ack`, "POST", {
                responderName: responder.trim(),
              })
            }
          >
            받기
          </button>
        ) : r.status === "ACK" ? (
          <button
            type="button"
            className="link-button"
            disabled={pending}
            onClick={() => void send(`/calls/${r.callNo}/done`, "POST", {})}
          >
            끝내기
          </button>
        ) : (
          <span className="muted">{since(r.raisedAt, r.doneAt)} 걸림</span>
        ),
    },
  ];

  return (
    <div className="page">
      <PageTitle
        id="T-22"
        title="호출 현황"
        help="pop/t-22"
        actions={
          <>
            <label>
              받는 사람
              <input
                value={responder}
                maxLength={60}
                placeholder="내 이름"
                onChange={(e) => setResponder(e.target.value)}
              />
            </label>
            <label>
              상태
              <select
                value={status}
                onChange={(e) => setStatus(e.target.value)}
              >
                <option value="">전체</option>
                <option value="OPEN">기다림</option>
                <option value="ACK">오는 중</option>
                <option value="DONE">끝남</option>
              </select>
            </label>
          </>
        }
      />
      <ErrorNotice error={error} retry={reload} />
      <ErrorNotice error={saveError} />
      <p className="notice">
        호출은 POP 안에서만 삽니다 — CMMS 작업요청으로 넘어가지 않습니다.
        받으려면 먼저 내 이름을 적으세요. 현장은 누가 오는지를 단말에서 봅니다.
      </p>
      {!data ? (
        <Loading />
      ) : (
        <DataTable
          rows={rows}
          columns={columns}
          caption="호출"
          offset={0}
          total={rows.length}
          limit={rows.length || 1}
          onPage={() => undefined}
          empty="올라온 호출이 없습니다."
        />
      )}
    </div>
  );
}
