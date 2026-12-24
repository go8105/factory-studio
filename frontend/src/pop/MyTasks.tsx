// T-02 내 작업 목록 (DSN-22 F32). **목표는 POP가 쥐고 있지 않다** — 생산은 MES 발행 지시,
// 창고는 열린 창고 지시에 적혀 있다. 여기서는 묻고 보여 줄 뿐 아무것도 쓰지 않는다.
import { ErrorNotice, Loading, PageTitle } from "../shared/components";
import {
  entryLabel,
  MODE_LABEL,
  ModuleOff,
  moduleOff,
  type Task,
  type TaskList,
  type Terminal,
  useLists,
  type WorkTask,
} from "./common";
import { Station as Shell, TerminalSelect, useTerminal } from "./terminal";

const qty = (value: string | null) =>
  value === null ? "-" : String(Number(value));

export function MyTasks() {
  const { data, error, reload } = useLists<[Terminal[]]>([
    "/terminals?limit=200",
  ]);
  const terminals = (data?.[0] ?? []).filter((t) => t.isActive);
  const [terminal, setTerminal] = useTerminal(terminals.map((t) => t.code));
  const live = useLists<[TaskList]>(
    terminal ? [`/tasks?terminal=${terminal}`] : [],
  );
  const body = live.data?.[0] as unknown as TaskList | undefined;
  if (moduleOff(error)) return <ModuleOff />;
  const here = terminals.find((t) => t.code === terminal);

  return (
    <div className="page-fill">
      <PageTitle
        id="T-02"
        title="내 작업 목록"
        help="pop/t-02"
        actions={
          <TerminalSelect
            value={terminal}
            onChange={setTerminal}
            terminals={terminals}
          />
        }
      />
      <ErrorNotice error={error} retry={reload} />
      <ErrorNotice error={live.error} retry={live.reload} />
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
        >
          {!body ? (
            <Loading />
          ) : body.solutionOff ? (
            <p className="pop-empty">
              {body.mode === "PRODUCTION" ? "MES" : "WMS"}를 사용하지 않습니다.
              할 일을 알려 줄 곳이 없습니다.
            </p>
          ) : body.tasks.length === 0 ? (
            <p className="pop-empty">지금 이 자리에서 할 일이 없습니다</p>
          ) : (
            <table className="pop-recent">
              <caption>
                {body.locationCode}에서 기다리는 일 {body.tasks.length}건
              </caption>
              <tbody>
                {body.mode === "PRODUCTION"
                  ? (body.tasks as WorkTask[]).map((one) => (
                      <tr key={`${one.lotNo}-${one.sequenceNo}`}>
                        <td>{one.lotNo}</td>
                        <td>
                          {one.itemCode} {one.itemName}
                        </td>
                        <td>
                          {one.sequenceNo}. {one.processName}
                        </td>
                        <td>
                          {qty(one.planQty)} {one.unit}
                        </td>
                        <td>
                          {one.state === "RUNNING" ? (
                            <strong>진행 중</strong>
                          ) : (
                            <span className="muted">대기</span>
                          )}
                        </td>
                      </tr>
                    ))
                  : (body.tasks as Task[]).map((one, index) => (
                      <tr key={`${one.docNo}-${one.lineNo}-${index}`}>
                        <td>{entryLabel("WAREHOUSE", one.entryKind)}</td>
                        <td>{one.docNo}</td>
                        <td>
                          {one.itemCode} {one.itemName}
                          {one.lotNo ? ` · ${one.lotNo}` : ""}
                        </td>
                        <td>
                          {qty(one.qty)} {one.unit}
                        </td>
                        <td>{one.toLocation ?? one.fromLocation ?? "-"}</td>
                      </tr>
                    ))}
              </tbody>
            </table>
          )}
          <p className="pop-note muted" role="note">
            {body?.mode === "PRODUCTION"
              ? "앞 공정이 아직 끝나지 않은 LOT은 보이지 않습니다. 여기 뜬 것만 지금 집을 수 있습니다."
              : "생산 불출은 구역으로 가르지 않습니다 — 어느 LOT을 어디서 뺄지는 WMS가 선입선출로 고릅니다."}
          </p>
        </Shell>
      )}
    </div>
  );
}
