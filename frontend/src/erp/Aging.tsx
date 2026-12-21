// E-38 채권·채무 조정·연령 분석 (DSN-11 F75·F76). 연령 분석은 조회 계산이다.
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
import {
  fieldErrors,
  ModuleOff,
  moduleOff,
  today,
  useLists,
  useSend,
  won,
} from "./common";

type Bucket = { key: string; label: string };
type Row = {
  partnerId: number;
  partnerCode: string;
  partnerName: string;
  total: string;
  [bucket: string]: string | number;
};
type Item = {
  id: number;
  partnerId: number;
  balance: string;
  dueDate: string | null;
  bucket: string;
};
type Aging = {
  asOf: string;
  buckets: Bucket[];
  partners: Row[];
  totals: Record<string, string>;
  total: string;
  items: Item[];
};
type Adjust = {
  id: number;
  partnerCode: string;
  partnerName: string;
  adjustKind: "RETURN_CREDIT" | "OFFSET" | "BAD_DEBT";
  amount: string;
  adjustedOn: string;
  offsetNo: string | null;
  reason: string | null;
};
const KIND: Record<string, string> = {
  RETURN_CREDIT: "반품 대변",
  OFFSET: "상계",
  BAD_DEBT: "대손",
};
const SIDES = [
  ["receivable", "채권"],
  ["payable", "채무"],
] as const;

export function Aging() {
  const [side, setSide] = useState<"receivable" | "payable">("receivable");
  const [asOf, setAsOf] = useState(today());
  const [panel, setPanel] = useState<"offset" | "bad-debt" | null>(null);
  const [form, setForm] = useState({
    receivableId: 0,
    payableId: 0,
    amount: "",
    reason: "",
  });
  const { data, error, reload } = useLists<[Aging, Adjust[], Aging]>([
    `/aging?side=${side}&as_of=${asOf}`,
    `/adjustments?side=${side}`,
    // 상계 짝을 고르려면 반대쪽 잔액도 있어야 한다.
    `/aging?side=${side === "receivable" ? "payable" : "receivable"}&as_of=${asOf}`,
  ]);
  const { send, pending, error: saveError, setError } = useSend(reload);
  const body = data?.[0] as unknown as Aging | undefined;
  const adjusts = data?.[1] as unknown as Adjust[] | undefined;
  const other = data?.[2] as unknown as Aging | undefined;
  const errors = fieldErrors(saveError);
  const guard = useDiscardGuard(form.receivableId !== 0 || form.amount !== "");
  if (moduleOff(error)) return <ModuleOff />;

  const partnerRows: (Row & { id: number })[] = (body?.partners ?? []).map(
    (p) => ({ ...p, id: p.partnerId }),
  );
  const receivables = (side === "receivable" ? body : other)?.items ?? [];
  const payables = (side === "receivable" ? other : body)?.items ?? [];
  // 상계는 같은 거래처의 채권·채무가 모두 있어야 한다.
  const pairs = receivables.filter((r) =>
    payables.some((p) => p.partnerId === r.partnerId),
  );

  function close() {
    setPanel(null);
    setForm({ receivableId: 0, payableId: 0, amount: "", reason: "" });
    setError(undefined);
  }

  async function submit(event: FormEvent) {
    event.preventDefault();
    if (pending) return;
    const saved =
      panel === "offset"
        ? await send("/adjustments/offset", "POST", {
            receivableId: form.receivableId,
            payableId: form.payableId,
            amount: form.amount,
            adjustedOn: asOf,
            reason: form.reason || undefined,
          })
        : await send("/adjustments/bad-debt", "POST", {
            receivableId: form.receivableId,
            amount: form.amount,
            adjustedOn: asOf,
            reason: form.reason,
          });
    if (saved) close();
  }

  return (
    <div className="page-fill">
      <PageTitle
        id="E-38"
        title="채권·채무 조정·연령 분석"
        help="erp/e-38"
        actions={
          <span className="row-actions">
            <label>
              기준일
              <input
                type="date"
                value={asOf}
                onChange={(e) => setAsOf(e.target.value)}
              />
            </label>
            <button
              type="button"
              disabled={pending || !pairs.length}
              onClick={() => {
                setPanel("offset");
                setError(undefined);
              }}
            >
              상계
            </button>
            <button
              type="button"
              disabled={pending || !receivables.length}
              onClick={() => {
                setPanel("bad-debt");
                setError(undefined);
              }}
            >
              대손
            </button>
          </span>
        }
      />
      <p className="muted" role="note">
        만기일과 기준일의 차이로 구간을 나눌 뿐{" "}
        <strong>저장하지 않습니다</strong>. 잔액은 원금 − 소명 − 조정입니다.{" "}
        <strong>만기를 모르는 것은 연체가 아니라 '미도래'</strong>입니다. 상계는
        같은 거래처의 채권과 채무를 같은 번호로 한 번에 지우고, 대손은
        채권만입니다 — 둘 다 전표가 따라옵니다.
        {!pairs.length &&
          " 지금은 채권·채무를 함께 가진 거래처가 없어 상계할 수 없습니다."}
      </p>
      <ErrorNotice error={error} retry={reload} />
      <ErrorNotice error={Object.keys(errors).length ? undefined : saveError} />
      {!body ? (
        <Loading />
      ) : (
        <div className="split-view fill">
          <section className="section-block fill">
            <DataTable
              rows={partnerRows}
              leading={
                <span className="row-actions">
                  {SIDES.map(([key, label]) => (
                    <button
                      key={key}
                      type="button"
                      className="link-button"
                      aria-pressed={side === key}
                      onClick={() => setSide(key)}
                    >
                      {label}
                    </button>
                  ))}
                </span>
              }
              columns={[
                {
                  key: "partnerCode",
                  label: "거래처",
                  render: (r) => `${r.partnerCode} ${r.partnerName}`,
                },
                ...body.buckets.map((b) => ({
                  key: b.key,
                  label: b.label,
                  render: (r: Row) =>
                    Number(r[b.key]) ? won(String(r[b.key])) : "—",
                })),
                {
                  key: "total",
                  label: "합계",
                  render: (r) => <strong>{won(r.total)}</strong>,
                },
              ]}
              caption="거래처별 연령 분석"
              offset={0}
              total={body.partners.length}
              limit={body.partners.length || 1}
              onPage={() => undefined}
              empty="남은 잔액이 없습니다."
            />
            <div className="section-heading">
              <h2>합계</h2>
              <strong>{won(body.total)}</strong>
            </div>
          </section>
          <section className="section-block fill">
            <DataTable
              rows={adjusts ?? []}
              columns={[
                { key: "adjustedOn", label: "일자" },
                {
                  key: "adjustKind",
                  label: "조정",
                  render: (r) => (
                    <Badge
                      tone={r.adjustKind === "BAD_DEBT" ? "issue" : "normal"}
                    >
                      {KIND[r.adjustKind]}
                    </Badge>
                  ),
                },
                {
                  key: "partnerCode",
                  label: "거래처",
                  render: (r) => `${r.partnerCode} ${r.partnerName}`,
                },
                { key: "amount", label: "금액", render: (r) => won(r.amount) },
                {
                  key: "offsetNo",
                  label: "상계 번호",
                  render: (r) => r.offsetNo ?? "—",
                },
                { key: "reason", label: "사유", wrap: true },
              ]}
              caption="조정 내역"
              offset={0}
              total={adjusts?.length ?? 0}
              limit={adjusts?.length || 1}
              onPage={() => undefined}
              empty="조정이 없습니다."
            />
          </section>
          {panel && (
            <FormPanel
              title={panel === "offset" ? "채권·채무 상계" : "대손 처리"}
              guard={guard}
              onClose={() => guard.guard(close)}
              onSubmit={(e) => void submit(e)}
              actions={
                <>
                  <button type="submit" disabled={pending} aria-busy={pending}>
                    저장
                  </button>
                  <button type="button" className="secondary" onClick={close}>
                    취소
                  </button>
                </>
              }
            >
              <ErrorNotice error={saveError} />
              <div className="field">
                <label htmlFor="adjust-receivable">채권</label>
                <select
                  id="adjust-receivable"
                  value={form.receivableId || ""}
                  onChange={(e) => {
                    const id = Number(e.target.value);
                    const picked = receivables.find((r) => r.id === id);
                    const match = payables.find(
                      (p) => p.partnerId === picked?.partnerId,
                    );
                    setForm({
                      ...form,
                      receivableId: id,
                      payableId: match?.id ?? 0,
                    });
                  }}
                >
                  <option value="">채권 선택</option>
                  {(panel === "offset" ? pairs : receivables).map((r) => (
                    <option key={r.id} value={r.id}>
                      #{r.id} · {won(r.balance)} · 만기 {r.dueDate ?? "없음"}
                    </option>
                  ))}
                </select>
              </div>
              {panel === "offset" && (
                <div className="field">
                  <label htmlFor="adjust-payable">채무(같은 거래처)</label>
                  <select
                    id="adjust-payable"
                    value={form.payableId || ""}
                    onChange={(e) =>
                      setForm({ ...form, payableId: Number(e.target.value) })
                    }
                  >
                    <option value="">채무 선택</option>
                    {payables
                      .filter(
                        (p) =>
                          p.partnerId ===
                          receivables.find((r) => r.id === form.receivableId)
                            ?.partnerId,
                      )
                      .map((p) => (
                        <option key={p.id} value={p.id}>
                          #{p.id} · {won(p.balance)}
                        </option>
                      ))}
                  </select>
                </div>
              )}
              <Field
                label="금액"
                value={form.amount}
                required
                error={errors.amount}
                onChange={(e) => setForm({ ...form, amount: e.target.value })}
              />
              <Field
                label="사유"
                value={form.reason}
                required={panel === "bad-debt"}
                maxLength={300}
                error={errors.reason}
                onChange={(e) => setForm({ ...form, reason: e.target.value })}
              />
              <p className="muted">기준일({asOf})로 기록합니다.</p>
            </FormPanel>
          )}
        </div>
      )}
    </div>
  );
}
