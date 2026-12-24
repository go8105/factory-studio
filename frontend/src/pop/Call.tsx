// T-16 호출 (DSN-22 F34). 현장이 멈추는 이유의 절반은 "사람을 부를 길이 없어서"다.
// 단추 넷뿐이다 — 손이 더러운 사람이 장갑을 낀 채 누를 수 있어야 한다.
import { useState } from "react";
import { ErrorNotice, Loading, PageTitle } from "../shared/components";
import {
  type Call as CallRow,
  CALL_LABEL,
  type CallKind,
  CALL_STATUS,
  clock,
  MODE_LABEL,
  ModuleOff,
  moduleOff,
  type Session,
  type Terminal,
  useLists,
  useSend,
} from "./common";
import { Station as Shell, TerminalSelect, useTerminal } from "./terminal";

const KINDS: CallKind[] = ["MATERIAL", "QUALITY", "MAINTENANCE", "SUPERVISOR"];

export function Call() {
  const { data, error, reload } = useLists<[Terminal[]]>([
    "/terminals?limit=200",
  ]);
  const terminals = (data?.[0] ?? []).filter((t) => t.isActive);
  const [terminal, setTerminal] = useTerminal(terminals.map((t) => t.code));
  const live = useLists<[Session | null, CallRow[]]>(
    terminal
      ? [
          `/sessions/current?terminal=${terminal}`,
          `/calls?terminal=${terminal}`,
        ]
      : [],
  );
  const session = live.data?.[0] as unknown as Session | null | undefined;
  const calls = (live.data?.[1] ?? []) as CallRow[];
  const {
    send,
    pending,
    error: saveError,
  } = useSend(() => {
    reload();
    live.reload();
  });
  const [note, setNote] = useState("");
  const [done, setDone] = useState<string>();
  if (moduleOff(error)) return <ModuleOff />;
  const here = terminals.find((t) => t.code === terminal);
  const open = calls.filter((c) => c.status !== "DONE");

  async function raise(kind: CallKind) {
    const body = await send<CallRow>("/calls", "POST", {
      terminalCode: terminal,
      callKind: kind,
      note: note.trim() || null,
    });
    if (body) {
      setNote("");
      setDone(`${CALL_LABEL[kind]}을(를) 불렀습니다. ${body.callNo}`);
    }
  }

  return (
    <div className="page-fill">
      <PageTitle
        id="T-16"
        title="호출"
        help="pop/t-16"
        actions={
          <TerminalSelect
            value={terminal}
            onChange={(code) => {
              setTerminal(code);
              setDone(undefined);
            }}
            terminals={terminals}
          />
        }
      />
      <ErrorNotice error={error} retry={reload} />
      <ErrorNotice error={saveError} />
      {!data ? (
        <Loading />
      ) : !here ? (
        <p className="notice">
          사용 중인 단말이 없습니다. 단말·작업자 관리(T-20)에서 먼저 등록하세요.
        </p>
      ) : !session ? (
        <p className="notice">
          먼저 시작·교대(T-01)에서 작업자 바코드를 찍으세요. 누가 불렀는지
          모르는 호출은 남기지 않습니다.
        </p>
      ) : (
        <Shell
          title="호출"
          where={`${MODE_LABEL[here.mode]} · ${here.locationCode} · ${session.operatorName}`}
        >
          {done && (
            <p role="status" className="pop-note">
              {done}
            </p>
          )}
          <div className="pop-pick" role="group" aria-label="부를 사람">
            {KINDS.map((kind) => {
              const already = open.find((c) => c.callKind === kind);
              return (
                <button
                  key={kind}
                  type="button"
                  className={already ? "secondary pop-big" : "pop-big"}
                  disabled={pending || !!already}
                  onClick={() => void raise(kind)}
                >
                  {CALL_LABEL[kind]}
                  {already ? ` (${CALL_STATUS[already.status]})` : ""}
                </button>
              );
            })}
          </div>
          <label className="pop-field">
            <span>남길 말 (선택)</span>
            <input
              value={note}
              maxLength={300}
              onChange={(e) => setNote(e.target.value)}
              placeholder="예: 수지가 떨어졌습니다"
            />
          </label>
          <p className="pop-note muted" role="note">
            같은 종류를 두 번 부를 수는 없습니다 — 재촉은 새 호출이 아니라 같은
            호출의 기다림입니다. 받고 끝내는 것은 호출 현황(T-22)에서 합니다.
          </p>
          {open.length > 0 && (
            <table className="pop-recent">
              <caption>이 단말이 올린 호출</caption>
              <tbody>
                {open.map((one) => (
                  <tr key={one.id}>
                    <td>{clock(one.raisedAt)}</td>
                    <td>{one.callNo}</td>
                    <td>{CALL_LABEL[one.callKind]}</td>
                    <td>
                      {CALL_STATUS[one.status]}
                      {one.responderName ? ` · ${one.responderName}` : ""}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
        </Shell>
      )}
    </div>
  );
}
