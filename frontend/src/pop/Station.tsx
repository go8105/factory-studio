// T-01 시작·교대 (DSN-22 F02). 현장은 로그인하지 않는다 — 작업자 바코드를 찍는다.
import { useState } from "react";
import { ErrorNotice, Loading, PageTitle } from "../shared/components";
import {
  clock,
  MODE_LABEL,
  ModuleOff,
  moduleOff,
  type Operator,
  type Session,
  type Terminal,
  useLists,
  useSend,
} from "./common";
import { ScanField, Station as Shell, useTerminal } from "./terminal";

export function Station() {
  const { data, error, reload } = useLists<[Terminal[], Operator[]]>([
    "/terminals?limit=200",
    "/operators?limit=200",
  ]);
  const terminals = (data?.[0] ?? []).filter((t) => t.isActive);
  const operators = (data?.[1] ?? []).filter((o) => o.isActive);
  const [terminal, setTerminal] = useTerminal(terminals.map((t) => t.code));
  const open = useLists<[Session | null]>(
    terminal ? [`/sessions/current?terminal=${terminal}`] : [],
  );
  const session = open.data?.[0] as unknown as Session | null | undefined;
  const {
    send,
    pending,
    error: saveError,
  } = useSend(() => {
    reload();
    open.reload();
  });
  const [badge, setBadge] = useState("");
  const [done, setDone] = useState<string>();
  if (moduleOff(error)) return <ModuleOff />;
  const here = terminals.find((t) => t.code === terminal);

  async function scan(code: string) {
    const body = await send<Session>("/sessions", "POST", {
      terminalCode: terminal,
      operatorCode: code,
    });
    if (body) {
      setBadge("");
      setDone(
        body.handover
          ? `${body.operatorName}으로 교대했습니다.`
          : `${body.operatorName}, 시작합니다.`,
      );
    }
  }

  async function end() {
    const body = await send<Session>("/sessions/end", "POST", {
      terminalCode: terminal,
    });
    if (body) setDone("단말을 닫았습니다.");
  }

  return (
    <div className="page-fill">
      <PageTitle
        id="T-01"
        title="시작·교대"
        help="pop/t-01"
        actions={
          <label>
            단말
            <select
              value={terminal}
              onChange={(e) => {
                setTerminal(e.target.value);
                setDone(undefined);
              }}
            >
              {terminals.map((t) => (
                <option key={t.code} value={t.code}>
                  {t.code} {t.name}
                </option>
              ))}
            </select>
          </label>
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
      ) : (
        <Shell
          title={here.name}
          where={`${MODE_LABEL[here.mode]} · ${here.locationCode}`}
          actions={
            session ? (
              <button
                type="button"
                className="secondary pop-big"
                disabled={pending}
                onClick={() => void end()}
              >
                단말 닫기
              </button>
            ) : undefined
          }
        >
          {session ? (
            <div className="pop-who">
              <strong>{session.operatorName}</strong>
              <span className="pop-where">{session.operatorCode}</span>
              <span className="pop-since">
                {clock(session.startedAt)}부터 서 있습니다
              </span>
            </div>
          ) : (
            <p className="pop-empty">작업자 바코드를 찍으세요</p>
          )}
          {done && (
            <p role="status" className="pop-note">
              {done}
            </p>
          )}
          <ScanField
            label="작업자 바코드"
            value={badge}
            onChange={setBadge}
            onSubmit={(code) => void scan(code)}
            disabled={pending}
            submitLabel={session ? "교대" : "시작"}
            suggestions={operators
              .filter((o) =>
                here.mode === "PRODUCTION"
                  ? o.role !== "WAREHOUSE"
                  : o.role !== "PRODUCTION",
              )
              .slice(0, 4)
              .map((o) => ({ code: o.code, label: `${o.code} ${o.name}` }))}
          />
          <p className="pop-note muted" role="note">
            단말 하나에 서 있는 사람은 한 명입니다. 다른 바코드를 찍으면{" "}
            <strong>교대</strong>입니다 — 앞사람 세션을 닫고 새로 엽니다. 생산
            단말에는 생산(또는 생산·창고) 작업자만 설 수 있습니다.
          </p>
        </Shell>
      )}
    </div>
  );
}
