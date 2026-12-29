// PD-10 부품 분류 — 대·중·소 (UI-03 S 패턴, DSN-24 F05).
// 자기 참조 한 칸으로 깊이를 만든다. 분류는 선택이다 — 없어도 품목은 등록된다.
import { useApiLists } from "../shared/hooks";
import {
  CODE_PATTERN,
  MasterScreen,
  RefSelect,
  nameOf,
  type MasterSpec,
} from "../shared/master";
import { MODULE_OFF, PLM, type PartClass } from "./common";

type Draft = { code: string; name: string; parentId: number | null };

export function Classes() {
  // 상위 분류 고르기용 목록. 저장하면 다시 불러 방금 만든 분류도 고를 수 있다.
  const { data, reload } = useApiLists<[PartClass[]]>(PLM, [
    "/part-classes?limit=200",
  ]);
  const classes = data?.[0];

  const spec: MasterSpec<PartClass, Draft> = {
    id: "PD-10",
    title: "부품 분류",
    subtitle: "설계 품목을 묶는 대·중·소 분류입니다",
    help: "plm/pd-10",
    base: `${PLM}/part-classes`,
    blank: { code: "", name: "", parentId: null },
    onSaved: reload,
    intro: (
      <p role="note" className="muted">
        <strong>분류는 선택입니다.</strong> 상위 분류를 비우면 맨 위 분류가
        됩니다. 품목이나 하위 분류가 걸린 분류는 지울 수 없습니다.
      </p>
    ),
    columns: [
      { key: "code", label: "코드" },
      { key: "name", label: "분류명" },
      {
        key: "parentId",
        label: "상위 분류",
        render: (r) =>
          r.parentId == null ? "맨 위" : nameOf(classes, r.parentId),
      },
    ],
    fields: [
      {
        kind: "text",
        key: "code",
        label: "코드",
        required: true,
        maxLength: 30,
        pattern: CODE_PATTERN,
        title: "영문 대문자·숫자로 시작하는 1~30자",
        upper: true,
      },
      {
        kind: "text",
        key: "name",
        label: "분류명",
        required: true,
        maxLength: 100,
      },
    ],
    extra: (draft, set, errors) => (
      <RefSelect
        label="상위 분류(선택)"
        value={draft.parentId}
        rows={classes}
        blank="맨 위 분류"
        error={errors.parentId}
        note="비우면 맨 위 분류가 됩니다."
        onChange={(parentId) => set({ parentId })}
      />
    ),
    labels: {
      create: "분류 등록",
      caption: "부품 분류",
      emptyReason: "분류가 없습니다. 품목을 묶을 필요가 생기면 등록하세요.",
      editTitle: (row) => `${row.name} 수정`,
      deleted: (row) => `삭제했습니다. ${row.name}`,
      moduleOff: MODULE_OFF,
    },
  };

  return <MasterScreen spec={spec} />;
}
