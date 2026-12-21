// E-39 계좌·입출금 (DSN-11 F81). 은행에서 가져오지 않는다 — 손으로 적는다.
import { useState, type FormEvent } from "react";
import {
  DataTable,
  ErrorNotice,
  Field,
  FormPanel,
  Loading,
  PageTitle,
  useDiscardGuard,
} from "../shared/components";
import { Master, type InputField } from "./Master";
import {
  fieldErrors,
  ModuleOff,
  moduleOff,
  today,
  useLists,
  useSend,
  won,
} from "./common";

type Txn = {
  id: number;
  bankAccountId: number;
  txnOn: string;
  direction: "IN" | "OUT";
  amount: string;
  counterparty: string | null;
  memo: string | null;
  bankCode: string;
  bankAlias: string;
  maskedNo: string;
  receiptNo: string | null;
  paymentNo: string | null;
};
type Account = { id: number; code: string; alias: string; isActive: boolean };
type Money = {
  id: number;
  receiptNo?: string;
  paymentNo?: string;
  status: string;
  amount: string;
};

const accounts: InputField[] = [
  { key: "code", label: "코드", maxLength: 30 },
  { key: "bankName", label: "은행", maxLength: 60 },
  { key: "alias", label: "계좌 별칭", maxLength: 100 },
  // 실제 계좌번호를 담지 않는다. 합성 마스킹 값만.
  { key: "maskedNo", label: "계좌번호(마스킹)", maxLength: 20 },
  {
    key: "accountId",
    label: "연결 계정",
    lookup: {
      path: "/api/v1/erp/accounts",
      code: "accountCode",
      name: "accountName",
    },
  },
  { key: "isActive", label: "사용", type: "checkbox" },
];

export function Banking() {
  const { data, error, reload } = useLists<
    [Txn[], Account[], Money[], Money[]]
  >([
    "/bank-transactions",
    "/bank-accounts?limit=200",
    "/receipts",
    "/payments",
  ]);
  const { send, pending, error: saveError, setError } = useSend(reload);
  const [open, setOpen] = useState(false);
  const [form, setForm] = useState({
    bankAccountId: 0,
    txnOn: today(),
    direction: "IN",
    amount: "",
    counterparty: "",
    memo: "",
    link: "",
  });
  const [rows, bankAccounts, receipts, payments] = data ?? [
    undefined,
    [],
    [],
    [],
  ];
  const errors = fieldErrors(saveError);
  const guard = useDiscardGuard(form.bankAccountId !== 0 || form.amount !== "");
  if (moduleOff(error)) return <ModuleOff />;
  const confirmed = [
    ...receipts
      .filter((r) => r.status === "confirmed")
      .map((r) => ({ ...r, kind: "receipt" })),
    ...payments
      .filter((p) => p.status === "confirmed")
      .map((p) => ({ ...p, kind: "payment" })),
  ];

  function close() {
    setOpen(false);
    setForm({ ...form, amount: "", counterparty: "", memo: "", link: "" });
    setError(undefined);
  }

  async function submit(event: FormEvent) {
    event.preventDefault();
    if (pending || !form.bankAccountId) return;
    const [kind, id] = form.link ? form.link.split(":") : [];
    const saved = await send("/bank-transactions", "POST", {
      bankAccountId: form.bankAccountId,
      txnOn: form.txnOn,
      direction: form.direction,
      amount: form.amount || "0",
      counterparty: form.counterparty || undefined,
      memo: form.memo || undefined,
      receiptId: kind === "receipt" ? Number(id) : undefined,
      paymentId: kind === "payment" ? Number(id) : undefined,
    });
    if (saved) close();
  }

  return (
    <div className="page-fill">
      <PageTitle
        id="E-39"
        title="계좌·입출금"
        help="erp/e-39"
        actions={
          <button
            type="button"
            aria-pressed={open}
            onClick={() => setOpen(!open)}
          >
            입출금 기록
          </button>
        }
      />
      <p className="notice">
        <strong>은행에서 가져오지 않습니다</strong> — 전부 손으로 적습니다.
        계좌번호는 <strong>합성 마스킹 값</strong>만 둡니다. 수금·지급 문서를
        이으면 <strong>방향과 금액을 문서에서 가져옵니다</strong> — 손으로 다시
        적으면 둘이 어긋나고, 어긋난 쪽이 맞는지 아무도 모릅니다.
      </p>
      <ErrorNotice error={error} retry={reload} />
      <ErrorNotice error={Object.keys(errors).length ? undefined : saveError} />
      {!rows ? (
        <Loading />
      ) : (
        <div className="split-view fill">
          <section className="fill">
            <div className="section-block">
              <DataTable
                rows={rows}
                columns={[
                  { key: "txnOn", label: "일자" },
                  {
                    key: "bankAlias",
                    label: "계좌",
                    render: (r) => `${r.bankAlias} ${r.maskedNo}`,
                  },
                  {
                    key: "direction",
                    label: "구분",
                    render: (r) => (r.direction === "IN" ? "입금" : "출금"),
                  },
                  {
                    key: "amount",
                    label: "금액",
                    render: (r) => won(r.amount),
                  },
                  { key: "counterparty", label: "상대" },
                  {
                    key: "receiptNo",
                    label: "연결 문서",
                    render: (r) => r.receiptNo ?? r.paymentNo ?? "—",
                  },
                  { key: "memo", label: "메모", wrap: true },
                  {
                    key: "id",
                    label: "관리",
                    render: (r) => (
                      <button
                        type="button"
                        className="link-button"
                        disabled={pending}
                        onClick={() =>
                          void send(`/bank-transactions/${r.id}`, "DELETE")
                        }
                      >
                        삭제
                      </button>
                    ),
                  },
                ]}
                caption="계좌 입출금"
                offset={0}
                total={rows.length}
                limit={rows.length || 1}
                onPage={() => undefined}
                empty="입출금 기록이 없습니다."
              />
            </div>
            <Master
              embedded
              id="E-39"
              title="계좌"
              path="/api/v1/erp/bank-accounts"
              fields={accounts}
            />
          </section>
          {open && (
            <FormPanel
              title="입출금 기록"
              guard={guard}
              onClose={() => guard.guard(close)}
              onSubmit={(e) => void submit(e)}
              actions={
                <>
                  <button
                    type="submit"
                    disabled={pending || !form.bankAccountId}
                    aria-busy={pending}
                  >
                    기록
                  </button>
                  <button type="button" className="secondary" onClick={close}>
                    취소
                  </button>
                </>
              }
            >
              <ErrorNotice error={saveError} />
              <div className="field">
                <label htmlFor="txn-account">계좌</label>
                <select
                  id="txn-account"
                  value={form.bankAccountId || ""}
                  onChange={(e) =>
                    setForm({ ...form, bankAccountId: Number(e.target.value) })
                  }
                >
                  <option value="">계좌 선택</option>
                  {bankAccounts
                    .filter((a) => a.isActive)
                    .map((a) => (
                      <option key={a.id} value={a.id}>
                        {a.code} · {a.alias}
                      </option>
                    ))}
                </select>
              </div>
              <Field
                label="일자"
                type="date"
                value={form.txnOn}
                required
                error={errors.txnOn}
                onChange={(e) => setForm({ ...form, txnOn: e.target.value })}
              />
              <div className="field">
                <label htmlFor="txn-link">연결 문서(선택)</label>
                <select
                  id="txn-link"
                  value={form.link}
                  onChange={(e) => setForm({ ...form, link: e.target.value })}
                >
                  <option value="">연결 없음(직접 입력)</option>
                  {confirmed.map((m) => (
                    <option
                      key={`${m.kind}:${m.id}`}
                      value={`${m.kind}:${m.id}`}
                    >
                      {m.receiptNo ?? m.paymentNo} · {won(m.amount)}
                    </option>
                  ))}
                </select>
              </div>
              {!form.link && (
                <>
                  <div className="field">
                    <label htmlFor="txn-direction">구분</label>
                    <select
                      id="txn-direction"
                      value={form.direction}
                      onChange={(e) =>
                        setForm({ ...form, direction: e.target.value })
                      }
                    >
                      <option value="IN">입금</option>
                      <option value="OUT">출금</option>
                    </select>
                  </div>
                  <Field
                    label="금액"
                    value={form.amount}
                    required
                    error={errors.amount}
                    onChange={(e) =>
                      setForm({ ...form, amount: e.target.value })
                    }
                  />
                </>
              )}
              <Field
                label="상대"
                value={form.counterparty}
                maxLength={200}
                onChange={(e) =>
                  setForm({ ...form, counterparty: e.target.value })
                }
              />
              <Field
                label="메모"
                value={form.memo}
                maxLength={300}
                onChange={(e) => setForm({ ...form, memo: e.target.value })}
              />
              {form.link && (
                <p className="muted">
                  연결한 문서의 방향과 금액을 그대로 씁니다.
                </p>
              )}
            </FormPanel>
          )}
        </div>
      )}
    </div>
  );
}
