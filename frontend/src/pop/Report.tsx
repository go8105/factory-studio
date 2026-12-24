// T-18 작업 일보 (DSN-22 F33). 하루 끝에 현장이 보는 한 장.
// **건수만 세지 않는다** — 찍었다고 MES·WMS에 들어간 것은 아니기 때문이다(Q1).
import { useState } from "react";
import { ErrorNotice, Loading, PageTitle } from "../shared/components";
import {
  entryLabel,
  MODE_LABEL,
  ModuleOff,
  moduleOff,
  type Report as ReportBody,
  type Terminal,
  useLists,
} from "./common";
import { Station as Shell, TerminalSelect, useTerminal } from "./terminal";

const sum = (value: string | null) =>
  value === null ? "" : String(Number(value));

export function Report() {
  const { data, error, reload } = useLists<[Terminal[]]>([
    "/terminals?limit=200",
  ]);
  const terminals = (data?.[0] ?? []).filter((t) => t.isActive);
  const [terminal, setTerminal] = useTerminal(terminals.map((t) => t.code));
  const [on, setOn] = useState("");
  const live = useLists<[ReportBody]>(
    terminal
      ? [`/daily-report?terminal=${terminal}${on ? `&on=${on}` : ""}`]
      : [],
  );
  const body = live.data?.[0] as unknown as ReportBody | undefined;
  if (moduleOff(error)) return <ModuleOff />;
  const here = terminals.find((t) => t.code === terminal);

  return (
    <div className="page-fill">
      <PageTitle
        id="T-18"
        title="작업 일보"
        help="pop/t-18"
        actions={
          <>
            <label>
              날짜
              <input
                type="date"
                value={on || (body?.date ?? "")}
                onChange={(e) => setOn(e.target.value)}
              />
            </label>
            <TerminalSelect
              value={terminal}
              onChange={setTerminal}
              terminals={terminals}
            />
          </>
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
          title={`${here.name} 일보`}
          where={`${MODE_LABEL[here.mode]} · ${body?.date ?? ""}`}
        >
          {!body ? (
            <Loading />
          ) : body.rows.length === 0 ? (
            <p className="pop-empty">이 날 이 단말에서 넣은 것이 없습니다</p>
          ) : (
            <table className="pop-recent">
              <caption>작업자·입력 종류별 하루 합계</caption>
              <thead>
                <tr>
                  <th>작업자</th>
                  <th>입력</th>
                  <th>건수</th>
                  <th>수량</th>
                  <th>양품</th>
                  <th>불량</th>
                  <th>반영</th>
                </tr>
              </thead>
              <tbody>
                {body.rows.map((row) => (
                  <tr key={`${row.operatorCode}-${row.entryKind}`}>
                    <td>{row.operatorName ?? row.operatorCode}</td>
                    <td>{entryLabel(body.mode, row.entryKind)}</td>
                    <td>{row.entries}</td>
                    <td>{sum(row.qty)}</td>
                    <td>{sum(row.goodQty)}</td>
                    <td>{sum(row.defectQty)}</td>
                    <td>
                      반영 {row.applied}
                      {row.rejected > 0 && (
                        <span className="pop-reject">
                          {" "}
                          · 거부 {row.rejected}
                        </span>
                      )}
                      {row.pending > 0 && (
                        <span className="muted"> · 대기 {row.pending}</span>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
          <p className="pop-note muted" role="note">
            반영은 MES·WMS가 가져가 자기 규칙으로 다시 검증한 결과입니다. 대기는
            아직 가져가지 않은 것이고, 거부된 것은 내 입력(T-17)에서 고쳐 다시
            낼 수 있습니다.
          </p>
        </Shell>
      )}
    </div>
  );
}
