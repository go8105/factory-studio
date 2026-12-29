// PD-02 설계 품목·리비전 — 사양과 문서 (DSN-24 F01~F03).
// **부품 번호가 다른 솔루션 품목 코드의 원천이다**(Q1). 사양 속성은 품목이 아니라 리비전에 붙는다.
// 배포는 설계 변경(ECO)이 한다(F23) — 여기서는 작업 중 ⇄ 검토까지다. BOM 탭은 1d에서 붙는다.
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
import { CODE_PATTERN, RefSelect, nameOf } from "../shared/master";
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
  type DocumentChoice,
  type LinkedDocument,
  type Part,
  type PartClass,
  type PartRevision,
} from "./common";

const BLANK = {
  partNo: "",
  name: "",
  unit: "EA",
  classId: null as number | null,
};
const SPEC_FIELDS = [
  { key: "material", label: "재질", max: 60 },
  { key: "dimensions", label: "치수", max: 100 },
  { key: "color", label: "색상", max: 30 },
  { key: "surface", label: "표면 처리", max: 60 },
] as const;
type Spec = Record<string, string>;

const toSpec = (r: PartRevision): Spec => ({
  material: r.material ?? "",
  unitWeightKg: r.unitWeightKg ?? "",
  dimensions: r.dimensions ?? "",
  color: r.color ?? "",
  surface: r.surface ?? "",
  specNote: r.specNote ?? "",
});

export function Parts() {
  const [selectedId, setSelectedId] = useState<number>();
  const [revisionId, setRevisionId] = useState<number>();
  const [panelOpen, setPanelOpen] = useState(false);
  const [create, setCreate] = useState(BLANK);
  const [spec, setSpec] = useState<Spec>({});
  const [pickDoc, setPickDoc] = useState<number | null>(null);

  const { data, error, reload } = useLists<
    [Part[], PartClass[], DocumentChoice[]]
  >(["/parts?limit=200", "/part-classes?limit=200", "/document-revisions"]);
  const revisions = useLists<[PartRevision[]]>(
    selectedId ? [`/parts/${selectedId}/revisions`] : [],
  );
  const links = useLists<[LinkedDocument[]]>(
    revisionId ? [`/part-revisions/${revisionId}/documents`] : [],
  );
  const reloadAll = () => {
    reload();
    revisions.reload();
    links.reload();
  };
  const {
    send,
    pending,
    error: saveError,
    setError,
    deleteButtons,
  } = useSend(reloadAll);

  const [parts, classes, choices] = data ?? [undefined, [], []];
  const revs = revisions.data?.[0] ?? [];
  const linked = links.data?.[0] ?? [];
  const selected = parts?.find((p) => p.id === selectedId);
  const revision = revs.find((r) => r.id === revisionId);
  const errors = fieldErrors(saveError);
  const dirty = panelOpen && (create.partNo !== "" || create.name !== "");
  const guard = useDiscardGuard(dirty);

  if (moduleOff(error))
    return (
      <EmptyState reason={MODULE_OFF} to="/workspace" action="내 공간으로" />
    );

  function choose(part: Part | undefined) {
    setSelectedId(part?.id);
    setRevisionId(undefined);
    setSpec({});
    setError(undefined);
  }

  function chooseRevision(r: PartRevision) {
    setRevisionId(r.id === revisionId ? undefined : r.id);
    setSpec(toSpec(r));
    setError(undefined);
  }

  function close() {
    setPanelOpen(false);
    setCreate(BLANK);
    setError(undefined);
  }

  async function submit(event: FormEvent) {
    event.preventDefault();
    if (pending) return;
    const made = await send<Part>("/parts", "POST", {
      partNo: create.partNo.trim().toUpperCase(),
      name: create.name.trim(),
      unit: create.unit.trim(),
      classId: create.classId,
    });
    if (made) {
      close();
      choose(made);
    }
  }

  const columns: Column<Part>[] = [
    { key: "partNo", label: "부품 번호" },
    { key: "name", label: "품명" },
    {
      key: "classId",
      label: "분류",
      render: (r) => (r.classId == null ? "—" : nameOf(classes, r.classId)),
    },
    { key: "unit", label: "단위" },
    {
      key: "isActive",
      label: "사용",
      render: (r) => (
        <Badge tone={r.isActive ? "normal" : "warning"}>
          {r.isActive ? "사용" : "사용 안 함"}
        </Badge>
      ),
    },
    {
      key: "id",
      label: "관리",
      render: (r) => (
        <button
          type="button"
          className="link-button"
          aria-pressed={r.id === selectedId}
          onClick={() => choose(r.id === selectedId ? undefined : r)}
        >
          리비전
        </button>
      ),
    },
  ];
  const revColumns: Column<PartRevision>[] = [
    {
      key: "rev",
      label: "리비전",
      render: (r) => (
        <button
          type="button"
          className="link-button"
          aria-pressed={r.id === revisionId}
          onClick={() => chooseRevision(r)}
        >
          {r.rev}
        </button>
      ),
    },
    {
      key: "status",
      label: "상태",
      render: (r) => (
        <Badge tone={REV_TONE[r.status]}>{REV_LABEL[r.status]}</Badge>
      ),
    },
    { key: "material", label: "재질", render: (r) => r.material ?? "—" },
    { key: "bomLineCount", label: "BOM 줄" },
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
                void send(`/part-revisions/${r.id}/move`, "POST", {
                  to: r.status === "WORKING" ? "REVIEW" : "WORKING",
                })
              }
            >
              {r.status === "WORKING" ? "검토로" : "작업 중으로"}
            </button>{" "}
            {deleteButtons(`rev-${r.id}`, `/part-revisions/${r.id}`)}
          </>
        ) : (
          "—"
        ),
    },
  ];
  const linkColumns: Column<LinkedDocument>[] = [
    { key: "docNo", label: "문서" },
    { key: "title", label: "제목" },
    { key: "rev", label: "리비전" },
    { key: "docKind", label: "종류", render: (r) => DOC_KIND_LABEL[r.docKind] },
    {
      key: "id",
      label: "",
      render: (r) =>
        revision && DRAFT(revision.status) ? (
          <button
            type="button"
            className="link-button"
            disabled={pending}
            onClick={() =>
              void send(
                `/part-revisions/${revision.id}/documents/${r.id}`,
                "DELETE",
              )
            }
          >
            연결 끊기
          </button>
        ) : (
          "—"
        ),
    },
  ];

  return (
    <div className="page-fill">
      <PageTitle
        id="PD-02"
        title="설계 품목·리비전"
        subtitle="부품 번호와 리비전별 사양·문서를 관리합니다"
        help="plm/pd-02"
        actions={
          <button
            type="button"
            aria-pressed={panelOpen}
            onClick={() =>
              guard.guard(() => (panelOpen ? close() : setPanelOpen(true)))
            }
          >
            품목 등록
          </button>
        }
      />
      <p className="muted">
        <strong>부품 번호가 다른 솔루션 품목 코드의 원천입니다.</strong>{" "}
        재질·중량 같은 사양은 품목이 아니라 <strong>리비전</strong>에 붙습니다.
        리비전 글자는 서버가 A·B·C…로 셉니다. 배포는 설계 변경(ECO)이 하므로
        여기서는 작업 중과 검토 사이에서만 옮깁니다.
      </p>
      <ErrorNotice error={Object.keys(errors).length ? undefined : saveError} />
      <ErrorNotice error={error} retry={reload} />
      {!parts ? (
        !error && <Loading />
      ) : (
        <div className="split-view fill">
          <section className="fill">
            <div className="section-block">
              <DataTable
                rows={parts}
                columns={columns}
                caption="설계 품목"
                offset={0}
                total={parts.length}
                limit={parts.length || 1}
                onPage={() => undefined}
                empty={
                  <EmptyState
                    reason="설계 품목이 없습니다. 부품 번호부터 등록하세요."
                    action="품목 등록"
                    onAction={() => guard.guard(() => setPanelOpen(true))}
                  />
                }
              />
            </div>
          </section>

          {selected && (
            <DetailPanel
              wide
              title={`${selected.partNo} ${selected.name}`}
              onClose={() => choose(undefined)}
              actions={
                <button
                  type="button"
                  disabled={pending}
                  onClick={() =>
                    void send(`/parts/${selected.id}/revisions`, "POST")
                  }
                >
                  새 리비전
                </button>
              }
            >
              <DataTable
                rows={revs}
                columns={revColumns}
                caption={`${selected.partNo} 리비전`}
                offset={0}
                total={revs.length}
                limit={revs.length || 1}
                onPage={() => undefined}
                empty={
                  <p className="muted">
                    리비전이 없습니다. 새 리비전을 만드세요.
                  </p>
                }
              />

              {revision && (
                <section className="section-block" aria-label="사양">
                  <div className="section-heading">
                    <h2>{revision.rev} 사양</h2>
                  </div>
                  {!DRAFT(revision.status) ? (
                    <p className="muted">
                      배포한 리비전은 고칠 수 없습니다. 바꾸려면 새 리비전을
                      만드세요.
                    </p>
                  ) : (
                    <form
                      onSubmit={(event) => {
                        event.preventDefault();
                        const body: Record<string, string | null> = {};
                        for (const key of Object.keys(spec))
                          body[key] = spec[key].trim() || null;
                        void send(
                          `/part-revisions/${revision.id}`,
                          "PATCH",
                          body,
                        );
                      }}
                    >
                      {SPEC_FIELDS.map((f) => (
                        <Field
                          key={f.key}
                          label={f.label}
                          value={spec[f.key] ?? ""}
                          maxLength={f.max}
                          error={errors[f.key]}
                          onChange={(e) =>
                            setSpec({ ...spec, [f.key]: e.target.value })
                          }
                        />
                      ))}
                      <Field
                        label="단위 중량(kg)"
                        value={spec.unitWeightKg ?? ""}
                        maxLength={13}
                        placeholder="예: 0.0450"
                        error={errors.unitWeightKg}
                        onChange={(e) =>
                          setSpec({ ...spec, unitWeightKg: e.target.value })
                        }
                      />
                      <Field
                        label="사양 메모"
                        value={spec.specNote ?? ""}
                        maxLength={500}
                        error={errors.specNote}
                        onChange={(e) =>
                          setSpec({ ...spec, specNote: e.target.value })
                        }
                      />
                      <button type="submit" disabled={pending}>
                        사양 저장
                      </button>
                    </form>
                  )}
                </section>
              )}

              {revision && (
                <section className="section-block" aria-label="문서">
                  <div className="section-heading">
                    <h2>{revision.rev} 문서</h2>
                  </div>
                  <DataTable
                    rows={linked}
                    columns={linkColumns}
                    caption={`${revision.rev} 연결 문서`}
                    offset={0}
                    total={linked.length}
                    limit={linked.length || 1}
                    onPage={() => undefined}
                    empty={
                      <p className="muted">
                        걸린 문서가 없습니다. PD-05에서 만든 문서 리비전을
                        고르세요.
                      </p>
                    }
                  />
                  {DRAFT(revision.status) && (
                    <form
                      className="inline-form"
                      onSubmit={(event) => {
                        event.preventDefault();
                        if (pickDoc == null) return;
                        void send(
                          `/part-revisions/${revision.id}/documents`,
                          "POST",
                          { documentRevisionId: pickDoc },
                        ).then(() => setPickDoc(null));
                      }}
                    >
                      <RefSelect
                        label="문서 리비전 걸기"
                        value={pickDoc}
                        rows={choices.map((c) => ({
                          id: c.id,
                          code: c.rev,
                          name: `${c.docNo} ${c.title}`,
                        }))}
                        blank="고르세요"
                        error={errors.documentRevisionId}
                        onChange={setPickDoc}
                      />
                      <button
                        type="submit"
                        disabled={pending || pickDoc == null}
                      >
                        걸기
                      </button>
                    </form>
                  )}
                </section>
              )}
            </DetailPanel>
          )}

          {panelOpen && (
            <FormPanel
              title="품목 등록"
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
                label="부품 번호"
                value={create.partNo}
                required
                maxLength={30}
                pattern={CODE_PATTERN}
                title="영문 대문자·숫자로 시작하는 1~30자"
                placeholder="예: PT-0001"
                error={errors.partNo}
                onChange={(e) =>
                  setCreate({ ...create, partNo: e.target.value.toUpperCase() })
                }
              />
              <Field
                label="품명"
                value={create.name}
                required
                maxLength={200}
                error={errors.name}
                onChange={(e) => setCreate({ ...create, name: e.target.value })}
              />
              <Field
                label="단위"
                value={create.unit}
                required
                maxLength={10}
                error={errors.unit}
                onChange={(e) => setCreate({ ...create, unit: e.target.value })}
              />
              <RefSelect
                label="분류(선택)"
                value={create.classId}
                rows={classes}
                blank="분류 없음"
                error={errors.classId}
                onChange={(classId) => setCreate({ ...create, classId })}
              />
            </FormPanel>
          )}
        </div>
      )}
    </div>
  );
}
