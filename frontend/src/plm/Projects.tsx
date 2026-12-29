// PD-08 개발 프로젝트·게이트 (DSN-24 F31·F32·Q5).
// 게이트 넷은 프로젝트를 만들 때 함께 생긴다 — 사람이 단계를 적지 않는다.
// 통과는 **앞 게이트 통과 + 필수 산출물 완료** 둘을 함께 본다. 불합격은 사유가 필요하고
// 다시 열 수 있지만, **통과한 게이트는 되돌리지 않는다**.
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
  GATE_LABEL,
  GATE_STATUS_LABEL,
  GATE_TONE,
  MODULE_OFF,
  PROJECT_LABEL,
  PROJECT_TONE,
  fieldErrors,
  moduleOff,
  useLists,
  useSend,
  type Deliverable,
  type Gate,
  type Part,
  type Project,
  type ProjectDetail,
  type ProjectStatus,
} from "./common";

const BLANK = {
  name: "",
  ownerName: "",
  startOn: "",
  targetOn: "",
  targetPartId: null as number | null,
};
const STATUSES: ProjectStatus[] = ["ACTIVE", "ON_HOLD", "DONE", "CANCELLED"];

export function Projects() {
  const [selected, setSelected] = useState<number>();
  const [panelOpen, setPanelOpen] = useState(false);
  const [create, setCreate] = useState(BLANK);
  const [failing, setFailing] = useState<number>();
  const [note, setNote] = useState("");
  const [adding, setAdding] = useState<number>();
  const [item, setItem] = useState({ name: "", required: true });

  const { data, error, reload } = useLists<[Project[], Part[]]>([
    "/projects",
    "/parts?limit=200",
  ]);
  const detail = useLists<[ProjectDetail]>(
    selected ? [`/projects/${selected}`] : [],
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

  const [rows, parts] = data ?? [[], []];
  const found = selected ? detail.data?.[0] : undefined;
  const errors = fieldErrors(saveError);
  const dirty = panelOpen && (create.name !== "" || create.ownerName !== "");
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
    const made = await send<ProjectDetail>("/projects", "POST", {
      name: create.name.trim(),
      ownerName: create.ownerName.trim(),
      startOn: create.startOn,
      targetOn: create.targetOn,
      targetPartId: create.targetPartId,
    });
    if (made) {
      close();
      setSelected(made.id);
    }
  }

  async function move(gate: Gate, to: "PASSED" | "FAILED" | "OPEN") {
    if (pending) return;
    const body: Record<string, unknown> = { to };
    if (to === "FAILED") body.note = note.trim();
    const done = await send(`/gates/${gate.id}/move`, "POST", body);
    if (done) {
      setFailing(undefined);
      setNote("");
    }
  }

  const columns: Column<Project>[] = [
    { key: "projectNo", label: "프로젝트 번호" },
    { key: "name", label: "이름" },
    {
      key: "targetPartNo",
      label: "대상 품목",
      render: (r) => r.targetPartNo ?? "—",
    },
    { key: "ownerName", label: "담당" },
    { key: "targetOn", label: "양산 목표일" },
    {
      key: "passedCount",
      label: "게이트",
      render: (r) =>
        r.currentGate
          ? `${r.passedCount}/4 · 다음 ${GATE_LABEL[r.currentGate]}`
          : "4/4 통과",
    },
    {
      key: "status",
      label: "상태",
      render: (r) => (
        <Badge tone={PROJECT_TONE[r.status]}>{PROJECT_LABEL[r.status]}</Badge>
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
            setFailing(undefined);
            setAdding(undefined);
            setError(undefined);
          }}
        >
          게이트
        </button>
      ),
    },
  ];

  const itemColumns = (gate: Gate): Column<Deliverable>[] => [
    { key: "name", label: "산출물" },
    {
      key: "isRequired",
      label: "구분",
      render: (r) => (r.isRequired ? "필수" : "선택"),
    },
    {
      key: "docNo",
      label: "근거 문서",
      render: (r) => (r.docNo ? `${r.docNo} ${r.docRev}` : "—"),
    },
    {
      key: "doneAt",
      label: "완료",
      render: (r) =>
        gate.status === "OPEN" ? (
          <label className="inline-check">
            <input
              type="checkbox"
              checked={!!r.doneAt}
              disabled={pending}
              onChange={(e) =>
                void send(`/deliverables/${r.id}`, "PATCH", {
                  done: e.target.checked,
                })
              }
            />
            {r.doneAt ? "완료" : "아직"}
          </label>
        ) : r.doneAt ? (
          "완료"
        ) : (
          "아직"
        ),
    },
    {
      key: "seq",
      label: "",
      render: (r) =>
        gate.status === "OPEN" ? (
          <button
            type="button"
            className="link-button"
            disabled={pending}
            onClick={() => void send(`/deliverables/${r.id}`, "DELETE")}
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
        id="PD-08"
        title="개발 프로젝트·게이트"
        subtitle="신제품 개발을 네 단계로 나눠 산출물과 함께 판정합니다"
        help="plm/pd-08"
        actions={
          <button
            type="button"
            aria-pressed={panelOpen}
            onClick={() =>
              guard.guard(() => (panelOpen ? close() : setPanelOpen(true)))
            }
          >
            프로젝트 등록
          </button>
        }
      />
      <p className="muted">
        기획 → 설계 → 시작 → 양산 승인{" "}
        <strong>게이트 넷은 함께 생깁니다</strong>. 통과하려면{" "}
        <strong>앞 게이트가 통과</strong>했고 이 게이트의{" "}
        <strong>필수 산출물이 모두 완료</strong>여야 합니다. 불합격한 게이트는
        다시 열어 재판정하지만, 통과한 게이트는 되돌리지 않습니다.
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
                caption="개발 프로젝트"
                offset={0}
                total={rows.length}
                limit={rows.length || 1}
                onPage={() => undefined}
                empty={
                  <EmptyState
                    reason="개발 프로젝트가 없습니다."
                    action="프로젝트 등록"
                    onAction={() => guard.guard(() => setPanelOpen(true))}
                  />
                }
              />
            </div>
          </section>

          {found && (
            <DetailPanel
              wide
              title={`${found.projectNo} ${found.name}`}
              onClose={() => setSelected(undefined)}
            >
              <p className="muted">
                <Badge tone={PROJECT_TONE[found.status]}>
                  {PROJECT_LABEL[found.status]}
                </Badge>{" "}
                담당 {found.ownerName} · {found.startOn} ~ {found.targetOn}
                {found.targetPartNo &&
                  ` · 대상 ${found.targetPartNo} ${found.targetPartName}`}
              </p>
              <div className="filter-bar">
                <div className="field">
                  <label htmlFor="project-status">프로젝트 상태</label>
                  <select
                    id="project-status"
                    value={found.status}
                    disabled={pending}
                    onChange={(e) =>
                      void send(`/projects/${found.id}`, "PATCH", {
                        status: e.target.value,
                      })
                    }
                  >
                    {STATUSES.map((status) => (
                      <option key={status} value={status}>
                        {PROJECT_LABEL[status]}
                      </option>
                    ))}
                  </select>
                  <small>진행 중인 프로젝트에서만 게이트를 다룹니다.</small>
                </div>
              </div>

              {found.gates.map((gate) => (
                <section
                  key={gate.id}
                  className="section-block"
                  aria-label={GATE_LABEL[gate.gateKind]}
                >
                  <div className="section-heading">
                    <h2>
                      {gate.seq}. {GATE_LABEL[gate.gateKind]}{" "}
                      <Badge tone={GATE_TONE[gate.status]}>
                        {GATE_STATUS_LABEL[gate.status]}
                      </Badge>
                    </h2>
                    <div className="actions">
                      <span className="muted">계획 {gate.plannedOn}</span>
                      {gate.status === "OPEN" && (
                        <>
                          <button
                            type="button"
                            disabled={pending}
                            onClick={() => void move(gate, "PASSED")}
                          >
                            통과
                          </button>
                          <button
                            type="button"
                            className="secondary"
                            disabled={pending}
                            onClick={() =>
                              setFailing(
                                failing === gate.id ? undefined : gate.id,
                              )
                            }
                          >
                            불합격
                          </button>
                        </>
                      )}
                      {gate.status === "FAILED" && (
                        <button
                          type="button"
                          className="secondary"
                          disabled={pending}
                          onClick={() => void move(gate, "OPEN")}
                        >
                          다시 열기
                        </button>
                      )}
                    </div>
                  </div>
                  {gate.note && <p className="muted">판정 의견: {gate.note}</p>}
                  {failing === gate.id && (
                    <form
                      className="inline-form"
                      onSubmit={(event) => {
                        event.preventDefault();
                        void move(gate, "FAILED");
                      }}
                    >
                      <Field
                        label="불합격 사유"
                        value={note}
                        required
                        maxLength={500}
                        error={errors.note}
                        onChange={(e) => setNote(e.target.value)}
                      />
                      <button type="submit" disabled={pending || !note.trim()}>
                        불합격 확정
                      </button>
                    </form>
                  )}
                  <DataTable
                    rows={gate.deliverables}
                    columns={itemColumns(gate)}
                    caption={`${GATE_LABEL[gate.gateKind]} 산출물`}
                    offset={0}
                    total={gate.deliverables.length}
                    limit={gate.deliverables.length || 1}
                    onPage={() => undefined}
                    empty={<p className="muted">산출물이 없습니다.</p>}
                  />
                  {gate.status === "OPEN" &&
                    (adding === gate.id ? (
                      <form
                        className="inline-form"
                        onSubmit={(event) => {
                          event.preventDefault();
                          if (!item.name.trim()) return;
                          void send(`/gates/${gate.id}/deliverables`, "POST", {
                            name: item.name.trim(),
                            isRequired: item.required,
                          }).then(() => setItem({ name: "", required: true }));
                        }}
                      >
                        <Field
                          label="산출물"
                          value={item.name}
                          required
                          maxLength={200}
                          error={errors.name}
                          onChange={(e) =>
                            setItem({ ...item, name: e.target.value })
                          }
                        />
                        <label className="inline-check">
                          <input
                            type="checkbox"
                            checked={item.required}
                            onChange={(e) =>
                              setItem({ ...item, required: e.target.checked })
                            }
                          />
                          필수
                        </label>
                        <button
                          type="submit"
                          disabled={pending || !item.name.trim()}
                        >
                          넣기
                        </button>
                      </form>
                    ) : (
                      <button
                        type="button"
                        className="secondary"
                        onClick={() => setAdding(gate.id)}
                      >
                        산출물 넣기
                      </button>
                    ))}
                </section>
              ))}
            </DetailPanel>
          )}

          {panelOpen && (
            <FormPanel
              title="프로젝트 등록"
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
                label="이름"
                value={create.name}
                required
                maxLength={200}
                error={errors.name}
                onChange={(e) => setCreate({ ...create, name: e.target.value })}
              />
              <Field
                label="담당"
                value={create.ownerName}
                required
                maxLength={60}
                error={errors.ownerName}
                onChange={(e) =>
                  setCreate({ ...create, ownerName: e.target.value })
                }
              />
              <Field
                label="시작일"
                type="date"
                value={create.startOn}
                required
                error={errors.startOn}
                onChange={(e) =>
                  setCreate({ ...create, startOn: e.target.value })
                }
              />
              <Field
                label="양산 목표일"
                type="date"
                value={create.targetOn}
                required
                error={errors.targetOn}
                onChange={(e) =>
                  setCreate({ ...create, targetOn: e.target.value })
                }
              />
              <RefSelect
                label="대상 품목(선택)"
                value={create.targetPartId}
                rows={parts.map((p) => ({
                  id: p.id,
                  code: p.partNo,
                  name: p.name,
                }))}
                blank="품목 없이"
                error={errors.targetPartId}
                note="게이트 계획일은 시작일과 목표일 사이에 고르게 놓입니다."
                onChange={(targetPartId) =>
                  setCreate({ ...create, targetPartId })
                }
              />
            </FormPanel>
          )}
        </div>
      )}
    </div>
  );
}
