// T-19 라인 현황판 (DSN-22 F35). 라인 위 큰 화면에 걸어 두는 한 장 — 공정 하나가 한 줄이다.
// 목표는 MES 발행 지시에서, 실적·비가동·호출은 POP에서 온다. **반영된 것만 실적으로 센다** —
// 걸어 둔 숫자가 나중에 줄어들면 아무도 보지 않는다.
import { ErrorNotice, Loading, PageTitle } from "../shared/components";
import {
  type Board as BoardBody,
  ModuleOff,
  moduleOff,
  useLists,
} from "./common";

const num = (value: string | null) =>
  value === null ? "-" : String(Number(value));

export function Board() {
  const { data, error, reload } = useLists<[BoardBody]>(["/board"]);
  const body = data?.[0] as unknown as BoardBody | undefined;
  if (moduleOff(error)) return <ModuleOff />;

  return (
    <div className="page-fill">
      <PageTitle
        id="T-19"
        title="라인 현황판"
        help="pop/t-19"
        actions={
          <button type="button" className="secondary" onClick={reload}>
            새로 고침
          </button>
        }
      />
      <ErrorNotice error={error} retry={reload} />
      {!body ? (
        <Loading />
      ) : (
        <div className="pop-station">
          <header>
            <h1>라인 현황판</h1>
            <span className="pop-where">{body.date}</span>
          </header>
          {body.lines.length === 0 ? (
            <p className="pop-empty">
              생산 단말이 없습니다. 단말·작업자 관리(T-20)에서 먼저 등록하세요.
            </p>
          ) : (
            <table className="pop-recent">
              <caption>공정별 목표·실적·멈춤</caption>
              <thead>
                <tr>
                  <th>공정</th>
                  <th>지시 수량</th>
                  <th>LOT</th>
                  <th>진행</th>
                  <th>양품</th>
                  <th>불량</th>
                  <th>대기</th>
                  <th>비가동</th>
                  <th>호출</th>
                </tr>
              </thead>
              <tbody>
                {body.lines.map((line) => (
                  <tr key={line.locationCode}>
                    <td>
                      <strong>{line.locationCode}</strong>
                    </td>
                    <td>{num(line.planQty)}</td>
                    <td>{line.lots}</td>
                    <td>{line.running}</td>
                    <td>{num(line.goodQty)}</td>
                    <td>{num(line.defectQty)}</td>
                    <td className={line.pending > 0 ? "muted" : undefined}>
                      {line.pending}
                    </td>
                    <td
                      className={line.downtime > 0 ? "pop-reject" : undefined}
                    >
                      {line.downtime}
                    </td>
                    <td className={line.calls > 0 ? "pop-reject" : undefined}>
                      {line.calls}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
          <p className="pop-note muted" role="note">
            양품·불량은 <strong>MES가 반영한 작업 완료</strong>만 셉니다. 아직
            가져가지 않았거나 거부된 입력은 대기에 있습니다. 비가동과 호출은
            오늘 올라온 건수입니다.
          </p>
        </div>
      )}
    </div>
  );
}
