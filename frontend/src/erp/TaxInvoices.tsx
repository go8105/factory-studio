// E-36 세금계산서 진행(매출·매입) (DSN-11 F61·F62, Q6). E-08을 흡수했다.
// 국세청에 보내지 않는다 — 전송과 조회는 흉내다. 다만 결과는 가진 데이터에서 나온다.
import { useState, type FormEvent } from "react";
import {
  Badge,
  DataTable,
  EmptyState,
  ErrorNotice,
  Field,
  FormPanel,
  Loading,
  PageTitle,
  type Column,
  useDiscardGuard,
} from "../shared/components";
import {
  fieldErrors,
  labels,
  ModuleOff,
  moduleOff,
  PARTNERS,
  today,
  useLists,
  useSend,
  won,
  type Partner,
} from "./common";
import { INVOICE, type Sale } from "./SalesRecords";

type Invoice = {
  id: number;
  salesRecordId: number;
  partnerId: number;
  status: keyof typeof INVOICE;
  approvalNo: string | null;
  issuedOn: string | null;
  totalAmount: string;
  recognizedAt: string;
  shipmentNo: string;
  businessNo: string | null;
  transmitMessage: string | null;
  cancelledAt: string | null;
};
type Received = {
  id: number;
  purchaseInvoiceId: number;
  partnerId: number;
  approvalNo: string;
  issuedOn: string;
  supplyAmount: string;
  taxAmount: string;
  totalAmount: string;
  status: "received" | "verified" | "mismatch" | "cancelled";
  invoiceNo: string;
  invoiceSupply: string;
  invoiceTax: string;
  partnerCode: string;
  partnerName: string;
};
type PurchaseInvoice = {
  id: number;
  invoiceNo: string;
  partnerId: number;
  status: string;
  supplyAmount: string;
  taxAmount: string;
  invoiceDate: string;
};
const RECEIVED: Record<string, string> = {
  received: "수취",
  verified: "조회 확인",
  mismatch: "불일치",
  cancelled: "취소",
};
// 진행 중(노랑)·끝남(회색)·문제(빨강)를 배지 색으로 가른다.
const TONE: Record<string, "normal" | "warning" | "issue"> = {
  pending: "warning",
  issued: "warning",
  transmitting: "warning",
  transmitted: "normal",
  failed: "issue",
  cancelled: "normal",
  received: "warning",
  verified: "normal",
  mismatch: "issue",
};

type PanelState =
  | { type: "create" }
  | { type: "issue"; invoice: Invoice }
  | { type: "receive" }
  | null;

export function TaxInvoices() {
  const [tab, setTab] = useState<"sales" | "purchase">("sales");
  const { data, error, reload } = useLists<
    [Invoice[], Sale[], Partner[], Received[], PurchaseInvoice[]]
  >([
    "/tax-invoices",
    "/sales-records",
    PARTNERS,
    "/purchase-tax-invoices",
    "/purchase-invoices",
  ]);
  const { send, pending, error: saveError, setError } = useSend(reload);
  const [panel, setPanel] = useState<PanelState>(null);
  const [saleId, setSaleId] = useState(0);
  const [issue, setIssue] = useState({ approvalNo: "", issuedOn: today() });
  const [receipt, setReceipt] = useState({
    purchaseInvoiceId: 0,
    approvalNo: "",
    issuedOn: today(),
    supplyAmount: "",
    taxAmount: "",
  });

  const [invoices, sales, partners, received, purchaseInvoices] = data ?? [
    undefined,
    [],
    [],
    [],
    [],
  ];
  const name = labels(partners, []);
  const errors = fieldErrors(saveError);
  // 발급 대상: 취소 안 된, 계산서 없는 매출. 0원 매출은 발급하지 않는다(E-G07).
  const eligible = sales.filter(
    (s) => !s.cancelledAt && !s.taxInvoiceId && Number(s.totalAmount) > 0,
  );
  // 수취 대상: 확정한 매입 전표 중 아직 세금계산서가 없는 것(전표 1건당 1건).
  const taken = new Set(received.map((r) => r.purchaseInvoiceId));
  const receivable = purchaseInvoices.filter(
    (p) => p.status === "confirmed" && !taken.has(p.id),
  );

  const dirty =
    panel?.type === "create"
      ? saleId !== 0
      : panel?.type === "issue"
        ? issue.approvalNo !== "" || issue.issuedOn !== today()
        : panel?.type === "receive"
          ? receipt.purchaseInvoiceId !== 0 || receipt.approvalNo !== ""
          : false;
  const guard = useDiscardGuard(dirty);

  if (moduleOff(error)) return <ModuleOff />;

  function closePanel() {
    setPanel(null);
    setSaleId(0);
    setIssue({ approvalNo: "", issuedOn: today() });
    setReceipt({
      purchaseInvoiceId: 0,
      approvalNo: "",
      issuedOn: today(),
      supplyAmount: "",
      taxAmount: "",
    });
    setError(undefined);
  }

  async function create(event: FormEvent) {
    event.preventDefault();
    if (pending || !saleId) return;
    if (await send<Invoice>("/tax-invoices", "POST", { salesRecordId: saleId }))
      closePanel();
  }

  async function submitIssue(event: FormEvent) {
    event.preventDefault();
    if (panel?.type !== "issue" || pending) return;
    const saved = await send(
      `/tax-invoices/${panel.invoice.id}/issue`,
      "POST",
      {
        approvalNo: issue.approvalNo.trim(),
        issuedOn: issue.issuedOn,
      },
    );
    if (saved) closePanel();
  }

  async function submitReceive(event: FormEvent) {
    event.preventDefault();
    if (pending || !receipt.purchaseInvoiceId) return;
    const saved = await send("/purchase-tax-invoices", "POST", {
      purchaseInvoiceId: receipt.purchaseInvoiceId,
      approvalNo: receipt.approvalNo.trim(),
      issuedOn: receipt.issuedOn,
      supplyAmount: receipt.supplyAmount,
      taxAmount: receipt.taxAmount,
    });
    if (saved) closePanel();
  }

  function pickInvoice(id: number) {
    const found = purchaseInvoices.find((p) => p.id === id);
    setReceipt({
      ...receipt,
      purchaseInvoiceId: id,
      // 전표 금액을 먼저 채워 둔다. 공급자가 다르게 보냈으면 고치면 되고,
      // 그대로 두면 조회에서 '확인'이 된다.
      supplyAmount: found?.supplyAmount ?? "",
      taxAmount: found?.taxAmount ?? "",
    });
  }

  const salesColumns: Column<Invoice>[] = [
    { key: "shipmentNo", label: "매출(출하번호)" },
    {
      key: "id",
      label: "관리",
      render: (r) => (
        <span className="row-actions">
          {r.status === "pending" && (
            <button
              type="button"
              className="link-button"
              disabled={pending}
              onClick={() =>
                guard.guard(() => {
                  setPanel({ type: "issue", invoice: r });
                  setIssue({ approvalNo: "", issuedOn: today() });
                  setError(undefined);
                })
              }
            >
              발급
            </button>
          )}
          {["issued", "failed"].includes(r.status) && (
            <button
              type="button"
              className="link-button"
              disabled={pending}
              onClick={() =>
                void send(`/tax-invoices/${r.id}/transmit`, "POST")
              }
            >
              {r.status === "failed" ? "재전송" : "전송"}
            </button>
          )}
          {r.status === "transmitting" && (
            <button
              type="button"
              className="link-button"
              disabled={pending}
              onClick={() => void send(`/tax-invoices/${r.id}/poll`, "POST")}
            >
              결과 받기
            </button>
          )}
          {!["pending", "cancelled"].includes(r.status) && (
            <button
              type="button"
              className="link-button"
              disabled={pending}
              onClick={() =>
                void send(`/tax-invoices/${r.id}/cancel`, "POST", {
                  reason: "발급 취소(합성)",
                })
              }
            >
              취소
            </button>
          )}
        </span>
      ),
    },
    {
      key: "partnerId",
      label: "거래처",
      render: (r) => name.partner(r.partnerId),
    },
    {
      key: "businessNo",
      label: "사업자등록번호",
      render: (r) =>
        r.businessNo ?? <Badge tone="issue">없음 · E-15에서 채우세요</Badge>,
    },
    { key: "totalAmount", label: "합계", render: (r) => won(r.totalAmount) },
    {
      key: "status",
      label: "진행",
      render: (r) => <Badge tone={TONE[r.status]}>{INVOICE[r.status]}</Badge>,
    },
    {
      key: "approvalNo",
      label: "승인번호",
      render: (r) => r.approvalNo ?? "—",
    },
    {
      key: "transmitMessage",
      label: "사유",
      wrap: true,
      render: (r) => r.transmitMessage ?? "—",
    },
  ];

  const purchaseColumns: Column<Received>[] = [
    { key: "invoiceNo", label: "매입 전표" },
    {
      key: "id",
      label: "관리",
      render: (r) =>
        r.status === "received" ? (
          <span className="row-actions">
            <button
              type="button"
              className="link-button"
              disabled={pending}
              onClick={() =>
                void send(`/purchase-tax-invoices/${r.id}/verify`, "POST")
              }
            >
              국세청 조회
            </button>
            <button
              type="button"
              className="link-button"
              disabled={pending}
              onClick={() =>
                void send(`/purchase-tax-invoices/${r.id}/cancel`, "POST")
              }
            >
              취소
            </button>
          </span>
        ) : (
          "—"
        ),
    },
    {
      key: "partnerCode",
      label: "거래처",
      render: (r) => `${r.partnerCode} ${r.partnerName}`,
    },
    { key: "approvalNo", label: "승인번호" },
    { key: "issuedOn", label: "발급일" },
    {
      key: "supplyAmount",
      label: "공급가액",
      render: (r) => won(r.supplyAmount),
    },
    {
      key: "taxAmount",
      label: "세액",
      render: (r) => won(r.taxAmount),
    },
    {
      key: "status",
      label: "조회",
      render: (r) => <Badge tone={TONE[r.status]}>{RECEIVED[r.status]}</Badge>,
    },
    {
      key: "invoiceTax",
      label: "전표와 차이",
      wrap: true,
      render: (r) => {
        const gap =
          Number(r.supplyAmount) -
          Number(r.invoiceSupply) +
          (Number(r.taxAmount) - Number(r.invoiceTax));
        return gap === 0 ? "없음" : won(String(gap));
      },
    },
  ];

  return (
    <div className="page-fill">
      <PageTitle
        id="E-36"
        title="세금계산서 진행"
        subtitle="매출은 발급하고 전송하며, 매입은 수취하고 조회합니다"
        help="erp/e-36"
        actions={
          <button
            type="button"
            aria-pressed={
              panel?.type === (tab === "sales" ? "create" : "receive")
            }
            onClick={() =>
              guard.guard(() =>
                panel
                  ? closePanel()
                  : setPanel({ type: tab === "sales" ? "create" : "receive" }),
              )
            }
          >
            {tab === "sales" ? "계산서 만들기" : "수취 기록"}
          </button>
        }
      />
      <p className="muted" role="note">
        <strong>국세청에 보내지 않습니다.</strong> 전송과 조회는 흉내지만 결과는
        가진 데이터에서 나옵니다 — 거래처 사업자등록번호가 없으면 전송이
        실패하고, 수취 금액이 매입 전표와 다르면 불일치가 됩니다. 불일치도
        부가세 신고(E-37)에는 그대로 들어갑니다.
      </p>
      <ErrorNotice error={Object.keys(errors).length ? undefined : saveError} />
      <ErrorNotice error={error} retry={reload} />
      {!invoices ? (
        !error && <Loading />
      ) : (
        <div className="split-view fill">
          <section className="fill">
            <div className="section-block">
              {tab === "sales" ? (
                <DataTable
                  rows={invoices}
                  columns={salesColumns}
                  leading={<Tabs tab={tab} set={setTab} />}
                  caption="매출 세금계산서"
                  offset={0}
                  total={invoices.length}
                  limit={invoices.length || 1}
                  onPage={() => undefined}
                  empty={
                    <EmptyState
                      reason="세금계산서가 없습니다. 패널을 열어 매출을 골라 만드세요."
                      action="계산서 만들기"
                      onAction={() =>
                        guard.guard(() => setPanel({ type: "create" }))
                      }
                    />
                  }
                />
              ) : (
                <DataTable
                  rows={received}
                  columns={purchaseColumns}
                  leading={<Tabs tab={tab} set={setTab} />}
                  caption="매입 세금계산서"
                  offset={0}
                  total={received.length}
                  limit={received.length || 1}
                  onPage={() => undefined}
                  empty={
                    <EmptyState
                      reason="수취한 세금계산서가 없습니다. 확정한 매입 전표를 골라 기록하세요."
                      action="수취 기록"
                      onAction={() =>
                        guard.guard(() => setPanel({ type: "receive" }))
                      }
                    />
                  }
                />
              )}
            </div>
          </section>

          {panel?.type === "create" && (
            <FormPanel
              title="새 세금계산서"
              guard={guard}
              onClose={() => guard.guard(closePanel)}
              onSubmit={(e) => void create(e)}
              actions={
                <>
                  <button
                    type="submit"
                    disabled={pending || !saleId}
                    aria-busy={pending}
                  >
                    발급대기로 만들기
                  </button>
                  <button
                    type="button"
                    className="secondary"
                    onClick={() => guard.guard(closePanel)}
                  >
                    취소
                  </button>
                </>
              }
            >
              <ErrorNotice error={saveError} />
              <div className="field">
                <label htmlFor="tax-invoice-sale">매출</label>
                <select
                  id="tax-invoice-sale"
                  value={saleId || ""}
                  onChange={(e) => setSaleId(Number(e.target.value))}
                >
                  <option value="">매출 선택</option>
                  {eligible.map((s) => (
                    <option key={s.id} value={s.id}>
                      {s.shipmentNo} · {name.partner(s.partnerId)} ·{" "}
                      {won(s.totalAmount)}
                    </option>
                  ))}
                </select>
              </div>
              <p className="muted">
                취소되지 않았고 계산서가 없는 매출만 고를 수 있습니다.
              </p>
            </FormPanel>
          )}

          {panel?.type === "issue" && (
            <FormPanel
              title={`${panel.invoice.shipmentNo} 발급`}
              guard={guard}
              onClose={() => guard.guard(closePanel)}
              onSubmit={(e) => void submitIssue(e)}
              actions={
                <>
                  <button type="submit" disabled={pending} aria-busy={pending}>
                    발급완료로 기록
                  </button>
                  <button
                    type="button"
                    className="secondary"
                    onClick={() => guard.guard(closePanel)}
                  >
                    취소
                  </button>
                </>
              }
            >
              <ErrorNotice error={saveError} />
              <Field
                label="승인번호"
                value={issue.approvalNo}
                required
                maxLength={60}
                error={errors.approvalNo}
                onChange={(e) =>
                  setIssue({ ...issue, approvalNo: e.target.value })
                }
              />
              <Field
                label="발급일"
                type="date"
                value={issue.issuedOn}
                required
                error={errors.issuedOn}
                onChange={(e) =>
                  setIssue({ ...issue, issuedOn: e.target.value })
                }
              />
            </FormPanel>
          )}

          {panel?.type === "receive" && (
            <FormPanel
              title="매입 세금계산서 수취"
              guard={guard}
              onClose={() => guard.guard(closePanel)}
              onSubmit={(e) => void submitReceive(e)}
              actions={
                <>
                  <button
                    type="submit"
                    disabled={pending || !receipt.purchaseInvoiceId}
                    aria-busy={pending}
                  >
                    수취 기록
                  </button>
                  <button
                    type="button"
                    className="secondary"
                    onClick={() => guard.guard(closePanel)}
                  >
                    취소
                  </button>
                </>
              }
            >
              <ErrorNotice error={saveError} />
              <div className="field">
                <label htmlFor="received-invoice">매입 전표</label>
                <select
                  id="received-invoice"
                  value={receipt.purchaseInvoiceId || ""}
                  onChange={(e) => pickInvoice(Number(e.target.value))}
                >
                  <option value="">전표 선택</option>
                  {receivable.map((p) => (
                    <option key={p.id} value={p.id}>
                      {p.invoiceNo} · {name.partner(p.partnerId)} ·{" "}
                      {won(p.supplyAmount)}
                    </option>
                  ))}
                </select>
              </div>
              <Field
                label="승인번호"
                value={receipt.approvalNo}
                required
                maxLength={60}
                error={errors.approvalNo}
                onChange={(e) =>
                  setReceipt({ ...receipt, approvalNo: e.target.value })
                }
              />
              <Field
                label="발급일"
                type="date"
                value={receipt.issuedOn}
                required
                error={errors.issuedOn}
                onChange={(e) =>
                  setReceipt({ ...receipt, issuedOn: e.target.value })
                }
              />
              <Field
                label="공급가액"
                value={receipt.supplyAmount}
                required
                error={errors.supplyAmount}
                onChange={(e) =>
                  setReceipt({ ...receipt, supplyAmount: e.target.value })
                }
              />
              <Field
                label="세액"
                value={receipt.taxAmount}
                required
                error={errors.taxAmount}
                onChange={(e) =>
                  setReceipt({ ...receipt, taxAmount: e.target.value })
                }
              />
              <p className="muted">
                전표 금액을 미리 채웠습니다. 공급자가 다르게 보냈으면 받은
                금액을 그대로 적으세요 — 조회에서 불일치로 드러납니다.
              </p>
            </FormPanel>
          )}
        </div>
      )}
    </div>
  );
}

function Tabs({
  tab,
  set,
}: {
  tab: "sales" | "purchase";
  set: (next: "sales" | "purchase") => void;
}) {
  return (
    <span className="row-actions">
      <button
        type="button"
        className="link-button"
        aria-pressed={tab === "sales"}
        onClick={() => set("sales")}
      >
        매출
      </button>
      <button
        type="button"
        className="link-button"
        aria-pressed={tab === "purchase"}
        onClick={() => set("purchase")}
      >
        매입
      </button>
    </span>
  );
}
