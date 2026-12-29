// PD-07 설계 변경 지시 — ECO (DSN-24 F22~F26·Q3).
// **배포는 이 화면에서만 일어난다.** 승인(검토자) 뒤에 배포하면 대상 리비전이 한꺼번에
// 배포되고 이전 배포본은 폐기된다. 영향 분석은 조회 스냅샷이고 저장하지 않는다(F24).
// GW 결재는 배지로만 보여 준다 — 결재가 없어도 지시는 그대로 돈다(F26).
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
  ECO_LABEL,
  ECO_NEXT,
  ECO_TONE,
  MODULE_OFF,
  REV_LABEL,
  REV_TONE,
  fieldErrors,
  moduleOff,
  useLists,
  useSend,
  type DraftRevision,
  type Eco,
  type EcoDetail,
  type EcoItem,
  type EcoList,
  type EcoStatus,
  type Ecr,
} from "./common";

const BLANK = {
  title: "",
  description: "",
  effectiveOn: "",
  ecrId: null as number | null,
};

export function Changes() {
  const [selected, setSelected] = useState<string>();
  const [panelOpen, setPanelOpen] = useState(false);
  const [create, setCreate] = useState(BLANK);
  // 품목 리비전과 문서 리비전은 **id가 겹친다**(둘 다 1번이 있다). 종류를 붙여 고른다.
  const [target, setTarget] = useState("");
  const [moving, setMoving] = useState<EcoStatus>();
  const [reviewer, setReviewer] = useState("");
  const [reason, setReason] = useState("");

  const { data, error, reload } = useLists<[EcoList, Ecr[], DraftRevision[]]>([
    "/ecos",
    "/ecrs",
    "/draft-revisions",
  ]);
  const detail = useLists<[EcoDetail]>(selected ? [`/ecos/${selected}`] : []);
  const reloadAll = () => {
    reload();
    detail.reload();
  };
  const { send, pending, error: saveError, setError } = useSend(reloadAll);

  const [list, ecrs, drafts] = data ?? [undefined, [], []];
  const rows = list?.rows ?? [];
  const eco = selected ? detail.data?.[0] : undefined;
  const errors = fieldErrors(saveError);
  const open = ecrs.filter((r) => r.status === "OPEN");
  const dirty = panelOpen && (create.title !== "" || create.description !== "");
  const guard = useDiscardGuard(dirty);
  const editable = !!eco && (eco.status === "DRAFT" || eco.status === "REVIEW");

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
    const made = await send<Eco>("/ecos", "POST", {
      title: create.title.trim(),
      description: create.description.trim(),
      effectiveOn: create.effectiveOn || null,
      ecrId: create.ecrId,
    });
    if (made) {
      close();
      setSelected(made.ecoNo);
    }
  }

  async function move(to: EcoStatus) {
    if (!eco || pending) return;
    const body: Record<string, unknown> = { to };
    if (to === "APPROVED") body.reviewerName = reviewer.trim();
    if (to === "CANCELLED") body.cancelReason = reason.trim();
    const done = await send(`/ecos/${eco.ecoNo}/move`, "POST", body);
    if (done) {
      setMoving(undefined);
      setReviewer("");
      setReason("");
    }
  }

  const columns: Column<Eco>[] = [
    { key: "ecoNo", label: "지시 번호" },
    { key: "title", label: "제목" },
    { key: "ecrNo", label: "요청", render: (r) => r.ecrNo ?? "—" },
    { key: "itemCount", label: "대상" },
    {
      key: "effectiveOn",
      label: "적용일",
      render: (r) => r.effectiveOn ?? "—",
    },
    {
      key: "status",
      label: "상태",
      render: (r) => (
        <Badge tone={ECO_TONE[r.status]}>{ECO_LABEL[r.status]}</Badge>
      ),
    },
    {
      key: "id",
      label: "결재",
      // GW 결재는 배지일 뿐이다. 결재가 없어도, GW를 꺼도 지시는 그대로 돈다.
      render: (r) => list?.approvals?.[r.ecoNo]?.status ?? "—",
    },
    {
      key: "reviewerName",
      label: "관리",
      render: (r) => (
        <button
          type="button"
          className="link-button"
          aria-pressed={r.ecoNo === selected}
          onClick={() => {
            setSelected(r.ecoNo === selected ? undefined : r.ecoNo);
            setMoving(undefined);
            setError(undefined);
          }}
        >
          대상·영향
        </button>
      ),
    },
  ];
  const itemColumns: Column<EcoItem>[] = [
    {
      key: "id",
      label: "대상",
      render: (r) =>
        r.partNo ? `${r.partNo} ${r.partRev}` : `${r.docNo} ${r.docRev}`,
    },
    {
      key: "partName",
      label: "이름",
      render: (r) => r.partName ?? r.docTitle ?? "—",
    },
    {
      key: "partStatus",
      label: "상태",
      render: (r) => {
        const status = r.partStatus ?? r.docStatus;
        return status ? (
          <Badge tone={REV_TONE[status]}>{REV_LABEL[status]}</Badge>
        ) : (
          "—"
        );
      },
    },
    {
      key: "changeNote",
      label: "변경 내용",
      render: (r) => r.changeNote ?? "—",
    },
    {
      key: "partRevisionId",
      label: "",
      render: (r) =>
        editable ? (
          <button
            type="button"
            className="link-button"
            disabled={pending}
            onClick={() =>
              void send(`/ecos/${eco!.ecoNo}/items/${r.id}`, "DELETE")
            }
          >
            빼기
          </button>
        ) : (
          "—"
        ),
    },
  ];

  return (
    <div className="page-fill">
      <PageTitle
        id="PD-07"
        title="설계 변경 지시"
        subtitle="배포할 리비전을 묶어 검토·승인하고 한꺼번에 내보냅니다"
        help="plm/pd-07"
        actions={
          <button
            type="button"
            aria-pressed={panelOpen}
            onClick={() =>
              guard.guard(() => (panelOpen ? close() : setPanelOpen(true)))
            }
          >
            지시 등록
          </button>
        }
      />
      <p className="muted">
        <strong>배포는 여기서만 일어납니다.</strong> 다른 화면은 작업 중·검토
        리비전까지만 만들 수 있고, 그것을 실제로 내보내는 길은 이 지시
        하나입니다. 배포하면 대상이 한꺼번에 배포되고{" "}
        <strong>이전 배포본은 폐기</strong>됩니다. 결재 칸은 GW를 읽어 보여 줄
        뿐이며, 결재가 없어도 지시는 그대로 돕니다.
      </p>
      <ErrorNotice error={Object.keys(errors).length ? undefined : saveError} />
      <ErrorNotice error={error} retry={reload} />
      {!list ? (
        !error && <Loading />
      ) : (
        <div className="split-view fill">
          <section className="fill">
            <div className="section-block">
              <DataTable
                rows={rows}
                columns={columns}
                caption="설계 변경 지시"
                offset={0}
                total={rows.length}
                limit={rows.length || 1}
                onPage={() => undefined}
                empty={
                  <EmptyState
                    reason="지시가 없습니다. 배포할 리비전이 모이면 만드세요."
                    action="지시 등록"
                    onAction={() => guard.guard(() => setPanelOpen(true))}
                  />
                }
              />
            </div>
          </section>

          {eco && (
            <DetailPanel
              wide
              title={`${eco.ecoNo} ${eco.title}`}
              onClose={() => setSelected(undefined)}
              actions={
                <>
                  {ECO_NEXT[eco.status].map((step) => (
                    <button
                      key={step.to}
                      type="button"
                      disabled={pending}
                      className={
                        step.to === "RELEASED" ? undefined : "secondary"
                      }
                      onClick={() =>
                        step.to === "APPROVED" || step.to === "CANCELLED"
                          ? setMoving(moving === step.to ? undefined : step.to)
                          : void move(step.to)
                      }
                    >
                      {step.label}
                    </button>
                  ))}
                </>
              }
            >
              <p className="muted">
                <Badge tone={ECO_TONE[eco.status]}>
                  {ECO_LABEL[eco.status]}
                </Badge>{" "}
                {eco.description}
                {eco.reviewerName && ` · 검토자 ${eco.reviewerName}`}
                {eco.cancelReason && ` · 취소 사유: ${eco.cancelReason}`}
              </p>

              {moving === "APPROVED" && (
                <form
                  className="inline-form"
                  onSubmit={(event) => {
                    event.preventDefault();
                    void move("APPROVED");
                  }}
                >
                  <Field
                    label="검토자 이름"
                    value={reviewer}
                    required
                    maxLength={60}
                    error={errors.reviewerName}
                    onChange={(e) => setReviewer(e.target.value)}
                  />
                  <button type="submit" disabled={pending || !reviewer.trim()}>
                    승인
                  </button>
                </form>
              )}
              {moving === "CANCELLED" && (
                <form
                  className="inline-form"
                  onSubmit={(event) => {
                    event.preventDefault();
                    void move("CANCELLED");
                  }}
                >
                  <Field
                    label="취소 사유"
                    value={reason}
                    required
                    maxLength={300}
                    error={errors.cancelReason}
                    onChange={(e) => setReason(e.target.value)}
                  />
                  <button type="submit" disabled={pending || !reason.trim()}>
                    취소 확정
                  </button>
                </form>
              )}

              <section className="section-block" aria-label="대상">
                <div className="section-heading">
                  <h2>배포 대상 {eco.items.length}</h2>
                </div>
                <DataTable
                  rows={eco.items}
                  columns={itemColumns}
                  caption={`${eco.ecoNo} 대상`}
                  offset={0}
                  total={eco.items.length}
                  limit={eco.items.length || 1}
                  onPage={() => undefined}
                  empty={
                    <p className="muted">
                      대상이 없습니다. 작업 중·검토 중 리비전을 넣으세요.
                    </p>
                  }
                />
                {editable && (
                  <form
                    className="inline-form"
                    onSubmit={(event) => {
                      event.preventDefault();
                      if (!target) return;
                      const [kind, id] = target.split(":");
                      void send(`/ecos/${eco.ecoNo}/items`, "POST", {
                        [kind === "PART"
                          ? "partRevisionId"
                          : "documentRevisionId"]: Number(id),
                      }).then(() => setTarget(""));
                    }}
                  >
                    <div className="field">
                      <label htmlFor="eco-target">배포할 리비전</label>
                      <select
                        id="eco-target"
                        value={target}
                        onChange={(e) => setTarget(e.target.value)}
                      >
                        <option value="">고르세요</option>
                        {drafts.map((d) => (
                          <option
                            key={`${d.kind}:${d.id}`}
                            value={`${d.kind}:${d.id}`}
                          >
                            {d.code} {d.name} ({d.rev} {REV_LABEL[d.status]})
                          </option>
                        ))}
                      </select>
                      <small>
                        {errors.partRevisionId ??
                          "작업 중·검토 중이고 아직 어느 지시에도 없는 것만 나옵니다."}
                      </small>
                    </div>
                    <button type="submit" disabled={pending || !target}>
                      대상 넣기
                    </button>
                  </form>
                )}
              </section>

              <section className="section-block" aria-label="영향 분석">
                <div className="section-heading">
                  <h2>영향 분석</h2>
                </div>
                <p className="muted">
                  볼 때마다 다시 셉니다 — 저장하지 않습니다. 상위 구성은{" "}
                  <strong>작업 중 리비전도</strong> 셉니다.
                </p>
                <ul>
                  <li>
                    이 대상을 쓰는 상위 품목{" "}
                    <strong>{eco.impact.parents.length}개</strong>
                    {eco.impact.parents.length > 0 &&
                      ` — ${eco.impact.parents.map((p) => p.partNo).join(", ")}`}
                  </li>
                  <li>
                    진행 중 작업지시{" "}
                    {eco.impact.sourceOff ? (
                      <strong>모름</strong>
                    ) : (
                      <strong>
                        {Object.values(eco.impact.workOrders ?? {}).reduce(
                          (sum, n) => sum + n,
                          0,
                        )}
                        건
                      </strong>
                    )}
                    {eco.impact.sourceOff && " (MES를 사용하지 않습니다)"}
                  </li>
                </ul>
              </section>
            </DetailPanel>
          )}

          {panelOpen && (
            <FormPanel
              title="지시 등록"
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
                label="제목"
                value={create.title}
                required
                maxLength={200}
                error={errors.title}
                onChange={(e) =>
                  setCreate({ ...create, title: e.target.value })
                }
              />
              <Field
                label="변경 내용"
                value={create.description}
                required
                maxLength={1000}
                error={errors.description}
                onChange={(e) =>
                  setCreate({ ...create, description: e.target.value })
                }
              />
              <Field
                label="적용일(선택)"
                type="date"
                value={create.effectiveOn}
                error={errors.effectiveOn}
                onChange={(e) =>
                  setCreate({ ...create, effectiveOn: e.target.value })
                }
              />
              <RefSelect
                label="설계 변경 요청(선택)"
                value={create.ecrId}
                rows={open.map((r) => ({
                  id: r.id,
                  code: r.ecrNo,
                  name: r.title,
                }))}
                blank="요청 없이"
                error={errors.ecrId}
                note="요청을 고르면 그 요청이 수락으로 바뀝니다."
                onChange={(ecrId) => setCreate({ ...create, ecrId })}
              />
            </FormPanel>
          )}
        </div>
      )}
    </div>
  );
}
