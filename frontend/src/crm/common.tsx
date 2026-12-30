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

// ── 영업 기회·파이프라인 (CR-04·CR-05) ──────────────────────────────────────

export type Stage =
  | "DISCOVERY"
  | "QUALIFY"
  | "PROPOSAL"
  | "QUOTE"
  | "NEGOTIATION"
  | "WON"
  | "LOST";
export const STAGE_LABEL: Record<Stage, string> = {
  DISCOVERY: "발굴",
  QUALIFY: "자격",
  PROPOSAL: "제안",
  QUOTE: "견적",
  NEGOTIATION: "협상",
  WON: "수주",
  LOST: "실주",
};
export const STAGE_TONE: Record<Stage, "normal" | "warning" | "issue"> = {
  DISCOVERY: "warning",
  QUALIFY: "warning",
  PROPOSAL: "warning",
  QUOTE: "warning",
  NEGOTIATION: "warning",
  WON: "normal",
  LOST: "issue",
};
/** 열린 다섯 단계. 이 사이는 자유롭게 오간다(칸반). */
export const OPEN_STAGES: Stage[] = [
  "DISCOVERY",
  "QUALIFY",
  "PROPOSAL",
  "QUOTE",
  "NEGOTIATION",
];
/** 단계 기본 확률(Q3). 단계를 옮기면 이 값으로 돌아간다. */
export const STAGE_PROBABILITY: Record<Stage, number> = {
  DISCOVERY: 10,
  QUALIFY: 20,
  PROPOSAL: 40,
  QUOTE: 60,
  NEGOTIATION: 80,
  WON: 100,
  LOST: 0,
};

export type LostReason =
  "PRICE" | "SPEC" | "DELIVERY" | "COMPETITOR" | "CANCELLED" | "OTHER";
export const LOST_LABEL: Record<LostReason, string> = {
  PRICE: "가격",
  SPEC: "사양",
  DELIVERY: "납기",
  COMPETITOR: "경쟁사",
  CANCELLED: "고객 취소",
  OTHER: "기타",
};

export type Opportunity = {
  id: number;
  oppNo: string;
  title: string;
  stage: Stage;
  probability: number;
  amount: string;
  currency: string;
  expectedCloseOn: string;
  competitor: string | null;
  lostReason: LostReason | null;
  /** 수주는 ERP 수주 번호가 있어야 성립한다(DB CHECK). */
  erpOrderNo: string | null;
  closedAt: string | null;
  accountId: number;
  accountCode: string;
  accountName: string;
  erpPartnerCode: string | null;
  repId: number;
  repCode: string;
  repName: string;
  campaignId: number | null;
  campaignName: string | null;
  itemCount: number;
  /** 열린 견적 요청 번호. 기회당 하나다. */
  openRequestNo: string | null;
  stageSince: string | null;
};
export type OpportunityItem = {
  id: number;
  lineNo: number;
  itemCode: string;
  itemName: string;
  qty: string;
  targetPrice: string | null;
};
export type StageHistory = {
  id: number;
  fromStage: Stage | null;
  toStage: Stage;
  changedAt: string;
};
export type QuoteRequest = {
  id: number;
  requestNo: string;
  requestedAt: string;
  note: string | null;
  status: "OPEN" | "CANCELLED";
  cancelledAt: string | null;
  lineCount: number;
};
export type OpportunityDetail = Opportunity & {
  items: OpportunityItem[];
  history: StageHistory[];
  requests: QuoteRequest[];
};
export type PipelineRow = Opportunity & {
  /** 그 단계에 머문 날수. 이력이 없으면 null이다. */
  stageDays: number | null;
  stale: boolean;
};
export type Pipeline = {
  month: string | null;
  staleDays: number;
  stages: { stage: Stage; probability: number; rows: PipelineRow[] }[];
};

/** 금액은 천 단위로 끊어 보여 준다. */
export const won = (amount: string | null) =>
  amount === null ? "—" : Number(amount).toLocaleString("ko-KR") + "원";

// ── 활동·할 일·문의·캠페인 (CR-06·CR-07·CR-08) ──────────────────────────────

export type ActivityKind = "VISIT" | "CALL" | "MAIL" | "MEETING";
export const ACTIVITY_LABEL: Record<ActivityKind, string> = {
  VISIT: "방문",
  CALL: "전화",
  MAIL: "메일",
  MEETING: "회의",
};
export type Activity = {
  id: number;
  kind: ActivityKind;
  subject: string;
  note: string | null;
  result: string | null;
  occurredAt: string;
  repId: number;
  repName: string;
  accountId: number | null;
  accountCode: string | null;
  accountName: string | null;
  opportunityId: number | null;
  oppNo: string | null;
  oppTitle: string | null;
  leadId: number | null;
  leadNo: string | null;
  leadCompany: string | null;
};

export type TaskStatus = "OPEN" | "DONE" | "CANCELLED";
export const TASK_LABEL: Record<TaskStatus, string> = {
  OPEN: "남음",
  DONE: "끝남",
  CANCELLED: "취소",
};
export const TASK_TONE: Record<TaskStatus, "normal" | "warning" | "issue"> = {
  OPEN: "warning",
  DONE: "normal",
  CANCELLED: "issue",
};
export type Task = {
  id: number;
  title: string;
  dueOn: string;
  status: TaskStatus;
  doneAt: string | null;
  repId: number;
  repName: string;
  accountId: number | null;
  accountCode: string | null;
  accountName: string | null;
  opportunityId: number | null;
  oppNo: string | null;
  oppTitle: string | null;
};

export type InquiryKind = "DELIVERY" | "QUOTE" | "TECH" | "QUALITY" | "OTHER";
export const INQUIRY_KIND_LABEL: Record<InquiryKind, string> = {
  DELIVERY: "납기",
  QUOTE: "견적",
  TECH: "기술",
  QUALITY: "품질",
  OTHER: "기타",
};
export type InquiryStatus = "OPEN" | "ANSWERED" | "CLOSED" | "TRANSFERRED";
export const INQUIRY_LABEL: Record<InquiryStatus, string> = {
  OPEN: "접수",
  ANSWERED: "답변",
  CLOSED: "종결",
  TRANSFERRED: "QMS로 넘김",
};
export const INQUIRY_TONE: Record<
  InquiryStatus,
  "normal" | "warning" | "issue"
> = {
  OPEN: "warning",
  ANSWERED: "warning",
  CLOSED: "normal",
  TRANSFERRED: "issue",
};
export type Inquiry = {
  id: number;
  inquiryNo: string;
  kind: InquiryKind;
  subject: string;
  content: string;
  itemCode: string | null;
  lotNo: string | null;
  receivedAt: string;
  status: InquiryStatus;
  answer: string | null;
  answeredAt: string | null;
  closedAt: string | null;
  accountId: number;
  accountCode: string;
  accountName: string;
  erpPartnerCode: string | null;
  contactId: number | null;
  contactName: string | null;
};

export type CampaignKind =
  "EXHIBITION" | "SEMINAR" | "WEB" | "REFERRAL" | "COLD" | "OTHER";
export type Campaign = {
  id: number;
  code: string;
  name: string;
  kind: CampaignKind;
  startOn: string;
  endOn: string | null;
  budget: string | null;
};
export type Performance = {
  campaignId: number;
  leadCount: number;
  convertedCount: number;
  /** 리드가 없으면 0%가 아니라 null이다. */
  conversionRate: number | null;
  opportunityCount: number;
  wonAmount: string;
};

/** 서버는 UTC로 내준다 — 보는 사람 시간대로 바꿔 적는다(WMS `time`과 같은 꼴). */
export const time = (v: string) =>
  new Date(v).toLocaleString("ko-KR", {
    month: "2-digit",
    day: "2-digit",
    hour: "2-digit",
    minute: "2-digit",
    hourCycle: "h23",
  });
