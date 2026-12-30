// CR-07 고객 문의 — 접수 → 답변 → 종결 (DSN-25 F31·F32·Q4).
// **품질 문의만** "QMS 클레임으로 전환"할 수 있고, **접수 상태에서만** 넘긴다 —
// 답변한 문의는 CRM이 이미 처리한 것이고 DB도 그렇게 막는다.
// 넘긴 뒤 접수·진행은 QMS가 소유한다.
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
  INQUIRY_KIND_LABEL,
  INQUIRY_LABEL,
  INQUIRY_TONE,
  MODULE_OFF,
  fieldErrors,
  moduleOff,
  useLists,
  useSend,
  type Account,
  type Inquiry,
  type InquiryKind,
} from "./common";

const BLANK = {
  accountId: null as number | null,
  kind: "DELIVERY" as InquiryKind,
  subject: "",
  content: "",
  itemCode: "",
  lotNo: "",
};

export function Inquiries() {
  const [selected, setSelected] = useState<number>();
  const [panelOpen, setPanelOpen] = useState(false);
  const [create, setCreate] = useState(BLANK);
  const [answer, setAnswer] = useState("");
  const [answering, setAnswering] = useState(false);

  const { data, error, reload } = useLists<[Inquiry[], Account[]]>([
    "/inquiries",
    "/accounts?limit=200",
  ]);
  const { send, pending, error: saveError, setError } = useSend(reload);
  const [rows, accounts] = data ?? [[], []];
  const found = rows.find((row) => row.id === selected);
  const errors = fieldErrors(saveError);
  const dirty = panelOpen && (create.subject !== "" || create.content !== "");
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

  async function submit(event: FormEvent) {
    event.preventDefault();
    if (pending) return;
    const made = await send<Inquiry>("/inquiries", "POST", {
      accountId: create.accountId,
      kind: create.kind,
      subject: create.subject.trim(),
      content: create.content.trim(),
      itemCode: create.itemCode.trim() || null,
      lotNo: create.lotNo.trim() || null,
    });
    if (made) {
      close();
      setSelected(made.id);
    }
  }

  const columns: Column<Inquiry>[] = [
    { key: "inquiryNo", label: "번호" },
    {
      key: "accountCode",
      label: "고객사",
      render: (r) => `${r.accountCode} ${r.accountName}`,
    },
    { key: "kind", label: "종류", render: (r) => INQUIRY_KIND_LABEL[r.kind] },
    { key: "subject", label: "제목" },
    { key: "lotNo", label: "LOT", render: (r) => r.lotNo ?? "—" },
    {
      key: "status",
      label: "상태",
      render: (r) => (
        <Badge tone={INQUIRY_TONE[r.status]}>{INQUIRY_LABEL[r.status]}</Badge>
      ),
    },
    {
      key: "id",
      label: "관리",
      render: (r) => (
        <button
          type="button"
          className="link-button"
          aria-pressed={r.id === selected}
          onClick={() => {
            setSelected(r.id === selected ? undefined : r.id);
            setAnswering(false);
            setAnswer("");
            setError(undefined);
          }}
        >
          진행
        </button>
      ),
    },
  ];

  return (
    <div className="page-fill">
      <PageTitle
        id="CR-07"
        title="고객 문의"
        subtitle="접수하고 답변하고 종결합니다"
        help="crm/cr-07"
        actions={
          <button
            type="button"
            aria-pressed={panelOpen}
            onClick={() =>
              guard.guard(() => (panelOpen ? close() : setPanelOpen(true)))
            }
          >
            문의 접수
          </button>
        }
      />
      <p className="muted">
        <strong>품질 문의만</strong> QMS 클레임으로 넘길 수 있고,{" "}
        <strong>접수 상태에서만</strong> 넘깁니다 — 답변한 문의는 CRM에서
        끝냅니다. 넘긴 뒤 접수와 진행은 <strong>QMS가 소유</strong>합니다.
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
                caption="고객 문의"
                offset={0}
                total={rows.length}
                limit={rows.length || 1}
                onPage={() => undefined}
                empty={
                  <EmptyState
                    reason="문의가 없습니다."
                    action="문의 접수"
                    onAction={() => guard.guard(() => setPanelOpen(true))}
                  />
                }
              />
            </div>
          </section>

          {found && (
            <DetailPanel
              title={`${found.inquiryNo} ${found.subject}`}
              onClose={() => setSelected(undefined)}
              actions={
                <>
                  {found.status === "OPEN" && (
                    <button
                      type="button"
                      disabled={pending}
                      onClick={() => setAnswering(!answering)}
                    >
                      답변
                    </button>
                  )}
                  {found.status === "OPEN" && found.kind === "QUALITY" && (
                    <button
                      type="button"
                      className="secondary"
                      disabled={pending}
                      onClick={() =>
                        void send(`/inquiries/${found.id}/transfer`, "POST")
                      }
                    >
                      QMS 클레임으로
                    </button>
                  )}
                  {found.status === "ANSWERED" && (
                    <button
                      type="button"
                      disabled={pending}
                      onClick={() =>
                        void send(`/inquiries/${found.id}/close`, "POST")
                      }
                    >
                      종결
                    </button>
                  )}
                </>
              }
            >
              <p className="muted">
                <Badge tone={INQUIRY_TONE[found.status]}>
                  {INQUIRY_LABEL[found.status]}
                </Badge>{" "}
                {INQUIRY_KIND_LABEL[found.kind]} · {found.accountCode}{" "}
                {found.accountName}
                {found.itemCode && ` · ${found.itemCode}`}
                {found.lotNo && ` · ${found.lotNo}`}
              </p>
              <p>{found.content}</p>
              {found.answer && (
                <p className="muted">
                  <strong>답변</strong> {found.answer}
                </p>
              )}
              {found.status === "TRANSFERRED" && (
                <p className="muted">
                  QMS로 넘겼습니다. 접수와 진행은 QMS 품질관리에서 봅니다.
                </p>
              )}
              {answering && found.status === "OPEN" && (
                <form
                  className="inline-form"
                  onSubmit={(event) => {
                    event.preventDefault();
                    if (pending || !answer.trim()) return;
                    void send(`/inquiries/${found.id}/answer`, "POST", {
                      answer: answer.trim(),
                    }).then((done) => {
                      if (done) {
                        setAnswering(false);
                        setAnswer("");
                      }
                    });
                  }}
                >
                  <Field
                    label="답변"
                    value={answer}
                    required
                    maxLength={2000}
                    error={errors.answer}
                    onChange={(e) => setAnswer(e.target.value)}
                  />
                  <button type="submit" disabled={pending || !answer.trim()}>
                    답변 저장
                  </button>
                </form>
              )}
            </DetailPanel>
          )}

          {panelOpen && (
            <FormPanel
              title="문의 접수"
              guard={guard}
              onClose={() => guard.guard(close)}
              onSubmit={(e) => void submit(e)}
              actions={
                <>
                  <button type="submit" disabled={pending} aria-busy={pending}>
                    접수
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
              <div className="field">
                <label htmlFor="inquiry-kind">종류</label>
                <select
                  id="inquiry-kind"
                  value={create.kind}
                  onChange={(e) =>
                    setCreate({
                      ...create,
                      kind: e.target.value as InquiryKind,
                    })
                  }
                >
                  {Object.entries(INQUIRY_KIND_LABEL).map(([value, label]) => (
                    <option key={value} value={value}>
                      {label}
                    </option>
                  ))}
                </select>
                <small>품질 문의만 QMS 클레임으로 넘길 수 있습니다.</small>
              </div>
              <Field
                label="제목"
                value={create.subject}
                required
                maxLength={200}
                error={errors.subject}
                onChange={(e) =>
                  setCreate({ ...create, subject: e.target.value })
                }
              />
              <Field
                label="내용"
                value={create.content}
                required
                maxLength={2000}
                error={errors.content}
                onChange={(e) =>
                  setCreate({ ...create, content: e.target.value })
                }
              />
              <Field
                label="품목 코드(선택)"
                value={create.itemCode}
                maxLength={40}
                error={errors.itemCode}
                onChange={(e) =>
                  setCreate({
                    ...create,
                    itemCode: e.target.value.toUpperCase(),
                  })
                }
              />
              <Field
                label="LOT 번호(선택)"
                value={create.lotNo}
                maxLength={50}
                error={errors.lotNo}
                onChange={(e) =>
                  setCreate({ ...create, lotNo: e.target.value.toUpperCase() })
                }
              />
            </FormPanel>
          )}
        </div>
      )}
    </div>
  );
}
