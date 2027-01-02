// W-07 품목·단위 — 목록 + 등록·수정 패널(UI-02 S 패턴, F-05 기준) + MES 품목 가져오기.
// WMS 품목은 WMS가 소유한다(FS-013 D1). 코드는 MES·ERP와 같게 두지만 연결되지 않는다. 완제품만 LOT을 추적한다(D16).
import { useState, type FormEvent } from "react";
import { api, ApiError } from "../shared/api";
import { PlmImport } from "../shared/PlmImport";
import { SourceImport } from "../shared/SourceImport";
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
  fieldErrors,
  ModuleOff,
  moduleOff,
  num,
  PURPOSE_LABEL,
  useLists,
  useSend,
  WMS,
  type Item,
  type Purpose,
} from "./common";

type Draft = {
  itemCode: string;
  name: string;
  baseUnit: string;
  itemClass: Purpose;
  lotTracked: boolean;
  shelfLifeDays: string;
  storageCondition: string;
  safetyStock: string;
  maxStock: string;
  abcClass: "A" | "B" | "C" | "";
  plmPartNo: string;
  plmRevision: string;
  isActive: boolean;
};
type Candidate = {
  itemCode: string;
  name: string;
  baseUnit: string;
  itemClass: Purpose;
};
const EMPTY: Draft = {
  itemCode: "",
  name: "",
  baseUnit: "EA",
  itemClass: "RAW",
  lotTracked: false,
  shelfLifeDays: "",
  storageCondition: "",
  safetyStock: "",
  maxStock: "",
  abcClass: "",
  plmPartNo: "",
  plmRevision: "",
  isActive: true,
};

export function Items() {
  const { data, error, reload } = useLists<[Item[]]>(["/items"]);
  const { send, pending, error: saveError, setError } = useSend(reload);
  const [panel, setPanel] = useState<
    { kind: "item"; id: number | null } | { kind: "import" } | null
  >(null);
  const [draft, setDraft] = useState<Draft>(EMPTY);
  const [initial, setInitial] = useState<Draft>(EMPTY);
  const [conversion, setConversion] = useState({ fromUnit: "", factor: "" });
  const [candidates, setCandidates] = useState<Candidate[]>();
  const [picked, setPicked] = useState<string[]>([]);
  const [importError, setImportError] = useState<unknown>();
  const guard = useDiscardGuard(
    panel?.kind === "item" && JSON.stringify(draft) !== JSON.stringify(initial),
  );
  if (moduleOff(error)) return <ModuleOff />;
  const rows = data?.[0];
  const errors = fieldErrors(saveError);
  const editing =
    panel?.kind === "item" && panel.id
      ? rows?.find((r) => r.id === panel.id)
      : undefined;
  const mesOff =
    importError instanceof ApiError &&
    importError.error.details?.reason === "SOURCE_MODULE_DISABLED";

  function open(row: Item | null) {
    const values: Draft = row
      ? {
          itemCode: row.itemCode,
          name: row.name,
          baseUnit: row.baseUnit,
          itemClass: row.itemClass,
          lotTracked: row.lotTracked ?? false,
          shelfLifeDays:
            row.shelfLifeDays != null ? String(row.shelfLifeDays) : "",
          storageCondition: row.storageCondition ?? "",
          safetyStock: row.safetyStock ?? "",
          maxStock: row.maxStock ?? "",
          abcClass: (row.abcClass ?? "") as "A" | "B" | "C" | "",
          plmPartNo: row.plmPartNo ?? "",
          plmRevision: row.plmRevision ?? "",
          isActive: row.isActive,
        }
      : EMPTY;
    setPanel({ kind: "item", id: row?.id ?? null });
    setDraft(values);
    setInitial(values);
    setConversion({ fromUnit: "", factor: "" });
    setError(undefined);
  }
  async function openImport() {
    setPanel({ kind: "import" });
    setCandidates(undefined);
    setPicked([]);
    setImportError(undefined);
    try {
      const r = await api<Candidate[]>(`${WMS}/lookups/mes-items`);
      setCandidates(r.data);
      setPicked(r.data.map((c) => c.itemCode));
    } catch (e) {
      setImportError(e);
    }
  }
  async function submit(event: FormEvent) {
    event.preventDefault();
    if (panel?.kind === "import") {
      if (await send("/items/import", "POST", { itemCodes: picked }))
        setPanel(null);
      return;
    }
    const payload = {
      name: draft.name,
      lotTracked: draft.lotTracked,
      shelfLifeDays: draft.shelfLifeDays.trim()
        ? Number(draft.shelfLifeDays)
        : null,
      storageCondition: draft.storageCondition.trim() || null,
      safetyStock: draft.safetyStock.trim() || null,
      maxStock: draft.maxStock.trim() || null,
      abcClass: draft.abcClass || null,
      plmPartNo: draft.plmPartNo.trim() || null,
      plmRevision: draft.plmRevision.trim() || null,
    };
    const saved = editing
      ? await send(`/items/${editing.id}`, "PATCH", {
          ...payload,
          isActive: draft.isActive,
        })
      : await send("/items", "POST", {
          ...payload,
          itemCode: draft.itemCode.trim().toUpperCase(),
          baseUnit: draft.baseUnit.trim(),
          itemClass: draft.itemClass,
        });
    if (saved) setPanel(null);
  }

  const columns: Column<Item>[] = [
    { key: "itemCode", label: "코드" },
    {
      key: "id",
      label: "관리",
      render: (r) => (
        <button
          type="button"
          className="link-button"
          aria-pressed={editing?.id === r.id}
          onClick={() => guard.guard(() => open(r))}
        >
          수정
        </button>
      ),
    },
    { key: "name", label: "이름" },
    {
      key: "itemClass",
      label: "분류",
      render: (r) => PURPOSE_LABEL[r.itemClass],
    },
    { key: "baseUnit", label: "기본 단위" },
    {
      key: "lotTracked",
      label: "LOT 추적",
      render: (r) => (r.lotTracked ? "추적" : "—"),
    },
    {
      key: "shelfLifeDays",
      label: "유효기간",
      render: (r) => (r.shelfLifeDays != null ? `${r.shelfLifeDays}일` : "—"),
    },
    {
      key: "safetyStock",
      label: "안전/최대재고",
      render: (r) =>
        r.safetyStock != null || r.maxStock != null
          ? `${r.safetyStock ? num(r.safetyStock) : "0"} / ${r.maxStock ? num(r.maxStock) : "∞"}`
          : "—",
    },
    {
      key: "abcClass",
      label: "ABC",
      render: (r) => r.abcClass ?? "—",
    },
    {
      key: "conversions",
      label: "환산",
      render: (r) =>
        r.conversions.length
          ? r.conversions
              .map((c) => `1 ${c.fromUnit} = ${num(c.factor, 6)} ${r.baseUnit}`)
              .join(" · ")
          : "—",
    },
    {
      key: "isActive",
      label: "사용",
      render: (r) =>
        r.isActive ? (
          <Badge>사용</Badge>
        ) : (
          <Badge tone="warning">사용 안 함</Badge>
        ),
    },
  ];

  return (
    <div className="page-fill">
      <PageTitle
        id="W-07"
        title="품목·단위"
        subtitle="재고로 관리할 원자재·완제품과 단위 환산입니다"
        help="wms/w-07"
        actions={
          <>
            <button
              type="button"
              className="secondary"
              aria-pressed={panel?.kind === "import"}
              onClick={() => guard.guard(() => void openImport())}
            >
              MES 품목 가져오기
            </button>
            <button
              type="button"
              aria-pressed={panel?.kind === "item" && !panel.id}
              onClick={() => guard.guard(() => open(null))}
            >
              품목 등록
            </button>
          </>
        }
      />
      <p className="muted" role="note">
        품목 코드는 MES·ERP와 같게 두면 원천을 반영할 수 있습니다. 코드가 같을
        뿐 세 시스템의 품목은 연결되지 않습니다.
      </p>
      {!panel && <ErrorNotice error={saveError} />}
      <ErrorNotice error={error} retry={reload} />
      {!rows ? (
        !error && <Loading />
      ) : (
        <div className="split-view fill">
          <section className="fill">
            <DataTable
              rows={rows}
              columns={columns}
              caption="품목 목록"
              offset={0}
              total={rows.length}
              limit={rows.length || 1}
              onPage={() => undefined}
              empty={
                <EmptyState
                  reason="품목이 없습니다. MES 품목을 가져오거나 직접 등록하세요."
                  action="MES 품목 가져오기"
                  onAction={() => void openImport()}
                />
              }
            />
          </section>
          {panel?.kind === "import" && (
            <FormPanel
              title="MES 품목 가져오기"
              guard={guard}
              onClose={() => setPanel(null)}
              onSubmit={(e) => void submit(e)}
              actions={
                <>
                  <button
                    type="submit"
                    disabled={pending || !picked.length}
                    aria-busy={pending}
                  >
                    {picked.length}개 가져오기
                  </button>
                  <button
                    type="button"
                    className="secondary"
                    onClick={() => setPanel(null)}
                  >
                    취소
                  </button>
                </>
              }
            >
              <ErrorNotice error={saveError} />
              {mesOff ? (
                <p className="notice" role="note">
                  MES를 사용하지 않도록 설정했습니다. 품목을 직접 등록하세요.
                </p>
              ) : (
                <ErrorNotice error={importError} />
              )}
              {!candidates ? (
                !importError && <Loading />
              ) : candidates.length ? (
                <>
                  <p className="muted">
                    MES 원자재·완제품 중 WMS에 없는 품목입니다. 반제품은 공정
                    안에서만 쓰여 가져오지 않습니다.
                  </p>
                  {candidates.map((c) => (
                    <label key={c.itemCode} className="inline-check">
                      <input
                        type="checkbox"
                        checked={picked.includes(c.itemCode)}
                        onChange={(e) =>
                          setPicked(
                            e.target.checked
                              ? [...picked, c.itemCode]
                              : picked.filter((p) => p !== c.itemCode),
                          )
                        }
                      />
                      {c.itemCode} {c.name} · {PURPOSE_LABEL[c.itemClass]} ·{" "}
                      {c.baseUnit}
                    </label>
                  ))}
                </>
              ) : (
                <p className="muted">
                  가져올 품목이 없습니다. 모두 등록되어 있습니다.
                </p>
              )}
            </FormPanel>
          )}
          {panel?.kind === "item" && (
            <FormPanel
              key={panel.id ?? "new"}
              title={editing ? `${editing.itemCode} 수정` : "품목 등록"}
              guard={guard}
              onClose={() => setPanel(null)}
              onSubmit={(e) => void submit(e)}
              actions={
                <>
                  <button type="submit" disabled={pending} aria-busy={pending}>
                    {editing ? "저장" : "등록"}
                  </button>
                  <button
                    type="button"
                    className="secondary"
                    onClick={() => guard.guard(() => setPanel(null))}
                  >
                    취소
                  </button>
                </>
              }
            >
              <ErrorNotice
                error={Object.keys(errors).length ? undefined : saveError}
              />
              <Field
                label="품목 코드"
                value={draft.itemCode}
                required
                disabled={!!editing}
                maxLength={40}
                error={errors.itemCode}
                onChange={(e) =>
                  setDraft({ ...draft, itemCode: e.target.value.toUpperCase() })
                }
              />
              <Field
                label="이름"
                value={draft.name}
                required
                maxLength={100}
                error={errors.name}
                onChange={(e) => setDraft({ ...draft, name: e.target.value })}
              />
              <div className="field">
                <label htmlFor="wms-item-class">분류</label>
                <select
                  id="wms-item-class"
                  value={draft.itemClass}
                  disabled={!!editing}
                  onChange={(e) => {
                    const nextClass = e.target.value as Purpose;
                    setDraft({
                      ...draft,
                      itemClass: nextClass,
                      lotTracked: editing
                        ? draft.lotTracked
                        : nextClass === "FG"
                          ? true
                          : draft.lotTracked,
                    });
                  }}
                >
                  <option value="RAW">원자재</option>
                  <option value="SEMI">반제품</option>
                  <option value="FG">완제품</option>
                  <option value="MERCH">상품</option>
                  <option value="SUPPLY">부자재</option>
                </select>
              </div>
              <Field
                label="기본 단위"
                value={draft.baseUnit}
                required
                disabled={!!editing}
                maxLength={10}
                error={errors.baseUnit}
                onChange={(e) =>
                  setDraft({ ...draft, baseUnit: e.target.value })
                }
              />
              <label className="inline-check">
                <input
                  type="checkbox"
                  checked={draft.lotTracked}
                  onChange={(e) =>
                    setDraft({ ...draft, lotTracked: e.target.checked })
                  }
                />
                LOT 추적
              </label>
              <div className="field-row">
                <Field
                  label="유효기간 (일)"
                  type="number"
                  min={1}
                  value={draft.shelfLifeDays}
                  error={errors.shelfLifeDays}
                  onChange={(e) =>
                    setDraft({ ...draft, shelfLifeDays: e.target.value })
                  }
                />
                <div className="field">
                  <label htmlFor="wms-abc-class">ABC 등급</label>
                  <select
                    id="wms-abc-class"
                    value={draft.abcClass}
                    onChange={(e) =>
                      setDraft({
                        ...draft,
                        abcClass: e.target.value as "A" | "B" | "C" | "",
                      })
                    }
                  >
                    <option value="">미지정</option>
                    <option value="A">A (중점 관리)</option>
                    <option value="B">B (일반 관리)</option>
                    <option value="C">C (간이 관리)</option>
                  </select>
                </div>
              </div>
              <Field
                label="보관조건"
                value={draft.storageCondition}
                maxLength={60}
                error={errors.storageCondition}
                placeholder="예: 상온 (15~25℃), 냉장 (2~8℃)"
                onChange={(e) =>
                  setDraft({ ...draft, storageCondition: e.target.value })
                }
              />
              <div className="field-row">
                <Field
                  label="안전재고"
                  inputMode="decimal"
                  value={draft.safetyStock}
                  error={errors.safetyStock}
                  onChange={(e) =>
                    setDraft({ ...draft, safetyStock: e.target.value })
                  }
                />
                <Field
                  label="최대재고"
                  inputMode="decimal"
                  value={draft.maxStock}
                  error={errors.maxStock}
                  onChange={(e) =>
                    setDraft({ ...draft, maxStock: e.target.value })
                  }
                />
              </div>
              <div className="field-row">
                <Field
                  label="PLM 품번"
                  value={draft.plmPartNo}
                  maxLength={40}
                  error={errors.plmPartNo}
                  onChange={(e) =>
                    setDraft({ ...draft, plmPartNo: e.target.value })
                  }
                />
                <Field
                  label="PLM 리비전"
                  value={draft.plmRevision}
                  maxLength={10}
                  error={errors.plmRevision}
                  onChange={(e) =>
                    setDraft({ ...draft, plmRevision: e.target.value })
                  }
                />
              </div>
              {editing && (
                <label className="inline-check">
                  <input
                    type="checkbox"
                    checked={draft.isActive}
                    onChange={(e) =>
                      setDraft({ ...draft, isActive: e.target.checked })
                    }
                  />
                  사용
                </label>
              )}
              {editing && (
                <section className="section-block" aria-label="단위 환산">
                  <h3>단위 환산</h3>
                  {editing.conversions.length ? (
                    <ul className="rank-list">
                      {editing.conversions.map((c) => (
                        <li key={c.id}>
                          <span>
                            1 {c.fromUnit} = {num(c.factor, 6)}{" "}
                            {editing.baseUnit}
                          </span>
                          <button
                            type="button"
                            className="link-button"
                            disabled={pending}
                            onClick={() =>
                              void send(
                                `/items/${editing.id}/conversions/${c.id}`,
                                "DELETE",
                              )
                            }
                          >
                            삭제
                          </button>
                        </li>
                      ))}
                    </ul>
                  ) : (
                    <p className="muted">환산이 없습니다.</p>
                  )}
                  <div className="field-row">
                    <Field
                      label="환산 단위"
                      value={conversion.fromUnit}
                      maxLength={10}
                      error={errors.fromUnit}
                      onChange={(e) =>
                        setConversion({
                          ...conversion,
                          fromUnit: e.target.value,
                        })
                      }
                    />
                    <Field
                      label={`계수 (${editing.baseUnit})`}
                      inputMode="decimal"
                      value={conversion.factor}
                      error={errors.factor}
                      onChange={(e) =>
                        setConversion({ ...conversion, factor: e.target.value })
                      }
                    />
                  </div>
                  <button
                    type="button"
                    className="secondary"
                    disabled={
                      pending || !conversion.fromUnit || !conversion.factor
                    }
                    onClick={() =>
                      void send(`/items/${editing.id}/conversions`, "POST", {
                        fromUnit: conversion.fromUnit.trim(),
                        factor: conversion.factor.trim(),
                      }).then(
                        (r) => r && setConversion({ fromUnit: "", factor: "" }),
                      )
                    }
                  >
                    환산 추가
                  </button>
                </section>
              )}
            </FormPanel>
          )}
        </div>
      )}
      <PlmImport
        base="/api/v1/wms"
        note="새 품목은 원자재(LOT 추적 없음)로 들어옵니다 — 완제품은 바꿔 주세요."
        onImported={reload}
      />
      <SourceImport
        base="/api/v1/wms"
        path="/scm-policies"
        importPath="/scm-policy-imports"
        field="codes"
        source="SCM"
        title="SCM에서 가져오기 — 제안 안전재고"
        labels={{
          ref: "품목 코드",
          name: "품목명",
          caption: "제안 안전재고",
          detail: "근거",
        }}
        note={
          <>
            SCM이 수요 변동과 리드타임으로 산정한 안전재고입니다.{" "}
            <strong>안전재고만 옮깁니다</strong> — 재주문점은 WMS에 칸이
            없습니다. SCM이 다시 산정해도 여기 값은 따라가지 않습니다.
          </>
        }
        onImported={reload}
      />
    </div>
  );
}
