// CRM 화면 공통 (DSN-25): API 경로·타입·문구.
import { useApiLists, useApiSend } from "../shared/hooks";
export { fieldErrors, moduleOff } from "../shared/hooks";

export const CRM = "/api/v1/crm";
export const MODULE_OFF =
  "CRM을 사용하지 않도록 설정했습니다. 내 공간에서 다시 켤 수 있습니다.";

export const useLists = <T extends unknown[]>(paths: string[]) =>
  useApiLists<T>(CRM, paths);
export const useSend = (onDone: () => void) => useApiSend(CRM, onDone);

export type SalesRep = {
  id: number;
  code: string;
  name: string;
  erpEmployeeCode: string | null;
  hrEmployeeCode: string | null;
  isActive: boolean;
};

export type Account = {
  id: number;
  code: string;
  name: string;
  industry: string | null;
  businessNo: string | null;
  address: string | null;
  tags: string | null;
  repId: number | null;
  /** ERP가 "CRM에서 가져오기"로 거래처를 만들면 붙는다. CRM에서 적는 칸이 아니다(Q1). */
  erpPartnerCode: string | null;
  isActive: boolean;
};

export type Contact = {
  id: number;
  accountId: number;
  name: string;
  title: string | null;
  phone: string | null;
  email: string | null;
  isPrimary: boolean;
};

/** 리드의 길. 전환은 고객사를 만들어야 해서 따로 받는다. */
export type LeadStatus =
  "NEW" | "CONTACTED" | "QUALIFIED" | "CONVERTED" | "DISQUALIFIED";
export const LEAD_LABEL: Record<LeadStatus, string> = {
  NEW: "신규",
  CONTACTED: "접촉",
  QUALIFIED: "자격 확인",
  CONVERTED: "전환",
  DISQUALIFIED: "실격",
};
export const LEAD_TONE: Record<LeadStatus, "normal" | "warning" | "issue"> = {
  NEW: "warning",
  CONTACTED: "warning",
  QUALIFIED: "warning",
  CONVERTED: "normal",
  DISQUALIFIED: "issue",
};
/** 다음으로 갈 수 있는 곳. 닫힌 리드는 움직이지 않는다 — 기록이다. */
export const LEAD_NEXT: Record<
  LeadStatus,
  { to: LeadStatus; label: string }[]
> = {
  NEW: [
    { to: "CONTACTED", label: "접촉함" },
    { to: "DISQUALIFIED", label: "실격" },
  ],
  CONTACTED: [
    { to: "QUALIFIED", label: "자격 확인" },
    { to: "DISQUALIFIED", label: "실격" },
  ],
  QUALIFIED: [
    { to: "CONTACTED", label: "접촉으로" },
    { to: "DISQUALIFIED", label: "실격" },
  ],
  CONVERTED: [],
  DISQUALIFIED: [],
};

export type LeadSource =
  "EXHIBITION" | "SEMINAR" | "WEB" | "REFERRAL" | "COLD" | "OTHER";
export const SOURCE_LABEL: Record<LeadSource, string> = {
  EXHIBITION: "전시회",
  SEMINAR: "세미나",
  WEB: "웹",
  REFERRAL: "소개",
  COLD: "콜드",
  OTHER: "기타",
};

export type Lead = {
  id: number;
  leadNo: string;
  companyName: string;
  contactName: string;
  phone: string | null;
  email: string | null;
  source: LeadSource;
  interest: string | null;
  status: LeadStatus;
  closedAt: string | null;
  disqualifyReason: string | null;
  campaignId: number | null;
  campaignName: string | null;
  repId: number | null;
  repCode: string | null;
  repName: string | null;
  convertedAccountId: number | null;
  accountCode: string | null;
  accountName: string | null;
};
