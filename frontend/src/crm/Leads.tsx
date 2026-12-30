// CR-02 잠재 고객 — 리드 (DSN-25 F01).
// 신규 → 접촉 → 자격 확인 → 전환 / 실격.
// **전환이 곧 고객사 생성이다.** 따로 "고객사 만들기"를 누르게 하지 않는다 — 자격을 확인한
// 리드를 전환하면 그 자리에서 고객사와 주 담당자가 생기고 리드가 닫힌다.
// 닫힌 리드는 고치지 않는다. 다시 하려면 새 리드를 적는다.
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
import { CODE_PATTERN, RefSelect } from "../shared/master";
import {
  LEAD_LABEL,
  LEAD_NEXT,
  LEAD_TONE,
  MODULE_OFF,
  SOURCE_LABEL,
  fieldErrors,
  moduleOff,
  useLists,
  useSend,
  type Lead,
  type LeadSource,
  type LeadStatus,
  type SalesRep,
} from "./common";

const BLANK = {
  companyName: "",
  contactName: "",
  phone: "",
  email: "",
  source: "WEB" as LeadSource,
  interest: "",
  repId: null as number | null,
};
const BLANK_CONVERT = { code: "", industry: "", businessNo: "", address: "" };

export function Leads() {
  const [selected, setSelected] = useState<number>();
  const [panelOpen, setPanelOpen] = useState(false);
  const [create, setCreate] = useState(BLANK);
  const [reason, setReason] = useState("");
  const [closing, setClosing] = useState(false);
  const [converting, setConverting] = useState(false);
  const [convert, setConvert] = useState(BLANK_CONVERT);

  const { data, error, reload } = useLists<[Lead[], SalesRep[]]>([
    "/leads",
    "/sales-reps?limit=200",
  ]);
  const { send, pending, error: saveError, setError } = useSend(reload);

  const [leads, reps] = data ?? [[], []];
  const found = leads.find((lead) => lead.id === selected);
  const errors = fieldErrors(saveError);
  const dirty =
    panelOpen && (create.companyName !== "" || create.contactName !== "");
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
    setClosing(false);
    setConverting(false);
    setReason("");
    setConvert(BLANK_CONVERT);
  }

  async function submit(event: FormEvent) {
    event.preventDefault();
    if (pending) return;
    const made = await send<Lead>("/leads", "POST", {
      companyName: create.companyName.trim(),
      contactName: create.contactName.trim(),
      phone: create.phone.trim() || null,
      email: create.email.trim() || null,
      source: create.source,
      interest: create.interest.trim() || null,
      repId: create.repId,
    });
    if (made) {
      close();
      setSelected(made.id);
    }
  }

  async function move(to: LeadStatus) {
    if (!found || pending) return;
    const done = await send(`/leads/${found.id}/move`, "POST", {
      to,
      reason: to === "DISQUALIFIED" ? reason.trim() : null,
    });
    if (done) reset();
  }

  const columns: Column<Lead>[] = [
    { key: "leadNo", label: "번호" },
    { key: "companyName", label: "회사" },
    { key: "contactName", label: "담당자" },
    {
      key: "source",
      label: "출처",
      render: (r) => SOURCE_LABEL[r.source],
    },
    { key: "repName", label: "영업 담당", render: (r) => r.repName ?? "—" },
    {
      key: "status",
      label: "상태",
      render: (r) => (
        <Badge tone={LEAD_TONE[r.status]}>{LEAD_LABEL[r.status]}</Badge>
      ),
    },
    {
      key: "accountCode",
      label: "전환한 고객사",
      render: (r) =>
        r.accountCode ? `${r.accountCode} ${r.accountName}` : "—",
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
            reset();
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
        id="CR-02"
        title="잠재 고객"
        subtitle="아직 고객사가 아닌 리드를 접촉하고 자격을 확인합니다"
        help="crm/cr-02"
        actions={
          <button
            type="button"
            aria-pressed={panelOpen}
            onClick={() =>
              guard.guard(() => (panelOpen ? close() : setPanelOpen(true)))
            }
          >
            리드 등록
          </button>
        }
      />
      <p className="muted">
        신규 → 접촉 → 자격 확인까지 온 리드를 <strong>전환</strong>하면 그
        자리에서 <strong>고객사와 주 담당자가 함께 생깁니다</strong> — 연락처를
        다시 적지 않습니다. 전환·실격한 리드는 고치지 않습니다. 번호는 서버가
        셉니다.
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
                rows={leads}
                columns={columns}
                caption="잠재 고객"
                offset={0}
                total={leads.length}
                limit={leads.length || 1}
                onPage={() => undefined}
                empty={
                  <EmptyState
                    reason="잠재 고객이 없습니다."
                    action="리드 등록"
                    onAction={() => guard.guard(() => setPanelOpen(true))}
                  />
                }
              />
            </div>
          </section>

          {found && (
            <DetailPanel
              title={`${found.leadNo} ${found.companyName}`}
              onClose={() => setSelected(undefined)}
              actions={
                <>
                  {found.status === "QUALIFIED" && (
                    <button
                      type="button"
                      disabled={pending}
                      onClick={() => {
                        setConverting(!converting);
                        setClosing(false);
                      }}
                    >
                      고객사로 전환
                    </button>
                  )}
                  {LEAD_NEXT[found.status].map((step) => (
                    <button
                      key={step.to}
                      type="button"
                      className="secondary"
                      disabled={pending}
                      onClick={() => {
                        if (step.to === "DISQUALIFIED") {
                          setClosing(!closing);
                          setConverting(false);
                        } else void move(step.to);
                      }}
                    >
                      {step.label}
                    </button>
                  ))}
                </>
              }
            >
              <p className="muted">
                <Badge tone={LEAD_TONE[found.status]}>
                  {LEAD_LABEL[found.status]}
                </Badge>{" "}
                {SOURCE_LABEL[found.source]}
                {found.campaignName && ` · ${found.campaignName}`} ·{" "}
                {found.contactName}
                {found.phone && ` · ${found.phone}`}
                {found.email && ` · ${found.email}`}
              </p>
              {found.interest && (
                <p className="muted">관심: {found.interest}</p>
              )}
              {found.disqualifyReason && (
                <p className="muted">실격 사유: {found.disqualifyReason}</p>
              )}
              {found.accountCode && (
                <p className="muted">
                  전환한 고객사: <strong>{found.accountCode}</strong>{" "}
                  {found.accountName}
                </p>
              )}

              {closing && (
                <form
                  className="inline-form"
                  onSubmit={(event) => {
                    event.preventDefault();
                    void move("DISQUALIFIED");
                  }}
                >
                  <Field
                    label="실격 사유"
                    value={reason}
                    required
                    maxLength={300}
                    error={errors.reason}
                    onChange={(e) => setReason(e.target.value)}
                  />
                  <button type="submit" disabled={pending || !reason.trim()}>
                    실격 확정
                  </button>
                </form>
              )}

              {converting && (
                <form
                  className="inline-form"
                  onSubmit={(event) => {
                    event.preventDefault();
                    if (pending || !convert.code.trim()) return;
                    void send(`/leads/${found.id}/convert`, "POST", {
                      code: convert.code.trim().toUpperCase(),
                      industry: convert.industry.trim() || null,
                      businessNo: convert.businessNo.trim() || null,
                      address: convert.address.trim() || null,
                    }).then((done) => done && reset());
                  }}
                >
                  <Field
                    label="고객사 코드"
                    value={convert.code}
                    required
                    maxLength={30}
                    pattern={CODE_PATTERN}
                    title="영문 대문자·숫자로 시작하는 1~30자"
                    error={errors.code}
                    onChange={(e) =>
                      setConvert({
                        ...convert,
                        code: e.target.value.toUpperCase(),
                      })
                    }
                  />
                  <Field
                    label="업종"
                    value={convert.industry}
                    maxLength={60}
                    error={errors.industry}
                    onChange={(e) =>
                      setConvert({ ...convert, industry: e.target.value })
                    }
                  />
                  <Field
                    label="사업자번호"
                    value={convert.businessNo}
                    maxLength={12}
                    error={errors.businessNo}
                    onChange={(e) =>
                      setConvert({ ...convert, businessNo: e.target.value })
                    }
                  />
                  <button
                    type="submit"
                    disabled={pending || !convert.code.trim()}
                  >
                    전환 확정
                  </button>
                </form>
              )}
            </DetailPanel>
          )}

          {panelOpen && (
            <FormPanel
              title="리드 등록"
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
              <Field
                label="회사"
                value={create.companyName}
                required
                maxLength={200}
                error={errors.companyName}
                onChange={(e) =>
                  setCreate({ ...create, companyName: e.target.value })
                }
              />
              <Field
                label="담당자"
                value={create.contactName}
                required
                maxLength={60}
                error={errors.contactName}
                onChange={(e) =>
                  setCreate({ ...create, contactName: e.target.value })
                }
              />
              <Field
                label="전화(선택)"
                value={create.phone}
                maxLength={30}
                error={errors.phone}
                onChange={(e) =>
                  setCreate({ ...create, phone: e.target.value })
                }
              />
              <Field
                label="메일(선택)"
                value={create.email}
                maxLength={120}
                error={errors.email}
                onChange={(e) =>
                  setCreate({ ...create, email: e.target.value })
                }
              />
              <div className="field">
                <label htmlFor="lead-source">출처</label>
                <select
                  id="lead-source"
                  value={create.source}
                  onChange={(e) =>
                    setCreate({
                      ...create,
                      source: e.target.value as LeadSource,
                    })
                  }
                >
                  {Object.entries(SOURCE_LABEL).map(([value, label]) => (
                    <option key={value} value={value}>
                      {label}
                    </option>
                  ))}
                </select>
              </div>
              <Field
                label="관심(선택)"
                value={create.interest}
                maxLength={500}
                error={errors.interest}
                onChange={(e) =>
                  setCreate({ ...create, interest: e.target.value })
                }
              />
              <RefSelect
                label="영업 담당자(선택)"
                value={create.repId}
                rows={reps}
                blank="담당 없음"
                error={errors.repId}
                note="전환할 때 고객사 담당으로 그대로 이어집니다."
                onChange={(repId) => setCreate({ ...create, repId })}
              />
            </FormPanel>
          )}
        </div>
      )}
    </div>
  );
}
