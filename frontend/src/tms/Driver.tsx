// R-06 기사: 내 배송 · R-07 기사: 도착·인수·실패 (DSN-23 F22~F25, 현장 단말 패턴 K).
//
// POP의 K 엔진을 그대로 쓴다(설계서 5장: "기사 화면은 POP와 같은 현장 단말 패턴 K").
// 트럭 안에서 한 손으로 쓰는 화면이라 단추가 크고, **기사 코드 하나로 자기 일을 찾는다** —
// 여기에는 로그인이 없다.
import { useState, type ReactNode } from "react";
import { ErrorNotice, Loading, PageTitle } from "../shared/components";
import { ScanField, Station as Shell } from "../pop/terminal";
import { useApiLists, useApiSend } from "../shared/hooks";
import { fieldErrors, moduleOff, useGet } from "./hooks";
import {
  DISPATCH_LABEL,
  MODULE_OFF,
  STOP_LABEL,
  TMS,
  weight,
  type Dispatch,
  type Driver,
  type Stop,
} from "./common";

const FAIL_REASONS = [
  { code: "ABSENT", label: "부재" },
  { code: "REFUSED", label: "거부" },
  { code: "DAMAGED", label: "파손" },
  { code: "OTHER", label: "기타" },
] as const;

export const FAIL_LABEL: Record<string, string> = Object.fromEntries(
  FAIL_REASONS.map((r) => [r.code, r.label]),
);

const clock = (value: string | null) =>
  value === null ? "—" : new Date(value).toLocaleTimeString("ko-KR");

/** 기사 코드를 받아 그 사람의 운행을 넘겨준다. 두 화면이 같은 문을 쓴다. */
function DriverGate({
  id,
  title,
  help,
  children,
}: {
  id: string;
  title: string;
  help: string;
  children: (runs: Dispatch[], reload: () => void) => ReactNode;
}) {
  const [typed, setTyped] = useState("");
  const [code, setCode] = useState("");
  const list = useApiLists<[Driver[]]>(TMS, ["/drivers?limit=200"]);
  const mine = useGet<Dispatch[]>(
    code ? `/my-dispatches?driver=${encodeURIComponent(code)}` : null,
  );
  const drivers = (list.data?.[0] ?? []).filter((d) => d.isActive);
  const me = drivers.find((d) => d.code === code);

  if (moduleOff(list.error))
    return (
      <div className="page-fill">
        <PageTitle id={id} title={title} help={help} />
        <p className="notice">{MODULE_OFF}</p>
      </div>
    );

  return (
    <div className="page-fill">
      <PageTitle id={id} title={title} help={help} />
      <ErrorNotice error={list.error} retry={list.reload} />
      {!list.data ? (
        <Loading />
      ) : !code ? (
        <div className="pop-station">
          <ScanField
            label="기사 코드"
            value={typed}
            onChange={setTyped}
            onSubmit={setCode}
            submitLabel="내 배송 보기"
            suggestions={drivers.map((d) => ({
              code: d.code,
              label: `${d.name} (${d.code})`,
            }))}
          />
          {drivers.length === 0 && (
            <p className="pop-empty">
              등록된 기사가 없습니다. 차량·기사(R-10)에서 먼저 등록하세요.
            </p>
          )}
        </div>
      ) : (
        <Shell
          title={me ? me.name : code}
          where={me ? me.code : "등록되지 않은 기사 코드"}
          actions={
            <button
              type="button"
              className="link-button"
              onClick={() => {
                setCode("");
                setTyped("");
              }}
            >
              다른 기사
            </button>
          }
        >
          <ErrorNotice error={mine.error} retry={mine.reload} />
          {!mine.data ? (
            <Loading />
          ) : mine.data.length === 0 ? (
            <p className="pop-empty">상차를 마친 내 배송이 없습니다</p>
          ) : (
            children(mine.data, mine.reload)
          )}
        </Shell>
      )}
    </div>
  );
}

function RunHead({ run }: { run: Dispatch }) {
  return (
    <p className="pop-note">
      <strong>{run.dispatchNo}</strong> · {run.dispatchOn} · {run.vehicleNo} ·{" "}
      {DISPATCH_LABEL[run.status]} · {weight(run.weightKg)}
    </p>
  );
}

export function MyDeliveries() {
  return (
    <DriverGate id="R-06" title="기사: 내 배송" help="tms/r-06">
      {(runs) =>
        runs.map((run) => (
          <div className="pop-card" key={run.dispatchNo}>
            <RunHead run={run} />
            <table className="pop-recent">
              <caption>갈 곳 {run.stops?.length ?? 0}곳</caption>
              <tbody>
                {(run.stops ?? []).map((stop) => (
                  <tr key={stop.seq}>
                    <td>{stop.seq}</td>
                    <td>
                      {stop.pointName}
                      <br />
                      <span className="muted">{stop.address}</span>
                    </td>
                    <td>{stop.unloadNote ?? "—"}</td>
                    <td>{weight(stop.weightKg)}</td>
                    <td>
                      <strong>{STOP_LABEL[stop.status]}</strong>
                      <br />
                      <span className="muted">
                        {stop.finishedAt
                          ? clock(stop.finishedAt)
                          : stop.arrivedAt
                            ? clock(stop.arrivedAt)
                            : ""}
                      </span>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ))
      }
    </DriverGate>
  );
}

/** 도착한 방문 하나를 끝낸다. 인수·부분 인수·실패가 요구하는 칸이 서로 다르다. */
function FinishCard({
  no,
  stop,
  onDone,
}: {
  no: string;
  stop: Stop;
  onDone: () => void;
}) {
  const [result, setResult] = useState<"DELIVERED" | "PARTIAL" | "FAILED">(
    "DELIVERED",
  );
  const [receiver, setReceiver] = useState("");
  const [reason, setReason] = useState("");
  const [note, setNote] = useState("");
  const send = useApiSend(TMS, onDone);
  const failed = result === "FAILED";
  // 칸 하나를 가리키는 오류는 그 칸 밑에 적는다. 단말 화면에서 JSON을 읽게 하지 않는다.
  const errors = fieldErrors(send.error);

  return (
    <div className="pop-card">
      <div className="pop-pick">
        {(
          [
            ["DELIVERED", "인수"],
            ["PARTIAL", "부분 인수"],
            ["FAILED", "실패"],
          ] as const
        ).map(([value, label]) => (
          <button
            key={value}
            type="button"
            className={result === value ? "pop-big" : "secondary"}
            onClick={() => setResult(value)}
          >
            {label}
          </button>
        ))}
      </div>
      {failed ? (
        <div className="pop-pick" role="group" aria-label="실패 사유">
          {FAIL_REASONS.map((r) => (
            <button
              key={r.code}
              type="button"
              className={reason === r.code ? "pop-big" : "secondary"}
              onClick={() => setReason(r.code)}
            >
              {r.label}
            </button>
          ))}
        </div>
      ) : (
        <>
          <label className="pop-field">
            받은 사람
            <input
              value={receiver}
              aria-invalid={!!errors.receiverName}
              onChange={(e) => setReceiver(e.target.value)}
              autoComplete="off"
            />
          </label>
          {errors.receiverName && (
            <p className="pop-reject">{errors.receiverName}</p>
          )}
        </>
      )}
      {errors.failReason && <p className="pop-reject">{errors.failReason}</p>}
      <label className="pop-field">
        {result === "PARTIAL" ? "덜 간 것" : "메모"}
        <input
          value={note}
          aria-invalid={!!errors.note}
          onChange={(e) => setNote(e.target.value)}
          autoComplete="off"
        />
      </label>
      {errors.note && <p className="pop-reject">{errors.note}</p>}
      {!!send.error && !Object.keys(errors).length && (
        <ErrorNotice error={send.error} />
      )}
      <button
        type="button"
        className="pop-big"
        disabled={send.pending}
        onClick={() =>
          void send.send(`/dispatches/${no}/stops/${stop.seq}/finish`, "POST", {
            result,
            receiverName: failed ? null : receiver,
            failReason: failed ? reason || null : null,
            note: note || null,
          })
        }
      >
        기록
      </button>
    </div>
  );
}

export function DeliveryResult() {
  const [open, setOpen] = useState<string>();
  return (
    <DriverGate id="R-07" title="기사: 도착·인수·실패" help="tms/r-07">
      {(runs, reload) => {
        const driving = runs.filter((r) => r.status === "DEPARTED");
        if (driving.length === 0)
          return (
            <p className="pop-empty">
              출발한 배송이 없습니다. 상차를 마치고 배차 상세(R-04)에서 출발을
              찍어야 여기에 나옵니다.
            </p>
          );
        return driving.map((run) => (
          <div className="pop-card" key={run.dispatchNo}>
            <RunHead run={run} />
            {(run.stops ?? []).map((stop) => (
              <div className="pop-lines" key={stop.seq}>
                <p className="pop-field">
                  <strong>
                    {stop.seq}. {stop.pointName}
                  </strong>{" "}
                  <span className="muted">{stop.address}</span>{" "}
                  <span>{STOP_LABEL[stop.status]}</span>
                </p>
                <StopAction
                  no={run.dispatchNo}
                  stop={stop}
                  open={open === `${run.dispatchNo}/${stop.seq}`}
                  setOpen={setOpen}
                  reload={reload}
                />
              </div>
            ))}
          </div>
        ));
      }}
    </DriverGate>
  );
}

function StopAction({
  no,
  stop,
  open,
  setOpen,
  reload,
}: {
  no: string;
  stop: Stop;
  open: boolean;
  setOpen: (key: string | undefined) => void;
  reload: () => void;
}) {
  const send = useApiSend(TMS, reload);
  if (stop.status === "LOADED")
    return (
      <>
        {!!send.error && <ErrorNotice error={send.error} />}
        <button
          type="button"
          className="pop-big"
          disabled={send.pending}
          onClick={() =>
            void send.send(`/dispatches/${no}/stops/${stop.seq}/arrive`, "POST")
          }
        >
          도착
        </button>
      </>
    );
  if (stop.status === "ARRIVED")
    return open ? (
      <FinishCard
        no={no}
        stop={stop}
        onDone={() => {
          setOpen(undefined);
          reload();
        }}
      />
    ) : (
      <button
        type="button"
        className="pop-big"
        onClick={() => setOpen(`${no}/${stop.seq}`)}
      >
        배송 끝내기
      </button>
    );
  return (
    <p className="pop-note muted">
      {stop.receiverName
        ? `${stop.receiverName} 인수 · ${clock(stop.finishedAt)}`
        : stop.failReason
          ? `${FAIL_LABEL[stop.failReason]} · ${clock(stop.finishedAt)}`
          : "—"}
      {stop.note ? ` · ${stop.note}` : ""}
    </p>
  );
}
