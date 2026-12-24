// T-17 내 입력·반영 결과 (DSN-22 F42~F44). 현장의 질문은 "내가 찍은 게 들어갔나"다.
// 들어가지 않았으면 두 길이 있다: **취소**(원 입력은 남고 취소 입력을 더한다)와
// **다시 제출**(고쳐서 새로 낸다, 원 입력을 가리킨다). 어느 쪽도 지우지 않는다.
import { useState } from "react";
import { ErrorNotice, Loading, PageTitle } from "../shared/components";
import {
  clock,
  type Entry,
  entryLabel,
  MODE_LABEL,
  ModuleOff,
  moduleOff,
  Result,
  type Session,
  type Terminal,
  useLists,
  useSend,
} from "./common";
import {
  Keypad,
  Station as Shell,
  TerminalSelect,
  useTerminal,
} from "./terminal";

/** 다시 제출할 때 그대로 옮기는 칸. 명세(줄)는 옮기지 않는다 — 그 화면에서 다시 넣는다. */
const COPIED = [
  "barcodeValue",
  "lotNo",
  "equipmentCode",
  "itemCode",
  "locationCode",
  "toLocationCode",
  "packingNo",
  "docNo",
  "unit",
  "reasonCode",
  "note",
] as const;
const AMOUNTS = ["qty", "goodQty", "defectQty"] as const;

export function MyEntries() {
  const { data, error, reload } = useLists<[Terminal[]]>([
    "/terminals?limit=200",
  ]);
  const terminals = (data?.[0] ?? []).filter((t) => t.isActive);
  const [terminal, setTerminal] = useTerminal(terminals.map((t) => t.code));
  const live = useLists<[Session | null, Entry[]]>(
    terminal
      ? [
          `/sessions/current?terminal=${terminal}`,
          `/entries?terminal=${terminal}&limit=30`,
        ]
      : [],
  );
  const session = live.data?.[0] as unknown as Session | null | undefined;
  const rows = (live.data?.[1] ?? []) as Entry[];
  const {
    send,
    pending,
    error: saveError,
  } = useSend(() => {
    reload();
    live.reload();
  });
  const [again, setAgain] = useState<Entry>();
  const [amounts, setAmounts] = useState<Record<string, string>>({});
  const [focus, setFocus] = useState<string>();
  const [done, setDone] = useState<string>();
  if (moduleOff(error)) return <ModuleOff />;
  const here = terminals.find((t) => t.code === terminal);
  const mode = here?.mode ?? "PRODUCTION";

  function open(entry: Entry) {
    setAgain(entry);
    setDone(undefined);
    setAmounts(
      Object.fromEntries(
        AMOUNTS.filter((name) => entry[name] !== null).map((name) => [
          name,
          String(Number(entry[name])),
        ]),
      ),
    );
    setFocus(AMOUNTS.find((name) => entry[name] !== null));
  }

  async function cancel(entry: Entry) {
    const body = await send<Entry>("/entries/cancel", "POST", {
      terminalCode: terminal,
      entryNo: entry.entryNo,
    });
    if (body) setDone(`${entry.entryNo}을(를) 취소했습니다. ${body.entryNo}`);
  }

  async function resubmit() {
    if (!again) return;
    const body = await send<Entry>("/entries", "POST", {
      terminalCode: terminal,
      entryKind: again.entryKind,
      resubmitOfEntryNo: again.entryNo,
      ...Object.fromEntries(
        COPIED.filter((name) => again[name] != null).map((name) => [
          name,
          again[name],
        ]),
      ),
      ...amounts,
    });
    if (body) {
      setAgain(undefined);
      setDone(`다시 제출했습니다. ${body.entryNo}`);
    }
  }

  return (
    <div className="page-fill">
      <PageTitle
        id="T-17"
        title="내 입력"
        help="pop/t-17"
        actions={
          <TerminalSelect
            value={terminal}
            onChange={(code) => {
              setTerminal(code);
              setAgain(undefined);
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
          먼저 시작·교대(T-01)에서 작업자 바코드를 찍으세요.
        </p>
      ) : (
        <Shell
          title="내 입력"
          where={`${MODE_LABEL[here.mode]} · ${session.operatorName}`}
        >
          {done && (
            <p role="status" className="pop-note">
              {done}
            </p>
          )}
          {again && (
            <div className="pop-card">
              <div className="pop-who">
                <strong>
                  {again.entryNo} 다시 제출 ·{" "}
                  {entryLabel(mode, again.entryKind)}
                </strong>
                <span className="pop-where">
                  {again.lotNo ?? again.itemCode ?? again.locationCode ?? "-"}
                </span>
              </div>
              {AMOUNTS.filter((name) => again[name] !== null).map((name) => (
                <label className="pop-field" key={name}>
                  <span>
                    {name === "goodQty"
                      ? "양품"
                      : name === "defectQty"
                        ? "불량"
                        : "수량"}
                  </span>
                  <input
                    inputMode="decimal"
                    value={amounts[name] ?? ""}
                    onFocus={() => setFocus(name)}
                    onChange={(e) =>
                      setAmounts((p) => ({ ...p, [name]: e.target.value }))
                    }
                  />
                </label>
              ))}
              {focus && (
                <Keypad
                  disabled={pending}
                  onKey={(press) =>
                    setAmounts((p) => ({
                      ...p,
                      [focus]:
                        press === "←"
                          ? (p[focus] ?? "").slice(0, -1)
                          : (p[focus] ?? "") + press,
                    }))
                  }
                  keys={[
                    "1",
                    "2",
                    "3",
                    "4",
                    "5",
                    "6",
                    "7",
                    "8",
                    "9",
                    ".",
                    "0",
                    "←",
                  ]}
                />
              )}
              <div className="pop-scan">
                <button
                  type="button"
                  className="pop-big"
                  disabled={pending}
                  onClick={() => void resubmit()}
                >
                  다시 제출
                </button>
                <button
                  type="button"
                  className="secondary pop-big"
                  disabled={pending}
                  onClick={() => setAgain(undefined)}
                >
                  그만두기
                </button>
              </div>
            </div>
          )}
          {rows.length === 0 ? (
            <p className="pop-empty">아직 넣은 것이 없습니다</p>
          ) : (
            <table className="pop-recent">
              <caption>최근 입력과 반영 결과</caption>
              <tbody>
                {rows.map((one) => {
                  const applied = one.importResult?.result === "APPLIED";
                  const cancelled =
                    one.entryKind === "CANCEL" || !!one.cancelledByEntryNo;
                  return (
                    <tr key={one.id}>
                      <td>{clock(one.confirmedAt)}</td>
                      <td>
                        {one.entryNo}
                        {one.cancelsEntryNo && ` ← ${one.cancelsEntryNo}`}
                        {one.resubmitOfEntryNo && ` ↻ ${one.resubmitOfEntryNo}`}
                      </td>
                      <td>{entryLabel(mode, one.entryKind)}</td>
                      <td>
                        <Result entry={one} />
                      </td>
                      <td>
                        {one.cancelledByEntryNo ? (
                          <span className="muted">취소됨</span>
                        ) : (
                          !applied &&
                          one.entryKind !== "CANCEL" && (
                            <button
                              type="button"
                              className="link-button"
                              disabled={pending}
                              onClick={() => void cancel(one)}
                            >
                              취소
                            </button>
                          )
                        )}{" "}
                        {one.importResult?.result === "REJECTED" &&
                          !cancelled &&
                          one.lineCount === 0 && (
                            <button
                              type="button"
                              className="link-button"
                              disabled={pending}
                              onClick={() => open(one)}
                            >
                              다시 제출
                            </button>
                          )}
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          )}
          <p className="pop-note muted" role="note">
            이미 반영된 입력은 여기서 되돌릴 수 없습니다 — MES·WMS 화면에서
            정정합니다. 불량·검사·실사 줄이 붙은 입력은 그 화면에서 다시
            넣으세요.
          </p>
        </Shell>
      )}
    </div>
  );
}
