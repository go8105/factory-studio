// PD-03 E-BOM 편집 — 구성과 대체 부품 (DSN-24 F11·F14).
// **하위는 리비전이 아니라 품목이다.** 전개할 때 그 품목의 배포 리비전을 따라간다.
// 줄 번호와 대체품 우선순위는 서버가 센다. 배포한 리비전의 구성은 불변이다.
import { useState, type FormEvent } from "react";
import {
  Badge,
  DataTable,
  EmptyState,
  ErrorNotice,
  Field,
  PageTitle,
  type Column,
} from "../shared/components";
import { RefSelect } from "../shared/master";
import {
  DRAFT,
  MODULE_OFF,
  PickerBar,
  REV_LABEL,
  REV_TONE,
  fieldErrors,
  moduleOff,
  useLists,
  usePicker,
  useSend,
  type BomLine,
} from "./common";

export function Bom() {
  const picker = usePicker();
  const revisionId = picker.revisionId;
  const { data, error, reload } = useLists<[BomLine[]]>(
    revisionId ? [`/part-revisions/${revisionId}/bom`] : [],
  );
  const { send, pending, error: saveError, deleteButtons } = useSend(reload);
  const [child, setChild] = useState<number | null>(null);
  const [qty, setQty] = useState("1");
  const [subFor, setSubFor] = useState<number>();
  const [subPart, setSubPart] = useState<number | null>(null);

  const lines = revisionId ? (data?.[0] ?? []) : [];
  const errors = fieldErrors(saveError);
  const editable = !!picker.revision && DRAFT(picker.revision.status);

  if (moduleOff(error))
    return (
      <EmptyState reason={MODULE_OFF} to="/workspace" action="내 공간으로" />
    );

  async function addLine(event: FormEvent) {
    event.preventDefault();
    if (pending || child == null || !revisionId) return;
    const done = await send(`/part-revisions/${revisionId}/bom`, "POST", {
      childPartId: child,
      qty: qty.trim(),
    });
    if (done) {
      setChild(null);
      setQty("1");
    }
  }

  async function addSubstitute(event: FormEvent) {
    event.preventDefault();
    if (pending || subPart == null || subFor == null) return;
    const done = await send(`/bom-lines/${subFor}/substitutes`, "POST", {
      substitutePartId: subPart,
    });
    if (done) {
      setSubPart(null);
      setSubFor(undefined);
    }
  }

  const columns: Column<BomLine>[] = [
    { key: "lineNo", label: "행" },
    { key: "childPartNo", label: "하위 부품" },
    { key: "childName", label: "품명" },
    {
      key: "qty",
      label: "수량",
      render: (r) => `${r.qty} ${r.unit}`,
    },
    {
      key: "childReleasedRev",
      label: "하위 배포본",
      render: (r) =>
        r.childReleasedRev ? (
          <Badge tone="normal">{r.childReleasedRev}</Badge>
        ) : (
          <Badge tone="warning">없음</Badge>
        ),
    },
    {
      key: "substitutes",
      label: "대체 부품",
      render: (r) =>
        r.substitutes.length
          ? r.substitutes.map((s) => `${s.priority}. ${s.partNo}`).join(" · ")
          : "—",
    },
    {
      key: "id",
      label: "",
      render: (r) =>
        editable ? (
          <>
            <button
              type="button"
              className="link-button"
              aria-pressed={subFor === r.id}
              onClick={() => {
                setSubFor(subFor === r.id ? undefined : r.id);
                setSubPart(null);
              }}
            >
              대체품
            </button>{" "}
            {r.substitutes.map((s) => (
              <span key={s.id}>
                {deleteButtons(`sub-${s.id}`, `/substitutes/${s.id}`)}{" "}
              </span>
            ))}
            {deleteButtons(`line-${r.id}`, `/bom-lines/${r.id}`)}
          </>
        ) : (
          "—"
        ),
    },
  ];

  return (
    <div className="page-fill">
      <PageTitle
        id="PD-03"
        title="E-BOM 편집"
        subtitle="리비전의 구성과 설계 승인 대체 부품을 적습니다"
        help="plm/pd-03"
      />
      <p className="muted">
        <strong>하위는 리비전이 아니라 품목입니다.</strong> 전개할 때 그 품목의
        배포 리비전을 따라갑니다 — 하위 배포본이 없으면 전개가 그 자리에서
        멈춥니다. 행 번호와 대체품 우선순위는 서버가 셉니다. 배포한 리비전의
        구성은 바꿀 수 없습니다.
      </p>
      <PickerBar picker={picker} />
      <ErrorNotice error={Object.keys(errors).length ? undefined : saveError} />
      <ErrorNotice error={error} retry={reload} />

      {!revisionId ? (
        <EmptyState
          reason="품목과 리비전을 고르면 구성이 보입니다."
          to="/plm/parts"
          action="설계 품목으로"
        />
      ) : (
        <>
          {!editable && picker.revision && (
            <p role="note" className="muted">
              <Badge tone={REV_TONE[picker.revision.status]}>
                {REV_LABEL[picker.revision.status]}
              </Badge>{" "}
              배포한 리비전이라 읽기만 합니다. 바꾸려면 새 리비전을 만드세요.
            </p>
          )}
          <div className="section-block">
            <DataTable
              rows={lines}
              columns={columns}
              caption="E-BOM 구성"
              offset={0}
              total={lines.length}
              limit={lines.length || 1}
              onPage={() => undefined}
              empty={
                <p className="muted">구성이 없습니다. 하위 부품을 넣으세요.</p>
              }
            />
          </div>

          {editable && (
            <form className="inline-form" onSubmit={(e) => void addLine(e)}>
              <RefSelect
                label="하위 부품"
                value={child}
                rows={picker.parts
                  .filter((p) => p.id !== picker.partId)
                  .map((p) => ({ id: p.id, code: p.partNo, name: p.name }))}
                blank="고르세요"
                error={errors.childPartId}
                onChange={setChild}
              />
              <Field
                label="수량"
                value={qty}
                required
                maxLength={19}
                error={errors.qty}
                onChange={(e) => setQty(e.target.value)}
              />
              <button type="submit" disabled={pending || child == null}>
                구성 넣기
              </button>
            </form>
          )}

          {editable && subFor != null && (
            <form
              className="inline-form"
              onSubmit={(e) => void addSubstitute(e)}
            >
              <RefSelect
                label={`${lines.find((l) => l.id === subFor)?.childPartNo ?? ""} 대체 부품`}
                value={subPart}
                rows={picker.parts
                  .filter(
                    (p) =>
                      p.id !== lines.find((l) => l.id === subFor)?.childPartId,
                  )
                  .map((p) => ({ id: p.id, code: p.partNo, name: p.name }))}
                blank="고르세요"
                error={errors.substitutePartId}
                note="우선순위는 넣는 차례대로 붙습니다."
                onChange={setSubPart}
              />
              <button type="submit" disabled={pending || subPart == null}>
                대체품 넣기
              </button>
            </form>
          )}
        </>
      )}
    </div>
  );
}
