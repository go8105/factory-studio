// PLM 화면 공통 (DSN-24): API 경로·타입·문구.
import { useApiLists, useApiSend } from "../shared/hooks";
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
