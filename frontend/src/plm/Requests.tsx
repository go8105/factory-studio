// PD-06 설계 변경 요청 — ECR (DSN-24 F21·Q3).
// **수락 단추는 없다.** 그 요청으로 지시(ECO)를 만들면 수락이다 — 단추 하나를 지우고
// 실제로 다음 일이 일어났을 때만 상태가 바뀌게 했다. 반려만 여기서 누른다.
import { useState, type FormEvent } from "react";
import { Link } from "react-router-dom";
import {
  Badge,
  DataTable,
  EmptyState,
  ErrorNotice,
  Field,
  FormPanel,
  Loading,
  PageTitle,
  useDiscardGuard,
  type Column,
} from "../shared/components";
import {
  ECR_LABEL,
  ECR_TONE,
  MODULE_OFF,
  fieldErrors,
  moduleOff,
  useLists,
  useSend,
  type Ecr,
} from "./common";

const today = () => new Date().toLocaleDateString("sv-SE");
const BLANK = () => ({
  title: "",
  reason: "",
  requestedBy: "",
  requestedOn: today(),
});

export function Requests() {
  const { data, error, reload } = useLists<[Ecr[]]>(["/ecrs"]);
  const { send, pending, error: saveError, setError } = useSend(reload);
  const [panelOpen, setPanelOpen] = useState(false);
  const [create, setCreate] = useState(BLANK);
  const [rejecting, setRejecting] = useState<number>();
  const [note, setNote] = useState("");

  const rows = data?.[0] ?? [];
  const errors = fieldErrors(saveError);
  const dirty = panelOpen && (create.title !== "" || create.reason !== "");
  const guard = useDiscardGuard(dirty);

  if (moduleOff(error))
    return (
      <EmptyState reason={MODULE_OFF} to="/workspace" action="내 공간으로" />
    );

  function close() {
    setPanelOpen(false);
    setCreate(BLANK());
    setError(undefined);
  }

  async function submit(event: FormEvent) {
    event.preventDefault();
    if (pending) return;
    const made = await send("/ecrs", "POST", {
      title: create.title.trim(),
      reason: create.reason.trim(),
      requestedBy: create.requestedBy.trim(),
      requestedOn: create.requestedOn,
    });
    if (made) close();
  }

  const columns: Column<Ecr>[] = [
    { key: "ecrNo", label: "요청 번호" },
    { key: "title", label: "제목" },
    { key: "requestedBy", label: "요청자" },
    { key: "requestedOn", label: "요청일" },
    {
      key: "status",
      label: "상태",
      render: (r) => (
        <Badge tone={ECR_TONE[r.status]}>{ECR_LABEL[r.status]}</Badge>
      ),
    },
    {
      key: "ecoNo",
      label: "지시",
      render: (r) =>
        r.ecoNo ? (
          <Link to="/plm/changes">{r.ecoNo}</Link>
        ) : (
          (r.decisionNote ?? "—")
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
            aria-pressed={rejecting === r.id}
            onClick={() => {
              setRejecting(rejecting === r.id ? undefined : r.id);
              setNote("");
              setError(undefined);
            }}
          >
            반려
          </button>
        ) : (
          "—"
        ),
    },
  ];

  return (
    <div className="page-fill">
      <PageTitle
        id="PD-06"
        title="설계 변경 요청"
        subtitle="무엇을 왜 바꾸려는지 적습니다"
        help="plm/pd-06"
        actions={
          <button
            type="button"
            aria-pressed={panelOpen}
            onClick={() =>
              guard.guard(() => (panelOpen ? close() : setPanelOpen(true)))
            }
          >
            요청 등록
          </button>
        }
      />
      <p className="muted">
        요청 번호는 서버가 셉니다. <strong>수락 단추는 없습니다</strong> — 이
        요청으로 <Link to="/plm/changes">설계 변경 지시</Link>를 만들면 수락으로
        바뀝니다. 하지 않기로 했다면 사유를 적고 반려하세요.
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
                caption="설계 변경 요청"
                offset={0}
                total={rows.length}
                limit={rows.length || 1}
                onPage={() => undefined}
                empty={
                  <EmptyState
                    reason="요청이 없습니다. 바꿀 거리가 생기면 적어 두세요."
                    action="요청 등록"
                    onAction={() => guard.guard(() => setPanelOpen(true))}
                  />
                }
              />
            </div>
            {rejecting != null && (
              <form
                className="inline-form"
                onSubmit={(event) => {
                  event.preventDefault();
                  void send(`/ecrs/${rejecting}/reject`, "POST", {
                    note: note.trim(),
                  }).then(() => setRejecting(undefined));
                }}
              >
                <Field
                  label="반려 사유"
                  value={note}
                  required
                  maxLength={500}
                  error={errors.note}
                  onChange={(e) => setNote(e.target.value)}
                />
                <button type="submit" disabled={pending || !note.trim()}>
                  반려
                </button>
              </form>
            )}
          </section>

          {panelOpen && (
            <FormPanel
              title="요청 등록"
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
                label="사유"
                value={create.reason}
                required
                maxLength={1000}
                placeholder="왜 바꾸려는지 적습니다"
                error={errors.reason}
                onChange={(e) =>
                  setCreate({ ...create, reason: e.target.value })
                }
              />
              <Field
                label="요청자"
                value={create.requestedBy}
                required
                maxLength={60}
                error={errors.requestedBy}
                onChange={(e) =>
                  setCreate({ ...create, requestedBy: e.target.value })
                }
              />
              <Field
                label="요청일"
                type="date"
                value={create.requestedOn}
                required
                error={errors.requestedOn}
                onChange={(e) =>
                  setCreate({ ...create, requestedOn: e.target.value })
                }
              />
            </FormPanel>
          )}
        </div>
      )}
    </div>
  );
}
