// E-40 법인카드 사용 내역 (DSN-11 F82). 카드사에서 가져오지 않는다 — 손으로 적는다.
import { useState, type FormEvent } from "react";
import {
  Badge,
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
  usedOn: string;
  merchant: string;
  supplyAmount: string;
  taxAmount: string;
  totalAmount: string;
  expenseAccountId: number | null;
  status: "draft" | "posted" | "excluded";
  cardAlias: string;
  last4: string;
  accountCode: string | null;
  accountName: string | null;
  departmentCode: string | null;
};
type Card = {
  id: number;
  code: string;
  alias: string;
  last4: string;
  isActive: boolean;
};
type Account = {
  id: number;
  accountCode: string;
  accountName: string;
  accountClass: string;
};
type Department = { id: number; code: string; name: string };
const STATUS: Record<string, string> = {
  draft: "작성 중",
  posted: "전표 반영",
  excluded: "제외",
};
const cards: InputField[] = [
  { key: "code", label: "코드", maxLength: 30 },
  { key: "alias", label: "카드 별칭", maxLength: 100 },
  // 카드번호는 뒤 4자리만 둔다.
  { key: "last4", label: "뒤 4자리", maxLength: 4 },
  {
    key: "accountId",
    label: "결제 계정",
    lookup: {
      path: "/api/v1/erp/accounts",
      code: "accountCode",
      name: "accountName",
    },
  },
  {
    key: "employeeId",
    label: "사용자",
    nullable: true,
    lookup: { path: "/api/v1/erp/employees", code: "code", name: "name" },
  },
  { key: "isActive", label: "사용", type: "checkbox" },
];

export function Cards() {
  const { data, error, reload } = useLists<
    [Txn[], Card[], Account[], Department[]]
  >([
    "/card-transactions",
    "/corporate-cards?limit=200",
    "/accounts?limit=200",
    "/departments?limit=200",
  ]);
  const { send, pending, error: saveError, setError } = useSend(reload);
  const [open, setOpen] = useState(false);
  const [form, setForm] = useState({
    corporateCardId: 0,
    usedOn: today(),
    merchant: "",
    supplyAmount: "",
    taxAmount: "",
    expenseAccountId: 0,
    departmentId: 0,
  });
  const [rows, cardList, accounts, departments] = data ?? [
    undefined,
    [],
    [],
    [],
  ];
  const errors = fieldErrors(saveError);
  const guard = useDiscardGuard(
    form.corporateCardId !== 0 || form.merchant !== "",
  );
  if (moduleOff(error)) return <ModuleOff />;
  const expenses = accounts.filter((a) =>
    ["EXPENSE", "MFG_COST"].includes(a.accountClass),
  );

  function close() {
    setOpen(false);
    setForm({ ...form, merchant: "", supplyAmount: "", taxAmount: "" });
    setError(undefined);
  }

  async function submit(event: FormEvent) {
    event.preventDefault();
    if (pending || !form.corporateCardId) return;
    const saved = await send("/card-transactions", "POST", {
      corporateCardId: form.corporateCardId,
      usedOn: form.usedOn,
      merchant: form.merchant,
      supplyAmount: form.supplyAmount || "0",
      taxAmount: form.taxAmount || "0",
      expenseAccountId: form.expenseAccountId || undefined,
      departmentId: form.departmentId || undefined,
    });
    if (saved) close();
  }

  return (
    <div className="page-fill">
      <PageTitle
        id="E-40"
        title="법인카드 사용 내역"
        help="erp/e-40"
        actions={
          <button
            type="button"
            aria-pressed={open}
            onClick={() => setOpen(!open)}
          >
            사용 기록
          </button>
        }
      />
      <p className="notice">
        <strong>카드사에서 가져오지 않습니다</strong> — 손으로 적습니다.
        카드번호는 <strong>뒤 4자리</strong>만 둡니다. 각 건은{" "}
        <strong>비용 전표로 만들거나 제외</strong>합니다. 둘 다 사람이 고릅니다
        — 카드 명세에는 업무와 무관한 것이 섞이고, 그것을 자동으로 비용으로
        올리면 장부가 거짓이 됩니다.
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
                  { key: "usedOn", label: "일자" },
                  {
                    key: "cardAlias",
                    label: "카드",
                    render: (r) => `${r.cardAlias} ••••${r.last4}`,
                  },
                  { key: "merchant", label: "가맹점" },
                  {
                    key: "totalAmount",
                    label: "합계",
                    render: (r) => won(r.totalAmount),
                  },
                  {
                    key: "accountCode",
                    label: "비용 계정",
                    // 제외한 건에는 비용 계정이 필요 없다. 고르라고 하지 않는다.
                    render: (r) =>
                      r.accountCode ? (
                        `${r.accountCode} ${r.accountName}`
                      ) : r.status === "draft" ? (
                        <Badge tone="warning">고르세요</Badge>
                      ) : (
                        "—"
                      ),
                  },
                  {
                    key: "status",
                    label: "상태",
                    render: (r) => (
                      <Badge
                        tone={r.status === "posted" ? "normal" : "warning"}
                      >
                        {STATUS[r.status]}
                      </Badge>
                    ),
                  },
                  {
                    key: "id",
                    label: "관리",
                    render: (r) =>
                      r.status === "draft" ? (
                        <span className="row-actions">
                          <button
                            type="button"
                            className="link-button"
                            disabled={pending}
                            onClick={() =>
                              void send(
                                `/card-transactions/${r.id}/post`,
                                "POST",
                              )
                            }
                          >
                            비용 전표
                          </button>
                          <button
                            type="button"
                            className="link-button"
                            disabled={pending}
                            onClick={() =>
                              void send(
                                `/card-transactions/${r.id}/exclude`,
                                "POST",
                              )
                            }
                          >
                            제외
                          </button>
                        </span>
                      ) : (
                        "—"
                      ),
                  },
                ]}
                caption="카드 사용 내역"
                offset={0}
                total={rows.length}
                limit={rows.length || 1}
                onPage={() => undefined}
                empty="사용 내역이 없습니다."
              />
            </div>
            <Master
              embedded
              id="E-40"
              title="법인카드"
              path="/api/v1/erp/corporate-cards"
              fields={cards}
            />
          </section>
          {open && (
            <FormPanel
              title="카드 사용 기록"
              guard={guard}
              onClose={() => guard.guard(close)}
              onSubmit={(e) => void submit(e)}
              actions={
                <>
                  <button
                    type="submit"
                    disabled={pending || !form.corporateCardId}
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
                <label htmlFor="card-pick">카드</label>
                <select
                  id="card-pick"
                  value={form.corporateCardId || ""}
                  onChange={(e) =>
                    setForm({
                      ...form,
                      corporateCardId: Number(e.target.value),
                    })
                  }
                >
                  <option value="">카드 선택</option>
                  {cardList
                    .filter((c) => c.isActive)
                    .map((c) => (
                      <option key={c.id} value={c.id}>
                        {c.alias} ••••{c.last4}
                      </option>
                    ))}
                </select>
              </div>
              <Field
                label="사용일"
                type="date"
                value={form.usedOn}
                required
                error={errors.usedOn}
                onChange={(e) => setForm({ ...form, usedOn: e.target.value })}
              />
              <Field
                label="가맹점"
                value={form.merchant}
                required
                maxLength={200}
                error={errors.merchant}
                onChange={(e) => setForm({ ...form, merchant: e.target.value })}
              />
              <Field
                label="공급가액"
                value={form.supplyAmount}
                required
                error={errors.supplyAmount}
                onChange={(e) =>
                  setForm({ ...form, supplyAmount: e.target.value })
                }
              />
              <Field
                label="세액"
                value={form.taxAmount}
                required
                error={errors.taxAmount}
                onChange={(e) =>
                  setForm({ ...form, taxAmount: e.target.value })
                }
              />
              <div className="field">
                <label htmlFor="card-account">
                  비용 계정(나중에 골라도 됩니다)
                </label>
                <select
                  id="card-account"
                  value={form.expenseAccountId || ""}
                  onChange={(e) =>
                    setForm({
                      ...form,
                      expenseAccountId: Number(e.target.value),
                    })
                  }
                >
                  <option value="">나중에</option>
                  {expenses.map((a) => (
                    <option key={a.id} value={a.id}>
                      {a.accountCode} {a.accountName}
                    </option>
                  ))}
                </select>
              </div>
              <div className="field">
                <label htmlFor="card-department">부서</label>
                <select
                  id="card-department"
                  value={form.departmentId || ""}
                  onChange={(e) =>
                    setForm({ ...form, departmentId: Number(e.target.value) })
                  }
                >
                  <option value="">없음</option>
                  {departments.map((d) => (
                    <option key={d.id} value={d.id}>
                      {d.code} {d.name}
                    </option>
                  ))}
                </select>
              </div>
            </FormPanel>
          )}
        </div>
      )}
    </div>
  );
}
