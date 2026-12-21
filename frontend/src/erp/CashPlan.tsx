// E-41 자금 계획 (DSN-11 F83). 손으로 적은 예정 + 채권·채무 만기. 만기액은 저장하지 않는다.
import { useState } from "react";
import {
  DataTable,
  ErrorNotice,
  Loading,
  PageTitle,
} from "../shared/components";
import { Master, type InputField } from "./Master";
import {
  ModuleOff,
  moduleOff,
  monthsAhead,
  Period,
  today,
  useLists,
  won,
} from "./common";

type Item = {
  expectedOn: string;
  direction: "IN" | "OUT";
  amount: string;
  memo: string;
  bankAlias: string | null;
};
type Day = {
  expectedOn: string;
  in: string;
  out: string;
  balance: string;
  items: Item[];
};
type Plan = {
  from: string;
  to: string;
  opening: string;
  closing: string;
  days: Day[];
};
const items: InputField[] = [
  { key: "expectedOn", label: "예정일", type: "date" },
  {
    key: "direction",
    label: "구분",
    options: [
      ["IN", "입금"],
      ["OUT", "출금"],
    ],
    initial: "OUT",
  },
  { key: "amount", label: "금액", initial: "0" },
  { key: "memo", label: "내용", maxLength: 300 },
  {
    key: "bankAccountId",
    label: "계좌",
    nullable: true,
    lookup: { path: "/api/v1/erp/bank-accounts", code: "code", name: "alias" },
  },
];

export function CashPlan() {
  const [period, setPeriod] = useState({ from: today(), to: monthsAhead(3) });
  const { data, error, reload } = useLists<[Plan]>([
    `/cash-plan?date_from=${period.from}&date_to=${period.to}`,
  ]);
  const body = data?.[0] as unknown as Plan | undefined;
  if (moduleOff(error)) return <ModuleOff />;
  const rows = (body?.days ?? []).flatMap((day, index) =>
    day.items.map((item, line) => ({
      ...item,
      id: index * 1000 + line,
      balance: line === day.items.length - 1 ? day.balance : "",
    })),
  );

  return (
    <div className="page-fill">
      <PageTitle
        id="E-41"
        title="자금 계획"
        help="erp/e-41"
        actions={
          <Period
            from={period.from}
            to={period.to}
            set={(patch) => setPeriod({ ...period, ...patch })}
          />
        }
      />
      <p className="muted" role="note">
        손으로 적은 예정 항목에 <strong>채권·채무 만기</strong>를 더해 날짜별로
        봅니다. 만기 예정액은 <strong>저장하지 않고</strong> 조회할 때 잔액에서
        합칩니다. 시작 잔고는 기간 전까지의 계좌 입출금 합계입니다 — 은행 잔고를
        가져오는 것이 아닙니다.
      </p>
      <ErrorNotice error={error} retry={reload} />
      {!body ? (
        <Loading />
      ) : (
        <>
          <div className="section-heading">
            <h2>잔고 추이</h2>
            <strong>
              시작 {won(body.opening)} → 끝 {won(body.closing)}
            </strong>
          </div>
          <DataTable
            rows={rows}
            columns={[
              { key: "expectedOn", label: "예정일" },
              {
                key: "direction",
                label: "구분",
                render: (r) => (r.direction === "IN" ? "입금" : "출금"),
              },
              { key: "memo", label: "내용", wrap: true },
              { key: "bankAlias", label: "계좌" },
              { key: "amount", label: "금액", render: (r) => won(r.amount) },
              {
                key: "balance",
                label: "그날 잔고",
                render: (r) =>
                  r.balance ? <strong>{won(r.balance)}</strong> : "—",
              },
            ]}
            caption="자금 계획"
            offset={0}
            total={rows.length}
            limit={rows.length || 1}
            onPage={() => undefined}
            empty="이 기간에 예정된 입출금이 없습니다."
          />
          <Master
            embedded
            id="E-41"
            title="예정 항목"
            path="/api/v1/erp/cash-plan-items"
            fields={items}
          />
        </>
      )}
    </div>
  );
}
