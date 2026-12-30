// CR-04 영업 기회 — 기회·관심 품목·견적 요청·단계 이력 (DSN-25 F11·F13~F15·Q2·Q3).
// **단계를 옮기면 확률이 그 단계의 기본값으로 돌아간다.** 조정은 그 뒤에 한다.
// 수주는 ERP 수주 번호가 있어야 성립하고(1f에서 ERP 수주를 읽어 고른다), 실주는 사유가 필요하다.
// 견적 요청은 견적 단계에서만, 기회당 열린 것 하나이며 품목은 그때의 스냅샷이다.
import { useState, type FormEvent } from "react";
import {
  Badge,
  DataTable,
  DetailPanel,
  EmptyState,
  ErrorNotice,
  Field,
  FormPanel,
  Loading,
  PageTitle,
  useDiscardGuard,
  type Column,
} from "../shared/components";
import { RefSelect } from "../shared/master";
import {
  LOST_LABEL,
  OPEN_STAGES,
  MODULE_OFF,
  STAGE_LABEL,
  STAGE_PROBABILITY,
  STAGE_TONE,
  fieldErrors,
  moduleOff,
  useLists,
  useSend,
  won,
  type Account,
  type LostReason,
  type Opportunity,
  type OpportunityDetail,
  type OpportunityItem,
  type QuoteRequest,
  type SalesRep,
  type Stage,
} from "./common";

const BLANK = {
  accountId: null as number | null,
  title: "",
  repId: null as number | null,
  amount: "",
  expectedCloseOn: "",
};
const BLANK_ITEM = { itemCode: "", itemName: "", qty: "", targetPrice: "" };

export function Opportunities() {
  const [selected, setSelected] = useState<string>();
  const [panelOpen, setPanelOpen] = useState(false);
  const [create, setCreate] = useState(BLANK);
  const [item, setItem] = useState(BLANK_ITEM);
  const [closing, setClosing] = useState<"WON" | "LOST">();
  const [orderNo, setOrderNo] = useState("");
  const [lost, setLost] = useState<LostReason>("PRICE");
  const [competitor, setCompetitor] = useState("");

  const { data, error, reload } = useLists<
    [Opportunity[], Account[], SalesRep[]]
  >(["/opportunities", "/accounts?limit=200", "/sales-reps?limit=200"]);
  const detail = useLists<[OpportunityDetail]>(
    selected ? [`/opportunities/${selected}`] : [],
  );
  const {
    send,
    pending,
    error: saveError,
    setError,
  } = useSend(() => {
    reload();
    detail.reload();
  });

  const [rows, accounts, reps] = data ?? [[], [], []];
  const opp = selected ? detail.data?.[0] : undefined;
  const errors = fieldErrors(saveError);
  const open = !!opp && OPEN_STAGES.includes(opp.stage);
  const dirty = panelOpen && (create.title !== "" || create.amount !== "");
  const guard = useDiscardGuard(dirty);

  if (moduleOff(error))
    return (
      <EmptyState reason={MODULE_OFF} to="/workspace" action="내 공간으로" />
    );

  function close() {
    setPanelOpen(false);
    setCreate(BLANK);
    setError(undefined);
  }

  function reset() {
    setClosing(undefined);
    setOrderNo("");
    setCompetitor("");
  }

  async function submit(event: FormEvent) {
    event.preventDefault();
    if (pending) return;
    const made = await send<Opportunity>("/opportunities", "POST", {
      accountId: create.accountId,
      title: create.title.trim(),
      repId: create.repId,
      amount: create.amount.trim(),
      expectedCloseOn: create.expectedCloseOn,
    });
    if (made) {
      close();
      setSelected(made.oppNo);
    }
  }

  async function move(to: Stage) {
    if (!opp || pending) return;
    const body: Record<string, unknown> = { to };
    if (to === "WON") body.erpOrderNo = orderNo.trim();
    if (to === "LOST") {
      body.lostReason = lost;
      body.competitor = competitor.trim() || null;
    }
    const done = await send(`/opportunities/${opp.oppNo}/move`, "POST", body);
    if (done) reset();
  }

  const columns: Column<Opportunity>[] = [
    { key: "oppNo", label: "번호" },
    { key: "title", label: "제목" },
    {
      key: "accountCode",
      label: "고객사",
      render: (r) => `${r.accountCode} ${r.accountName}`,
    },
    { key: "repName", label: "담당" },
    { key: "amount", label: "금액", render: (r) => won(r.amount) },
    { key: "expectedCloseOn", label: "예상 마감" },
    {
      key: "stage",
      label: "단계",
      render: (r) => (
        <Badge tone={STAGE_TONE[r.stage]}>
          {STAGE_LABEL[r.stage]} {r.probability}%
        </Badge>
      ),
    },
    {
      key: "openRequestNo",
      label: "견적 요청",
      render: (r) => r.openRequestNo ?? "—",
    },
    {
      key: "id",
      label: "관리",
      render: (r) => (
        <button
          type="button"
          className="link-button"
          aria-pressed={r.oppNo === selected}
          onClick={() => {
            setSelected(r.oppNo === selected ? undefined : r.oppNo);
            reset();
            setError(undefined);
          }}
        >
          품목·단계
        </button>
      ),
    },
  ];
  const itemColumns: Column<OpportunityItem>[] = [
    { key: "lineNo", label: "행" },
    { key: "itemCode", label: "품목 코드" },
    { key: "itemName", label: "품명" },
    { key: "qty", label: "수량", render: (r) => Number(r.qty).toString() },
    {
      key: "targetPrice",
      label: "희망가",
      render: (r) => won(r.targetPrice),
    },
    {
      key: "id",
      label: "",
      render: (r) =>
        open ? (
          <button
            type="button"
            className="link-button"
            disabled={pending}
            onClick={() => void send(`/opportunity-items/${r.id}`, "DELETE")}
          >
            빼기
          </button>
        ) : (
          "—"
        ),
    },
  ];
  const requestColumns: Column<QuoteRequest>[] = [
    { key: "requestNo", label: "요청 번호" },
    { key: "lineCount", label: "품목" },
    {
      key: "status",
      label: "상태",
      render: (r) => (
        <Badge tone={r.status === "OPEN" ? "warning" : "issue"}>
          {r.status === "OPEN" ? "열림" : "취소"}
        </Badge>
      ),
    },
    {
      key: "id",
      label: "",
      render: (r) =>
        r.status === "OPEN" ? (
          <button
            type="button"
            className="link-button"
            disabled={pending}
            onClick={() => void send(`/quote-requests/${r.id}/cancel`, "POST")}
          >
            취소
          </button>
        ) : (
          "—"
        ),
    },
  ];

  return (
    <div className="page-fill">
      <PageTitle
        id="CR-04"
        title="영업 기회"
        subtitle="단계를 옮기며 관심 품목과 견적 요청을 쌓습니다"
        help="crm/cr-04"
        actions={
          <button
            type="button"
            aria-pressed={panelOpen}
            onClick={() =>
              guard.guard(() => (panelOpen ? close() : setPanelOpen(true)))
            }
          >
            기회 등록
          </button>
        }
      />
      <p className="muted">
        <strong>단계를 옮기면 확률이 그 단계 기본값으로 돌아갑니다</strong>(발굴
        10 · 자격 20 · 제안 40 · 견적 60 · 협상 80). 조정은 그 뒤에 하세요.
        수주는 <strong>ERP 수주 번호</strong>가 있어야 하고, 실주는 사유가
        필요합니다. 견적 요청은 견적 단계에서만 하며 품목은 그때의 스냅샷으로
        굳습니다.
      </p>
      <ErrorNotice error={Object.keys(errors).length ? undefined : saveError} />
      <ErrorNotice error={error} retry={reload} />
      {!data ? (
        !error && <Loading />
      ) : (
        <div className="split-view fill">
          <section className="fill">
            <div className="section-block">
              <DataTable
                rows={rows}
                columns={columns}
                caption="영업 기회"
                offset={0}
                total={rows.length}
                limit={rows.length || 1}
                onPage={() => undefined}
                empty={
                  <EmptyState
                    reason="영업 기회가 없습니다. 고객사를 먼저 등록하세요."
                    action="기회 등록"
                    onAction={() => guard.guard(() => setPanelOpen(true))}
                  />
                }
              />
            </div>
          </section>

          {opp && (
            <DetailPanel
              wide
              title={`${opp.oppNo} ${opp.title}`}
              onClose={() => setSelected(undefined)}
              actions={
                open ? (
                  <>
                    <button
                      type="button"
                      disabled={pending}
                      onClick={() => {
                        setClosing(closing === "WON" ? undefined : "WON");
                      }}
                    >
                      수주
                    </button>
                    <button
                      type="button"
                      className="secondary"
                      disabled={pending}
                      onClick={() => {
                        setClosing(closing === "LOST" ? undefined : "LOST");
                      }}
                    >
                      실주
                    </button>
                  </>
                ) : undefined
              }
            >
              <p className="muted">
                <Badge tone={STAGE_TONE[opp.stage]}>
                  {STAGE_LABEL[opp.stage]} {opp.probability}%
                </Badge>{" "}
                {opp.accountCode} {opp.accountName} · {opp.repName} ·{" "}
                {won(opp.amount)} · 예상 마감 {opp.expectedCloseOn}
                {opp.erpOrderNo && ` · ERP 수주 ${opp.erpOrderNo}`}
                {opp.lostReason && ` · 실주 사유 ${LOST_LABEL[opp.lostReason]}`}
                {opp.competitor && ` (${opp.competitor})`}
              </p>

              {open && (
                <div className="filter-bar">
                  <div className="field">
                    <label htmlFor="opp-stage">단계</label>
                    <select
                      id="opp-stage"
                      value={opp.stage}
                      disabled={pending}
                      onChange={(e) => void move(e.target.value as Stage)}
                    >
                      {OPEN_STAGES.map((stage) => (
                        <option key={stage} value={stage}>
                          {STAGE_LABEL[stage]} ({STAGE_PROBABILITY[stage]}%)
                        </option>
                      ))}
                    </select>
                    <small>옮기면 확률이 기본값으로 돌아갑니다.</small>
                  </div>
                </div>
              )}

              {closing === "WON" && (
                <form
                  className="inline-form"
                  onSubmit={(event) => {
                    event.preventDefault();
                    void move("WON");
                  }}
                >
                  <Field
                    label="ERP 수주 번호"
                    value={orderNo}
                    required
                    maxLength={40}
                    error={errors.erpOrderNo}
                    onChange={(e) => setOrderNo(e.target.value)}
                  />
                  <button type="submit" disabled={pending || !orderNo.trim()}>
                    수주 확정
                  </button>
                </form>
              )}
              {closing === "LOST" && (
                <form
                  className="inline-form"
                  onSubmit={(event) => {
                    event.preventDefault();
                    void move("LOST");
                  }}
                >
                  <div className="field">
                    <label htmlFor="opp-lost">실주 사유</label>
                    <select
                      id="opp-lost"
                      value={lost}
                      onChange={(e) => setLost(e.target.value as LostReason)}
                    >
                      {Object.entries(LOST_LABEL).map(([value, label]) => (
                        <option key={value} value={value}>
                          {label}
                        </option>
                      ))}
                    </select>
                  </div>
                  <Field
                    label="경쟁사(선택)"
                    value={competitor}
                    maxLength={100}
                    error={errors.competitor}
                    onChange={(e) => setCompetitor(e.target.value)}
                  />
                  <button type="submit" disabled={pending}>
                    실주 확정
                  </button>
                </form>
              )}

              <section className="section-block" aria-label="관심 품목">
                <div className="section-heading">
                  <h2>관심 품목 {opp.items.length}</h2>
                </div>
                <DataTable
                  rows={opp.items}
                  columns={itemColumns}
                  caption={`${opp.oppNo} 관심 품목`}
                  offset={0}
                  total={opp.items.length}
                  limit={opp.items.length || 1}
                  onPage={() => undefined}
                  empty={<p className="muted">품목이 없습니다.</p>}
                />
                {open && (
                  <form
                    className="inline-form"
                    onSubmit={(event) => {
                      event.preventDefault();
                      if (!item.itemCode.trim() || !item.qty.trim()) return;
                      void send(`/opportunities/${opp.oppNo}/items`, "POST", {
                        itemCode: item.itemCode.trim().toUpperCase(),
                        itemName: item.itemName.trim() || item.itemCode.trim(),
                        qty: item.qty.trim(),
                        targetPrice: item.targetPrice.trim() || null,
                      }).then((done) => done && setItem(BLANK_ITEM));
                    }}
                  >
                    <Field
                      label="품목 코드"
                      value={item.itemCode}
                      required
                      maxLength={40}
                      error={errors.itemCode}
                      onChange={(e) =>
                        setItem({
                          ...item,
                          itemCode: e.target.value.toUpperCase(),
                        })
                      }
                    />
                    <Field
                      label="품명"
                      value={item.itemName}
                      maxLength={200}
                      error={errors.itemName}
                      onChange={(e) =>
                        setItem({ ...item, itemName: e.target.value })
                      }
                    />
                    <Field
                      label="수량"
                      value={item.qty}
                      required
                      inputMode="decimal"
                      error={errors.qty}
                      onChange={(e) =>
                        setItem({ ...item, qty: e.target.value })
                      }
                    />
                    <Field
                      label="희망가"
                      value={item.targetPrice}
                      inputMode="decimal"
                      error={errors.targetPrice}
                      onChange={(e) =>
                        setItem({ ...item, targetPrice: e.target.value })
                      }
                    />
                    <button
                      type="submit"
                      disabled={pending || !item.itemCode.trim()}
                    >
                      품목 넣기
                    </button>
                  </form>
                )}
              </section>

              <section className="section-block" aria-label="견적 요청">
                <div className="section-heading">
                  <h2>견적 요청 {opp.requests.length}</h2>
                  {opp.stage === "QUOTE" && !opp.openRequestNo && (
                    <button
                      type="button"
                      disabled={pending || !opp.items.length}
                      onClick={() =>
                        void send(
                          `/opportunities/${opp.oppNo}/quote-requests`,
                          "POST",
                          {},
                        )
                      }
                    >
                      견적 요청
                    </button>
                  )}
                </div>
                <p className="muted">
                  견적 단계에서만 요청합니다. 요청하면 그때의 품목이{" "}
                  <strong>스냅샷으로 굳어</strong> ERP가 가져갑니다 — 뒤에 기회
                  품목을 고쳐도 나간 요청은 움직이지 않습니다.
                </p>
                <DataTable
                  rows={opp.requests}
                  columns={requestColumns}
                  caption={`${opp.oppNo} 견적 요청`}
                  offset={0}
                  total={opp.requests.length}
                  limit={opp.requests.length || 1}
                  onPage={() => undefined}
                  empty={<p className="muted">요청이 없습니다.</p>}
                />
              </section>

              <section className="section-block" aria-label="단계 이력">
                <div className="section-heading">
                  <h2>단계 이력</h2>
                </div>
                <ul>
                  {opp.history.map((row) => (
                    <li key={row.id}>
                      {row.fromStage
                        ? `${STAGE_LABEL[row.fromStage]} → ${STAGE_LABEL[row.toStage]}`
                        : `시작 → ${STAGE_LABEL[row.toStage]}`}{" "}
                      · {row.changedAt.slice(0, 10)}
                    </li>
                  ))}
                </ul>
              </section>
            </DetailPanel>
          )}

          {panelOpen && (
            <FormPanel
              title="기회 등록"
              guard={guard}
              onClose={() => guard.guard(close)}
              onSubmit={(e) => void submit(e)}
              actions={
                <>
                  <button type="submit" disabled={pending} aria-busy={pending}>
                    등록
                  </button>
                  <button
                    type="button"
                    className="secondary"
                    onClick={() => guard.guard(close)}
                  >
                    취소
                  </button>
                </>
              }
            >
              <RefSelect
                label="고객사"
                value={create.accountId}
                rows={accounts}
                blank="고르세요"
                error={errors.accountId}
                onChange={(accountId) => setCreate({ ...create, accountId })}
              />
              <Field
                label="제목"
                value={create.title}
                required
                maxLength={200}
                error={errors.title}
                onChange={(e) =>
                  setCreate({ ...create, title: e.target.value })
                }
              />
              <RefSelect
                label="영업 담당자"
                value={create.repId}
                rows={reps}
                blank="고르세요"
                error={errors.repId}
                onChange={(repId) => setCreate({ ...create, repId })}
              />
              <Field
                label="예상 금액"
                value={create.amount}
                required
                inputMode="decimal"
                error={errors.amount}
                onChange={(e) =>
                  setCreate({ ...create, amount: e.target.value })
                }
              />
              <Field
                label="예상 마감일"
                type="date"
                value={create.expectedCloseOn}
                required
                error={errors.expectedCloseOn}
                onChange={(e) =>
                  setCreate({ ...create, expectedCloseOn: e.target.value })
                }
              />
            </FormPanel>
          )}
        </div>
      )}
    </div>
  );
}
