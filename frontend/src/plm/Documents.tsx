// PD-05 도면·문서 대장 — 번호·리비전·상태 (DSN-24 F04, Q2).
// **파일은 올리지 않는다**(Q2) — 번호·제목·설명만 적는 대장이다.
// 배포는 ECO가 한다(F23). 여기서 옮길 수 있는 것은 작업 중 ⇄ 검토뿐이다.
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
import { CODE_PATTERN } from "../shared/master";
import {
  DOC_KIND_LABEL,
  DRAFT,
  MODULE_OFF,
  REV_LABEL,
  REV_TONE,
  fieldErrors,
  moduleOff,
  useLists,
  useSend,
  type DocKind,
  type Document,
  type DocumentRevision,
} from "./common";

const BLANK = { docNo: "", title: "", docKind: "DRAWING" as DocKind };

export function Documents() {
  const [selectedId, setSelectedId] = useState<number>();
  const { data, error, reload } = useLists<[Document[], DocumentRevision[]]>([
    "/documents?limit=200",
    selectedId ? `/documents/${selectedId}/revisions` : "/document-revisions",
  ]);
  const {
    send,
    pending,
    error: saveError,
    setError,
    deleteButtons,
  } = useSend(reload);
  const [panelOpen, setPanelOpen] = useState(false);
  const [create, setCreate] = useState(BLANK);
  const [note, setNote] = useState("");

  const [documents, revisions] = data ?? [undefined, []];
  const selected = documents?.find((d) => d.id === selectedId);
  const rows = selected ? revisions : [];
  const errors = fieldErrors(saveError);
  const dirty = panelOpen && (create.docNo !== "" || create.title !== "");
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
    const made = await send<Document>("/documents", "POST", {
      docNo: create.docNo.trim().toUpperCase(),
      title: create.title.trim(),
      docKind: create.docKind,
    });
    if (made) {
      close();
      setSelectedId(made.id);
    }
  }

  const columns: Column<Document>[] = [
    { key: "docNo", label: "문서 번호" },
    { key: "title", label: "제목" },
    {
      key: "docKind",
      label: "종류",
      render: (r) => DOC_KIND_LABEL[r.docKind],
    },
    {
      key: "id",
      label: "관리",
      render: (r) => (
        <button
          type="button"
          className="link-button"
          aria-pressed={r.id === selectedId}
          onClick={() => setSelectedId(r.id === selectedId ? undefined : r.id)}
        >
          리비전
        </button>
      ),
    },
  ];
  const revColumns: Column<DocumentRevision>[] = [
    { key: "rev", label: "리비전" },
    {
      key: "status",
      label: "상태",
      render: (r) => (
        <Badge tone={REV_TONE[r.status]}>{REV_LABEL[r.status]}</Badge>
      ),
    },
    { key: "description", label: "설명", render: (r) => r.description ?? "—" },
    { key: "ecoNo", label: "배포 ECO", render: (r) => r.ecoNo ?? "—" },
    {
      key: "id",
      label: "",
      render: (r) =>
        DRAFT(r.status) ? (
          <>
            <button
              type="button"
              className="link-button"
              disabled={pending}
              onClick={() =>
                void send(`/document-revisions/${r.id}/move`, "POST", {
                  to: r.status === "WORKING" ? "REVIEW" : "WORKING",
                })
              }
            >
              {r.status === "WORKING" ? "검토로" : "작업 중으로"}
            </button>{" "}
            {deleteButtons(`rev-${r.id}`, `/document-revisions/${r.id}`)}
          </>
        ) : (
          "—"
        ),
    },
  ];

  return (
    <div className="page-fill">
      <PageTitle
        id="PD-05"
        title="도면·문서 대장"
        subtitle="도면·사양서·표준 문서의 번호와 리비전을 적습니다"
        help="plm/pd-05"
        actions={
          <button
            type="button"
            aria-pressed={panelOpen}
            onClick={() =>
              guard.guard(() => (panelOpen ? close() : setPanelOpen(true)))
            }
          >
            문서 등록
          </button>
        }
      />
      <p className="muted">
        <strong>파일은 올리지 않습니다.</strong> 번호·제목·설명만 적는 대장이고,
        실제 도면은 사내 문서 시스템에 둡니다. 리비전을 <strong>배포</strong>
        하는 것은 설계 변경(ECO)이며 여기서는 작업 중과 검토 사이에서만
        옮깁니다.
      </p>
      <ErrorNotice error={Object.keys(errors).length ? undefined : saveError} />
      <ErrorNotice error={error} retry={reload} />
      {!documents ? (
        !error && <Loading />
      ) : (
        <div className="split-view fill">
          <section className="fill">
            <div className="section-block">
              <DataTable
                rows={documents}
                columns={columns}
                caption="문서 대장"
                offset={0}
                total={documents.length}
                limit={documents.length || 1}
                onPage={() => undefined}
                empty={
                  <EmptyState
                    reason="문서가 없습니다. 도면 번호부터 등록하세요."
                    action="문서 등록"
                    onAction={() => guard.guard(() => setPanelOpen(true))}
                  />
                }
              />
            </div>
          </section>

          {selected && (
            <DetailPanel
              title={`${selected.docNo} 리비전`}
              onClose={() => setSelectedId(undefined)}
              actions={
                <button
                  type="button"
                  disabled={pending}
                  onClick={() =>
                    void send(`/documents/${selected.id}/revisions`, "POST")
                  }
                >
                  새 리비전
                </button>
              }
            >
              <p className="muted">{selected.title}</p>
              <DataTable
                rows={rows}
                columns={revColumns}
                caption={`${selected.docNo} 리비전`}
                offset={0}
                total={rows.length}
                limit={rows.length || 1}
                onPage={() => undefined}
                empty={
                  <p className="muted">
                    리비전이 없습니다. 새 리비전을 만드세요.
                  </p>
                }
              />
              {rows.some((r) => DRAFT(r.status)) && (
                <form
                  className="inline-form"
                  onSubmit={(event) => {
                    event.preventDefault();
                    const draft = rows.find((r) => DRAFT(r.status))!;
                    void send(`/document-revisions/${draft.id}`, "PATCH", {
                      description: note.trim() || null,
                    }).then(() => setNote(""));
                  }}
                >
                  <Field
                    label="설명(작업 중 리비전)"
                    value={note}
                    maxLength={500}
                    placeholder="무엇이 바뀌었는지 적습니다"
                    error={errors.description}
                    onChange={(e) => setNote(e.target.value)}
                  />
                  <button type="submit" disabled={pending}>
                    설명 저장
                  </button>
                </form>
              )}
            </DetailPanel>
          )}

          {panelOpen && (
            <FormPanel
              title="문서 등록"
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
                label="문서 번호"
                value={create.docNo}
                required
                maxLength={30}
                pattern={CODE_PATTERN}
                title="영문 대문자·숫자로 시작하는 1~30자"
                placeholder="예: DWG-0001"
                error={errors.docNo}
                onChange={(e) =>
                  setCreate({ ...create, docNo: e.target.value.toUpperCase() })
                }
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
              <div className="field">
                <label htmlFor="doc-kind">종류</label>
                <select
                  id="doc-kind"
                  value={create.docKind}
                  onChange={(e) =>
                    setCreate({ ...create, docKind: e.target.value as DocKind })
                  }
                >
                  {Object.entries(DOC_KIND_LABEL).map(([value, label]) => (
                    <option key={value} value={value}>
                      {label}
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
