// CR-06 활동·할 일 — 영업 활동 기록과 다음 할 일 (DSN-25 F21·F22).
// **활동은 기록이다.** 메일을 보내거나 캘린더에 넣지 않는다 — 만나고 통화한 것을 적는다.
// 그래서 고객사·기회·잠재 고객 가운데 **하나 이상**에 반드시 걸린다.
import { useState, type FormEvent } from "react";
import {
  Badge,
  DataTable,
  EmptyState,
  ErrorNotice,
  Field,
  Loading,
  PageTitle,
  type Column,
} from "../shared/components";
import { RefSelect } from "../shared/master";
import {
  ACTIVITY_LABEL,
  MODULE_OFF,
  TASK_LABEL,
  TASK_TONE,
  fieldErrors,
  moduleOff,
  time,
  useLists,
  useSend,
  type Account,
  type Activity,
  type ActivityKind,
  type Opportunity,
  type SalesRep,
  type Task,
} from "./common";

const BLANK = {
  kind: "VISIT" as ActivityKind,
  subject: "",
  note: "",
  repId: null as number | null,
  accountId: null as number | null,
  opportunityId: null as number | null,
  occurredAt: "",
};
const BLANK_TASK = {
  title: "",
  dueOn: "",
  repId: null as number | null,
  accountId: null as number | null,
};

export function Activities() {
  const [draft, setDraft] = useState(BLANK);
  const [task, setTask] = useState(BLANK_TASK);
  const { data, error, reload } = useLists<
    [Activity[], Task[], SalesRep[], Account[], Opportunity[]]
  >([
    "/activities",
    "/tasks",
    "/sales-reps?limit=200",
    "/accounts?limit=200",
    "/opportunities",
  ]);
  const { send, pending, error: saveError } = useSend(reload);
  // 폼이 둘이라 오류도 둘이다 — 활동 오류가 할 일 칸에 뜨면 안 된다.
  const {
    send: sendTask,
    pending: taskPending,
    error: taskError,
  } = useSend(reload);
  const [activities, tasks, reps, accounts, opportunities] = data ?? [
    [],
    [],
    [],
    [],
    [],
  ];
  const errors = fieldErrors(saveError);
  const taskErrors = fieldErrors(taskError);

  if (moduleOff(error))
    return (
      <EmptyState reason={MODULE_OFF} to="/workspace" action="내 공간으로" />
    );

  async function submit(event: FormEvent) {
    event.preventDefault();
    if (pending) return;
    const done = await send("/activities", "POST", {
      kind: draft.kind,
      subject: draft.subject.trim(),
      note: draft.note.trim() || null,
      repId: draft.repId,
      accountId: draft.accountId,
      opportunityId: draft.opportunityId,
      occurredAt: new Date(draft.occurredAt).toISOString(),
    });
    if (done) setDraft({ ...BLANK, repId: draft.repId });
  }

  const columns: Column<Activity>[] = [
    {
      key: "occurredAt",
      label: "일시",
      render: (r) => time(r.occurredAt),
    },
    { key: "kind", label: "종류", render: (r) => ACTIVITY_LABEL[r.kind] },
    { key: "subject", label: "제목" },
    {
      key: "accountCode",
      label: "걸린 곳",
      render: (r) =>
        [
          r.accountCode && `${r.accountCode} ${r.accountName}`,
          r.oppNo && `${r.oppNo}`,
          r.leadNo && `${r.leadNo}`,
        ]
          .filter(Boolean)
          .join(" · ") || "—",
    },
    { key: "repName", label: "담당" },
    {
      key: "id",
      label: "",
      render: (r) => (
        <button
          type="button"
          className="link-button"
          disabled={pending}
          onClick={() => void send(`/activities/${r.id}`, "DELETE")}
        >
          삭제
        </button>
      ),
    },
  ];
  const taskColumns: Column<Task>[] = [
    { key: "dueOn", label: "기한" },
    { key: "title", label: "할 일" },
    {
      key: "accountCode",
      label: "걸린 곳",
      render: (r) =>
        [r.accountCode && `${r.accountCode} ${r.accountName}`, r.oppNo]
          .filter(Boolean)
          .join(" · ") || "—",
    },
    { key: "repName", label: "담당" },
    {
      key: "status",
      label: "상태",
      render: (r) => (
        <Badge tone={TASK_TONE[r.status]}>{TASK_LABEL[r.status]}</Badge>
      ),
    },
    {
      key: "id",
      label: "",
      render: (r) =>
        r.status === "CANCELLED" ? (
          "—"
        ) : (
          <>
            <button
              type="button"
              className="link-button"
              disabled={pending}
              onClick={() =>
                void send(`/tasks/${r.id}/move`, "POST", {
                  to: r.status === "DONE" ? "OPEN" : "DONE",
                })
              }
            >
              {r.status === "DONE" ? "되돌리기" : "끝냄"}
            </button>
            {r.status === "OPEN" && (
              <>
                {" · "}
                <button
                  type="button"
                  className="link-button"
                  disabled={pending}
                  onClick={() =>
                    void send(`/tasks/${r.id}/move`, "POST", {
                      to: "CANCELLED",
                    })
                  }
                >
                  취소
                </button>
              </>
            )}
          </>
        ),
    },
  ];

  return (
    <div className="page">
      <PageTitle
        id="CR-06"
        title="활동·할 일"
        subtitle="만나고 통화한 것을 적고 다음 할 일을 남깁니다"
        help="crm/cr-06"
      />
      <p className="muted">
        <strong>활동은 기록입니다.</strong> 메일을 보내거나 캘린더에 넣지
        않습니다. 고객사·기회·잠재 고객 가운데 <strong>하나 이상</strong>에
        걸어야 나중에 찾을 수 있습니다. 취소한 할 일은 되돌리지 않습니다 — 다시
        할 일이면 새로 적으세요.
      </p>
      <ErrorNotice error={Object.keys(errors).length ? undefined : saveError} />
      <ErrorNotice
        error={Object.keys(taskErrors).length ? undefined : taskError}
      />
      <ErrorNotice error={error} retry={reload} />
      {!data ? (
        !error && <Loading />
      ) : (
        <>
          <section className="section-block" aria-label="영업 활동">
            <div className="section-heading">
              <h2>영업 활동 {activities.length}</h2>
            </div>
            <DataTable
              rows={activities}
              columns={columns}
              caption="영업 활동"
              offset={0}
              total={activities.length}
              limit={activities.length || 1}
              onPage={() => undefined}
              empty={<p className="muted">활동이 없습니다.</p>}
            />
            <form className="inline-form" onSubmit={(e) => void submit(e)}>
              <div className="field">
                <label htmlFor="activity-kind">종류</label>
                <select
                  id="activity-kind"
                  value={draft.kind}
                  onChange={(e) =>
                    setDraft({ ...draft, kind: e.target.value as ActivityKind })
                  }
                >
                  {Object.entries(ACTIVITY_LABEL).map(([value, label]) => (
                    <option key={value} value={value}>
                      {label}
                    </option>
                  ))}
                </select>
              </div>
              <Field
                label="제목"
                value={draft.subject}
                required
                maxLength={200}
                error={errors.subject}
                onChange={(e) =>
                  setDraft({ ...draft, subject: e.target.value })
                }
              />
              <Field
                label="일시"
                type="datetime-local"
                value={draft.occurredAt}
                required
                error={errors.occurredAt}
                onChange={(e) =>
                  setDraft({ ...draft, occurredAt: e.target.value })
                }
              />
              <RefSelect
                label="담당"
                value={draft.repId}
                rows={reps}
                blank="고르세요"
                error={errors.repId}
                onChange={(repId) => setDraft({ ...draft, repId })}
              />
              <RefSelect
                label="고객사"
                value={draft.accountId}
                rows={accounts}
                blank="없음"
                error={errors.accountId}
                onChange={(accountId) => setDraft({ ...draft, accountId })}
              />
              <RefSelect
                label="영업 기회"
                value={draft.opportunityId}
                rows={opportunities.map((o) => ({
                  id: o.id,
                  code: o.oppNo,
                  name: o.title,
                }))}
                blank="없음"
                error={errors.opportunityId}
                onChange={(opportunityId) =>
                  setDraft({ ...draft, opportunityId })
                }
              />
              <button
                type="submit"
                disabled={
                  pending ||
                  !draft.subject.trim() ||
                  !draft.occurredAt ||
                  !draft.repId
                }
              >
                활동 기록
              </button>
            </form>
          </section>

          <section className="section-block" aria-label="할 일">
            <div className="section-heading">
              <h2>할 일 {tasks.filter((t) => t.status === "OPEN").length}</h2>
            </div>
            <DataTable
              rows={tasks}
              columns={taskColumns}
              caption="할 일"
              offset={0}
              total={tasks.length}
              limit={tasks.length || 1}
              onPage={() => undefined}
              empty={<p className="muted">할 일이 없습니다.</p>}
            />
            <form
              className="inline-form"
              onSubmit={(event) => {
                event.preventDefault();
                if (taskPending || !task.title.trim() || !task.repId) return;
                void sendTask("/tasks", "POST", {
                  title: task.title.trim(),
                  dueOn: task.dueOn,
                  repId: task.repId,
                  accountId: task.accountId,
                }).then(
                  (done) =>
                    done && setTask({ ...BLANK_TASK, repId: task.repId }),
                );
              }}
            >
              <Field
                label="할 일"
                value={task.title}
                required
                maxLength={200}
                error={taskErrors.title}
                onChange={(e) => setTask({ ...task, title: e.target.value })}
              />
              <Field
                label="기한"
                type="date"
                value={task.dueOn}
                required
                error={taskErrors.dueOn}
                onChange={(e) => setTask({ ...task, dueOn: e.target.value })}
              />
              <RefSelect
                label="담당"
                value={task.repId}
                rows={reps}
                blank="고르세요"
                error={taskErrors.repId}
                onChange={(repId) => setTask({ ...task, repId })}
              />
              <RefSelect
                label="고객사"
                value={task.accountId}
                rows={accounts}
                blank="없음"
                error={taskErrors.accountId}
                onChange={(accountId) => setTask({ ...task, accountId })}
              />
              <button
                type="submit"
                disabled={
                  taskPending ||
                  !task.title.trim() ||
                  !task.dueOn ||
                  !task.repId
                }
              >
                할 일 추가
              </button>
            </form>
          </section>
        </>
      )}
    </div>
  );
}
