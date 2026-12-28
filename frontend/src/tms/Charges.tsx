// R-08 운행 비용 — 운임 줄과 사람이 적는 비용 (DSN-23 F31·F33, Q5·Q7).
// **운임(기본·경유지)은 운행이 끝난 자리에서 운임표로 생깁니다.** 여기서는 대기·유류·통행료를
// 더하고, 확정된 정산에 들어간 배차는 더 고치지 않습니다.
import { useState } from "react";
import {
  Badge,
  DataTable,
  DetailPanel,
  EmptyState,
  ErrorNotice,
  Field,
  Loading,
  PageTitle,
  ScreenIntro,
  type Column,
} from "../shared/components";
import { useApiSend } from "../shared/hooks";
import { moduleOff, useGet } from "./hooks";
import {
  CHARGE_LABEL,
  DISPATCH_LABEL,
  DISPATCH_TONE,
  MANUAL_KINDS,
  MODULE_OFF,
  money,
  OWNERSHIP_LABEL,
  TMS,
  type Charge,
  type ChargeKind,
  type Charges as ChargeList,
  type Dispatch,
} from "./common";

function Detail({ no, onChanged }: { no: string; onChanged: () => void }) {
  const detail = useGet<ChargeList>(`/dispatches/${no}/charges`);
  const [kind, setKind] = useState<ChargeKind>("WAITING");
  const [amount, setAmount] = useState("");
  const [note, setNote] = useState("");
  const send = useApiSend(TMS, () => {
    detail.reload();
    onChanged();
  });
  if (detail.error) return <ErrorNotice error={detail.error} />;
  if (!detail.data) return <Loading />;
  const data = detail.data;
  const columns: Column<Charge>[] = [
    { key: "kind", label: "종류", render: (r) => CHARGE_LABEL[r.kind] },
    { key: "amount", label: "금액", render: (r) => money(r.amount) },
    { key: "note", label: "메모", render: (r) => r.note ?? "—" },
    {
      key: "currency",
      label: "관리",
      render: (r) =>
        data.locked || !MANUAL_KINDS.includes(r.kind) ? (
          "—"
        ) : (
          <button
            type="button"
            className="link-button"
            disabled={send.pending}
            onClick={() =>
              send.send(`/dispatches/${no}/charges/${r.id}`, "DELETE")
            }
          >
            삭제
          </button>
        ),
    },
  ];
  return (
    <>
      <dl className="summary">
        <dt>차량</dt>
        <dd>{OWNERSHIP_LABEL[data.ownership]}</dd>
        <dt>합계</dt>
        <dd>
          <strong>{money(data.totalAmount)}</strong>
        </dd>
        {data.settlementNo && (
          <>
            <dt>정산</dt>
            <dd>
              {data.settlementNo} {data.locked ? "(확정)" : "(작성 중)"}
            </dd>
          </>
        )}
      </dl>
      {data.rows.length ? (
        <DataTable
          rows={data.rows}
          columns={columns}
          caption="비용"
          offset={0}
          total={data.rows.length}
          limit={data.rows.length}
          onPage={() => {}}
        />
      ) : (
        <p className="notice">
          운임 줄이 없습니다. 그 권역·톤수의{" "}
          <strong>운임표가 없으면 운임을 만들지 않습니다</strong> — 0원이라는
          뜻이 아닙니다. 운임표(R-13)를 먼저 등록하세요.
        </p>
      )}
      {data.status !== "COMPLETED" ? (
        <p className="muted">운행이 끝난 뒤에 비용을 적습니다.</p>
      ) : data.locked ? (
        <p className="muted">
          확정된 정산에 들어간 배차입니다. 고치려면 정산을 먼저 취소하세요.
        </p>
      ) : (
        <form
          className="form-panel-foot"
          aria-label="비용 추가"
          onSubmit={async (event) => {
            event.preventDefault();
            const done = await send.send(`/dispatches/${no}/charges`, "POST", {
              kind,
              amount,
              note: note || null,
            });
            if (done) {
              setAmount("");
              setNote("");
            }
          }}
        >
          <label className="field">
            종류
            <select
              value={kind}
              onChange={(event) => setKind(event.target.value as ChargeKind)}
            >
              {MANUAL_KINDS.map((k) => (
                <option key={k} value={k}>
                  {CHARGE_LABEL[k]}
                </option>
              ))}
            </select>
          </label>
          <Field
            label="금액"
            inputMode="decimal"
            value={amount}
            onChange={(event) => setAmount(event.target.value)}
          />
          <Field
            label="메모"
            value={note}
            onChange={(event) => setNote(event.target.value)}
          />
          <button type="submit" disabled={send.pending || !amount.trim()}>
            비용 추가
          </button>
        </form>
      )}
      {!!send.error && <ErrorNotice error={send.error} />}
    </>
  );
}

export function Charges() {
  const [open, setOpen] = useState<string>();
  const list = useGet<Dispatch[]>("/dispatches?status=COMPLETED");
  const inbound = useGet<Dispatch[]>("/inbound-dispatches");
  if (moduleOff(list.error))
    return (
      <EmptyState reason={MODULE_OFF} to="/workspace" action="내 공간으로" />
    );
  if (list.error) return <ErrorNotice error={list.error} />;
  if (!list.data) return <Loading />;
  // 조달 목록은 상태를 거르지 않으므로 여기서 완료만 남긴다.
  const done = (inbound.data ?? []).filter((d) => d.status === "COMPLETED");
  const rows = [...list.data, ...done]
    .filter((d) => d.direction === "OUTBOUND" || d.status === "COMPLETED")
    .map((d) => ({ ...d, id: d.dispatchNo }))
    .sort((a, b) => (a.dispatchNo < b.dispatchNo ? 1 : -1));
  const columns: Column<(typeof rows)[number]>[] = [
    { key: "id", label: "배차" },
    { key: "dispatchOn", label: "운행일" },
    {
      key: "direction",
      label: "방향",
      render: (r) => (r.direction === "INBOUND" ? "조달" : "출하"),
    },
    { key: "vehicleNo", label: "차량" },
    {
      key: "ownership",
      label: "소유",
      render: (r) => OWNERSHIP_LABEL[r.ownership],
    },
    { key: "stopCount", label: "방문" },
    {
      key: "status",
      label: "상태",
      render: (r) => (
        <Badge tone={DISPATCH_TONE[r.status]}>{DISPATCH_LABEL[r.status]}</Badge>
      ),
    },
    {
      key: "driverCode",
      label: "관리",
      render: (r) => (
        <button
          type="button"
          className="link-button"
          onClick={() => setOpen(r.dispatchNo)}
        >
          비용
        </button>
      ),
    },
  ];
  return (
    <>
      <PageTitle
        id="R-08"
        title="운행 비용"
        subtitle="운행을 마친 배차의 운임과 운행비입니다"
        help="tms/r-08"
      />
      <ScreenIntro>
        <p>
          <strong>운임은 운행이 끝난 자리에서 운임표로 생깁니다</strong> — 기본
          운임 한 줄과 경유지 수만큼의 줄입니다. 맞는 운임표가 없으면{" "}
          <strong>0원짜리 줄을 만들지 않습니다</strong>. 대기·유류·통행료는
          여기서 사람이 적습니다.
        </p>
      </ScreenIntro>
      {rows.length ? (
        <DataTable
          rows={rows}
          columns={columns}
          caption="운행을 마친 배차"
          offset={0}
          total={rows.length}
          limit={rows.length}
          onPage={() => {}}
        />
      ) : (
        <EmptyState
          reason="운행을 마친 배차가 없습니다."
          action="배차 보기"
          to="/tms/dispatches"
        />
      )}
      {open && (
        <DetailPanel
          title={`${open} 비용`}
          wide
          onClose={() => setOpen(undefined)}
        >
          <Detail no={open} onChanged={list.reload} />
        </DetailPanel>
      )}
    </>
  );
}
