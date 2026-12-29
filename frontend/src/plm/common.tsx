// PLM 화면 공통 (DSN-24): API 경로·타입·문구.
import { useState } from "react";
import { useApiLists, useApiSend } from "../shared/hooks";
import { RefSelect } from "../shared/master";
export { fieldErrors, moduleOff } from "../shared/hooks";

export const PLM = "/api/v1/plm";
export const MODULE_OFF =
  "PLM을 사용하지 않도록 설정했습니다. 내 공간에서 다시 켤 수 있습니다.";

/** 배포(RELEASED)는 ECO만 한다(F23). 화면이 옮길 수 있는 것은 작업 중 ⇄ 검토뿐이다. */
export type RevStatus = "WORKING" | "REVIEW" | "RELEASED" | "OBSOLETE";
export const REV_LABEL: Record<RevStatus, string> = {
  WORKING: "작업 중",
  REVIEW: "검토",
  RELEASED: "배포",
  OBSOLETE: "폐기",
};
export const REV_TONE: Record<RevStatus, "normal" | "warning" | "issue"> = {
  WORKING: "warning",
  REVIEW: "warning",
  RELEASED: "normal",
  OBSOLETE: "issue",
};
export const DRAFT = (status: RevStatus) =>
  status === "WORKING" || status === "REVIEW";

export type DocKind = "DRAWING" | "SPEC" | "STANDARD" | "OTHER";
export const DOC_KIND_LABEL: Record<DocKind, string> = {
  DRAWING: "도면",
  SPEC: "사양서",
  STANDARD: "표준",
  OTHER: "기타",
};

export type PartClass = {
  id: number;
  code: string;
  name: string;
  parentId: number | null;
};
export type Part = {
  id: number;
  partNo: string;
  name: string;
  classId: number | null;
  unit: string;
  isActive: boolean;
};
export type PartRevision = {
  id: number;
  partId: number;
  rev: string;
  status: RevStatus;
  material: string | null;
  unitWeightKg: string | null;
  dimensions: string | null;
  color: string | null;
  surface: string | null;
  specNote: string | null;
  releasedAt: string | null;
  obsoletedAt: string | null;
  ecoNo: string | null;
  bomLineCount: number;
};
export type Document = {
  id: number;
  docNo: string;
  title: string;
  docKind: DocKind;
};
export type DocumentRevision = {
  id: number;
  documentId: number;
  rev: string;
  status: RevStatus;
  description: string | null;
  releasedAt: string | null;
  ecoNo: string | null;
};
/** 문서 연결 고르기용 — 번호·제목까지 붙은 전체 리비전 목록. */
export type DocumentChoice = {
  id: number;
  docNo: string;
  title: string;
  docKind: DocKind;
  rev: string;
  status: RevStatus;
};
export type LinkedDocument = {
  /** 연결 행의 id — 끊을 때 쓴다(문서 리비전 id가 아니다). */
  id: number;
  docNo: string;
  title: string;
  docKind: DocKind;
  rev: string;
  status: RevStatus;
  description: string | null;
  documentRevisionId: number;
};

export const useLists = <T extends unknown[]>(paths: string[]) =>
  useApiLists<T>(PLM, paths);
export const useSend = (onDone: () => void) => useApiSend(PLM, onDone);

// ── E-BOM (PD-03·PD-04) ──────────────────────────────────────────────────────

export type BomSubstitute = {
  id: number;
  bomLineId: number;
  partNo: string;
  name: string;
  priority: number;
  note: string | null;
};
export type BomLine = {
  id: number;
  lineNo: number;
  childPartId: number;
  childPartNo: string;
  childName: string;
  childUnit: string;
  /** 전개가 따라갈 리비전. 비어 있으면 그 자리에서 전개가 멈춘다. */
  childReleasedRev: string | null;
  qty: string;
  unit: string;
  note: string | null;
  substitutes: BomSubstitute[];
};
export type ExplodeRow = {
  /** 전개 경로(`0001.0002`). 행 식별에 쓴다 — 저장된 id가 아니다. */
  id: string;
  level: number;
  partNo: string;
  name: string;
  qty: string;
  unit: string;
  releasedRev: string | null;
  childCount: number;
};
export type Explode = {
  rev: string;
  status: RevStatus;
  maxLevel: number;
  blockedCount: number;
  rows: ExplodeRow[];
};
export type WhereUsed = {
  id: string;
  level: number;
  partNo: string;
  name: string;
  rev: string;
  status: RevStatus;
  qty: string;
  unit: string;
};
export type CompareRow = {
  id: string;
  partNo: string;
  name: string;
  leftQty: string | null;
  rightQty: string | null;
  unit: string;
  change: "ADDED" | "REMOVED" | "CHANGED";
};
export type Compare = {
  left: { rev: string; status: RevStatus };
  right: { rev: string; status: RevStatus };
  rows: CompareRow[];
};
export const CHANGE_LABEL: Record<CompareRow["change"], string> = {
  ADDED: "추가",
  REMOVED: "삭제",
  CHANGED: "수량 변경",
};
export const CHANGE_TONE: Record<
  CompareRow["change"],
  "normal" | "warning" | "issue"
> = { ADDED: "normal", REMOVED: "issue", CHANGED: "warning" };

/** 품목 → 리비전 두 단계 고르기. PD-03·PD-04가 같은 틀을 쓴다. */
export function usePicker() {
  const { data, error } = useLists<[Part[]]>(["/parts?limit=200"]);
  const parts = data?.[0] ?? [];
  const [partId, setPart] = useState<number | null>(null);
  const [revisionId, setRevisionId] = useState<number | null>(null);
  const loaded = useLists<[PartRevision[]]>(
    partId ? [`/parts/${partId}/revisions`] : [],
  );
  const revisions = partId ? (loaded.data?.[0] ?? []) : [];
  return {
    parts,
    /** 품목 목록의 오류. PLM을 꺼 두면 여기서 먼저 드러난다. */
    error,
    partId,
    setPartId: (id: number | null) => {
      setPart(id);
      setRevisionId(null);
    },
    revisions,
    revisionId,
    setRevisionId,
    revision: revisions.find((r) => r.id === revisionId),
    reloadRevisions: loaded.reload,
  };
}

/** 고르기 줄 — 품목과 리비전. 리비전은 글자와 상태를 함께 보여 준다. */
export function PickerBar({
  picker,
  label = "리비전",
}: {
  picker: ReturnType<typeof usePicker>;
  label?: string;
}) {
  return (
    <div className="filter-bar">
      <RefSelect
        label="설계 품목"
        value={picker.partId}
        rows={picker.parts.map((p) => ({
          id: p.id,
          code: p.partNo,
          name: p.name,
        }))}
        blank="고르세요"
        onChange={picker.setPartId}
      />
      <RefSelect
        label={label}
        value={picker.revisionId}
        rows={picker.revisions.map((r) => ({
          id: r.id,
          code: REV_LABEL[r.status],
          name: r.rev,
        }))}
        blank={picker.partId ? "고르세요" : "품목을 먼저 고르세요"}
        onChange={picker.setRevisionId}
      />
    </div>
  );
}

// ── 설계 변경 (PD-06·PD-07) ──────────────────────────────────────────────────

export type EcrStatus = "OPEN" | "ACCEPTED" | "REJECTED";
export const ECR_LABEL: Record<EcrStatus, string> = {
  OPEN: "열림",
  ACCEPTED: "수락",
  REJECTED: "반려",
};
export const ECR_TONE: Record<EcrStatus, "normal" | "warning" | "issue"> = {
  OPEN: "warning",
  ACCEPTED: "normal",
  REJECTED: "issue",
};
export type Ecr = {
  id: number;
  ecrNo: string;
  title: string;
  reason: string;
  requestedBy: string;
  requestedOn: string;
  status: EcrStatus;
  decidedAt: string | null;
  decisionNote: string | null;
  ecoNo: string | null;
};

export type EcoStatus =
  "DRAFT" | "REVIEW" | "APPROVED" | "RELEASED" | "CANCELLED";
export const ECO_LABEL: Record<EcoStatus, string> = {
  DRAFT: "작성 중",
  REVIEW: "검토",
  APPROVED: "승인",
  RELEASED: "배포",
  CANCELLED: "취소",
};
export const ECO_TONE: Record<EcoStatus, "normal" | "warning" | "issue"> = {
  DRAFT: "warning",
  REVIEW: "warning",
  APPROVED: "normal",
  RELEASED: "normal",
  CANCELLED: "issue",
};
/** 다음으로 갈 수 있는 곳. 배포는 승인 뒤에만 — 되돌리기는 승인 전까지다. */
export const ECO_NEXT: Record<EcoStatus, { to: EcoStatus; label: string }[]> = {
  DRAFT: [
    { to: "REVIEW", label: "검토 올리기" },
    { to: "CANCELLED", label: "취소" },
  ],
  REVIEW: [
    { to: "APPROVED", label: "승인" },
    { to: "DRAFT", label: "작성 중으로" },
    { to: "CANCELLED", label: "취소" },
  ],
  APPROVED: [
    { to: "RELEASED", label: "배포" },
    { to: "REVIEW", label: "승인 물리기" },
    { to: "CANCELLED", label: "취소" },
  ],
  RELEASED: [],
  CANCELLED: [],
};
export type Eco = {
  id: number;
  ecoNo: string;
  ecrId: number | null;
  ecrNo: string | null;
  title: string;
  description: string;
  effectiveOn: string | null;
  status: EcoStatus;
  reviewerName: string | null;
  approvedAt: string | null;
  releasedAt: string | null;
  impactNote: string | null;
  cancelReason: string | null;
  itemCount: number;
};
export type EcoItem = {
  id: number;
  partRevisionId: number | null;
  documentRevisionId: number | null;
  changeNote: string | null;
  partNo: string | null;
  partName: string | null;
  partRev: string | null;
  partStatus: RevStatus | null;
  docNo: string | null;
  docTitle: string | null;
  docRev: string | null;
  docStatus: RevStatus | null;
};
export type DraftRevision = {
  id: number;
  kind: "PART" | "DOCUMENT";
  code: string;
  name: string;
  rev: string;
  status: RevStatus;
};
export type EcoDetail = Eco & {
  items: EcoItem[];
  impact: {
    parents: { id: number; partNo: string; name: string; level: number }[];
    /** MES가 꺼져 있으면 null이다 — 0건이 아니라 '모름'이다. */
    workOrders: Record<string, number> | null;
    sourceOff: string | null;
  };
  /** GW 결재 배지. 결재가 없거나 GW가 꺼져 있으면 null이다 — ECO는 그대로 돈다. */
  approval: { documentNo: string; status: string } | null;
};
export type EcoList = {
  rows: Eco[];
  approvals: Record<
    string,
    { documentNo: string; status: string } | null
  > | null;
};

// ── 개발 프로젝트·게이트 (PD-08) ─────────────────────────────────────────────

export type ProjectStatus = "ACTIVE" | "ON_HOLD" | "DONE" | "CANCELLED";
export const PROJECT_LABEL: Record<ProjectStatus, string> = {
  ACTIVE: "진행",
  ON_HOLD: "보류",
  DONE: "완료",
  CANCELLED: "취소",
};
export const PROJECT_TONE: Record<
  ProjectStatus,
  "normal" | "warning" | "issue"
> = {
  ACTIVE: "normal",
  ON_HOLD: "warning",
  DONE: "normal",
  CANCELLED: "issue",
};

export type GateKind = "PLAN" | "DESIGN" | "PROTO" | "MASS";
export const GATE_LABEL: Record<GateKind, string> = {
  PLAN: "기획",
  DESIGN: "설계",
  PROTO: "시작",
  MASS: "양산 승인",
};
export type GateStatus = "OPEN" | "PASSED" | "FAILED";
export const GATE_STATUS_LABEL: Record<GateStatus, string> = {
  OPEN: "열림",
  PASSED: "통과",
  FAILED: "불합격",
};
export const GATE_TONE: Record<GateStatus, "normal" | "warning" | "issue"> = {
  OPEN: "warning",
  PASSED: "normal",
  FAILED: "issue",
};

export type Deliverable = {
  id: number;
  gateId: number;
  seq: number;
  name: string;
  isRequired: boolean;
  doneAt: string | null;
  documentRevisionId: number | null;
  docNo: string | null;
  docTitle: string | null;
  docRev: string | null;
};
export type Gate = {
  id: number;
  projectId: number;
  gateKind: GateKind;
  seq: number;
  plannedOn: string;
  status: GateStatus;
  decidedAt: string | null;
  note: string | null;
  deliverables: Deliverable[];
};
export type Project = {
  id: number;
  projectNo: string;
  name: string;
  targetPartId: number | null;
  targetPartNo: string | null;
  targetPartName: string | null;
  ownerName: string;
  startOn: string;
  targetOn: string;
  status: ProjectStatus;
  passedCount: number;
  /** 아직 통과하지 않은 첫 게이트. 넷 다 통과했으면 null이다. */
  currentGate: GateKind | null;
};
export type ProjectDetail = Project & { gates: Gate[] };

// ── 설계 원가 (PD-09) ────────────────────────────────────────────────────────

export type RollupStatus = "draft" | "confirmed" | "superseded";
export const ROLLUP_LABEL: Record<RollupStatus, string> = {
  draft: "계산",
  confirmed: "확정",
  superseded: "대체됨",
};
export const ROLLUP_TONE: Record<RollupStatus, "normal" | "warning" | "issue"> =
  { draft: "warning", confirmed: "normal", superseded: "issue" };

export type CostLine = {
  id: number;
  partId: number;
  partNo: string;
  name: string;
  unit: string;
  level: number;
  extendedQty: string;
  /** ERP에 단가가 없으면 null이다 — 0원이 아니다. */
  unitCost: string | null;
  cost: string | null;
};
export type CostRollup = {
  id: number;
  partRevisionId: number;
  partId: number;
  partNo: string;
  partName: string;
  rev: string;
  revStatus: RevStatus;
  version: number;
  status: RollupStatus;
  materialCost: string;
  currency: string;
  missingPriceCount: number;
  calculatedAt: string;
  confirmedAt: string | null;
  lineCount: number;
};
export type CostRollupDetail = CostRollup & { lines: CostLine[] };

/** 금액은 천 단위로 끊어 보여 준다. 소수 둘째 자리는 버리지 않고 반올림하지 않는다. */
export const won = (amount: string | null) =>
  amount === null ? "—" : Number(amount).toLocaleString("ko-KR") + "원";

// ── 개요·가져가기 현황 (PD-01·PD-11) ────────────────────────────────────────

export type PlmOverview = {
  month: string;
  partCount: number;
  releasedCount: number;
  draftCount: number;
  documentCount: number;
  openEcrCount: number;
  openEcoCount: number;
  activeProjectCount: number;
  overdueGateCount: number;
  confirmedCostCount: number;
  releasedThisMonth: number;
  releasedEcoThisMonth: number;
  /** 승인까지 끝났는데 아직 배포하지 않은 지시. */
  waitingEcos: {
    ecoNo: string;
    title: string;
    effectiveOn: string | null;
    itemCount: number;
  }[];
};

/** 한 솔루션이 가져간 자리. null이면 안 가져갔거나(칸이 비었거나) 그 솔루션이 꺼져 있다. */
export type TakeawayMark = {
  localCode: string;
  revision: string | null;
  /** 지금 배포 리비전과 같은가. 다르면 옛 리비전을 들고 있는 것이다. */
  current: boolean;
};
export type TakeawayPart = {
  partNo: string;
  name: string;
  rev: string;
  releasedAt: string | null;
  mes: TakeawayMark | null;
  erp: TakeawayMark | null;
  wms: TakeawayMark | null;
  bom: TakeawayMark | null;
};
export type TakeawayEco = {
  ecoNo: string;
  title: string;
  releasedAt: string | null;
  partCount: number;
  noticeCodes: string[];
};
export type Takeaway = {
  /** 꺼진 솔루션. 그 칸은 0이 아니라 '모름'이다. */
  sourceOff: string[];
  parts: TakeawayPart[];
  ecos: TakeawayEco[];
};
