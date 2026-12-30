"""CRM 요청 본문 (DSN-25 F01~F06). 코드는 대문자·숫자·`-`·`_`만 받는다."""

from __future__ import annotations

from datetime import date, datetime
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field

CODE = r"^[A-Z0-9][A-Z0-9_-]{0,29}$"
Code = Annotated[str, Field(pattern=CODE)]
Source = Literal["EXHIBITION", "SEMINAR", "WEB", "REFERRAL", "COLD", "OTHER"]


class ApiModel(BaseModel):
    model_config = ConfigDict(
        extra="forbid", populate_by_name=True, str_strip_whitespace=True
    )


class RepCreate(ApiModel):
    code: Code
    name: str = Field(min_length=1, max_length=60)
    erp_employee_code: str | None = Field(None, alias="erpEmployeeCode", max_length=30)
    hr_employee_code: str | None = Field(None, alias="hrEmployeeCode", max_length=30)
    is_active: bool = Field(True, alias="isActive")


class RepUpdate(ApiModel):
    name: str | None = Field(None, min_length=1, max_length=60)
    erp_employee_code: str | None = Field(None, alias="erpEmployeeCode", max_length=30)
    hr_employee_code: str | None = Field(None, alias="hrEmployeeCode", max_length=30)
    is_active: bool | None = Field(None, alias="isActive")


class AccountCreate(ApiModel):
    """고객사는 CRM이 소유한다(Q1). ERP 거래처 코드는 ERP가 가져간 뒤에 붙는다 — 여기서 적지 않는다."""

    code: Code
    name: str = Field(min_length=1, max_length=200)
    industry: str | None = Field(None, max_length=60)
    business_no: str | None = Field(None, alias="businessNo", max_length=12)
    address: str | None = Field(None, max_length=300)
    tags: str | None = Field(None, max_length=300)
    rep_id: int | None = Field(None, alias="repId")
    is_active: bool = Field(True, alias="isActive")


class AccountUpdate(ApiModel):
    name: str | None = Field(None, min_length=1, max_length=200)
    industry: str | None = Field(None, max_length=60)
    business_no: str | None = Field(None, alias="businessNo", max_length=12)
    address: str | None = Field(None, max_length=300)
    tags: str | None = Field(None, max_length=300)
    rep_id: int | None = Field(None, alias="repId")
    is_active: bool | None = Field(None, alias="isActive")


class LeadCreate(ApiModel):
    """번호는 서버가 센다(`LD-YYYYMMDD-NNN`)."""

    company_name: str = Field(alias="companyName", min_length=1, max_length=200)
    contact_name: str = Field(alias="contactName", min_length=1, max_length=60)
    phone: str | None = Field(None, max_length=30)
    email: str | None = Field(None, max_length=120)
    source: Source
    campaign_id: int | None = Field(None, alias="campaignId")
    interest: str | None = Field(None, max_length=500)
    rep_id: int | None = Field(None, alias="repId")


class LeadUpdate(ApiModel):
    company_name: str | None = Field(None, alias="companyName", max_length=200)
    contact_name: str | None = Field(None, alias="contactName", max_length=60)
    phone: str | None = Field(None, max_length=30)
    email: str | None = Field(None, max_length=120)
    source: Source | None = None
    campaign_id: int | None = Field(None, alias="campaignId")
    interest: str | None = Field(None, max_length=500)
    rep_id: int | None = Field(None, alias="repId")


class LeadMove(ApiModel):
    """전환은 여기 없다 — 고객사를 만들어야 해서 따로 받는다."""

    to: Literal["CONTACTED", "QUALIFIED", "DISQUALIFIED"]
    reason: str | None = Field(None, max_length=300)


class LeadConvert(ApiModel):
    """고객사 코드만 새로 받는다. 이름·담당·연락처는 리드에서 따라온다."""

    code: Code
    name: str | None = Field(None, min_length=1, max_length=200)
    industry: str | None = Field(None, max_length=60)
    business_no: str | None = Field(None, alias="businessNo", max_length=12)
    address: str | None = Field(None, max_length=300)
    tags: str | None = Field(None, max_length=300)


class ContactCreate(ApiModel):
    name: str = Field(min_length=1, max_length=60)
    title: str | None = Field(None, max_length=60)
    phone: str | None = Field(None, max_length=30)
    email: str | None = Field(None, max_length=120)
    is_primary: bool = Field(False, alias="isPrimary")


class ContactUpdate(ApiModel):
    name: str | None = Field(None, min_length=1, max_length=60)
    title: str | None = Field(None, max_length=60)
    phone: str | None = Field(None, max_length=30)
    email: str | None = Field(None, max_length=120)
    is_primary: bool | None = Field(None, alias="isPrimary")


Stage = Literal[
    "DISCOVERY", "QUALIFY", "PROPOSAL", "QUOTE", "NEGOTIATION", "WON", "LOST"
]
LostReason = Literal["PRICE", "SPEC", "DELIVERY", "COMPETITOR", "CANCELLED", "OTHER"]
AMOUNT = r"^\d{1,16}(\.\d{1,2})?$"
QTY = r"^\d{1,15}(\.\d{1,3})?$"
PRICE = r"^\d{1,14}(\.\d{1,4})?$"


class OpportunityCreate(ApiModel):
    """번호는 서버가 센다(`OPP-YYYYMMDD-NNN`). 단계는 늘 발굴에서 시작한다."""

    account_id: int = Field(alias="accountId")
    title: str = Field(min_length=1, max_length=200)
    rep_id: int = Field(alias="repId")
    amount: str = Field(pattern=AMOUNT)
    expected_close_on: date = Field(alias="expectedCloseOn")
    campaign_id: int | None = Field(None, alias="campaignId")


class OpportunityUpdate(ApiModel):
    title: str | None = Field(None, min_length=1, max_length=200)
    rep_id: int | None = Field(None, alias="repId")
    # 확률은 단계 기본값에서 조정한다. 단계를 옮기면 다시 기본값으로 돌아간다.
    probability: int | None = Field(None, ge=0, le=100)
    amount: str | None = Field(None, pattern=AMOUNT)
    expected_close_on: date | None = Field(None, alias="expectedCloseOn")
    campaign_id: int | None = Field(None, alias="campaignId")
    competitor: str | None = Field(None, max_length=100)


class StageMove(ApiModel):
    """수주는 ERP 수주 번호가, 실주는 사유가 있어야 한다."""

    to: Stage
    erp_order_no: str | None = Field(None, alias="erpOrderNo", max_length=40)
    lost_reason: LostReason | None = Field(None, alias="lostReason")
    competitor: str | None = Field(None, max_length=100)


class OpportunityItemCreate(ApiModel):
    """품목 코드는 ERP 코드의 스냅샷이다 — CRM은 품목 마스터를 갖지 않는다."""

    item_code: str = Field(alias="itemCode", min_length=1, max_length=40)
    item_name: str = Field(alias="itemName", min_length=1, max_length=200)
    qty: str = Field(pattern=QTY)
    target_price: str | None = Field(None, alias="targetPrice", pattern=PRICE)


class OpportunityItemUpdate(ApiModel):
    item_name: str | None = Field(None, alias="itemName", max_length=200)
    qty: str | None = Field(None, pattern=QTY)
    target_price: str | None = Field(None, alias="targetPrice", pattern=PRICE)


class QuoteRequestCreate(ApiModel):
    note: str | None = Field(None, max_length=500)


ActivityKind = Literal["VISIT", "CALL", "MAIL", "MEETING"]
CampaignKind = Literal["EXHIBITION", "SEMINAR", "WEB", "REFERRAL", "COLD", "OTHER"]
InquiryKind = Literal["DELIVERY", "QUOTE", "TECH", "QUALITY", "OTHER"]


class CampaignCreate(ApiModel):
    code: Code
    name: str = Field(min_length=1, max_length=200)
    kind: CampaignKind
    start_on: date = Field(alias="startOn")
    end_on: date | None = Field(None, alias="endOn")
    budget: str | None = Field(None, pattern=AMOUNT)


class CampaignUpdate(ApiModel):
    name: str | None = Field(None, min_length=1, max_length=200)
    kind: CampaignKind | None = None
    start_on: date | None = Field(None, alias="startOn")
    end_on: date | None = Field(None, alias="endOn")
    budget: str | None = Field(None, pattern=AMOUNT)


class ActivityCreate(ApiModel):
    """고객사·기회·잠재 고객 가운데 **하나 이상**에 걸어야 한다(DB CHECK)."""

    kind: ActivityKind
    subject: str = Field(min_length=1, max_length=200)
    note: str | None = Field(None, max_length=2000)
    result: str | None = Field(None, max_length=300)
    rep_id: int = Field(alias="repId")
    account_id: int | None = Field(None, alias="accountId")
    opportunity_id: int | None = Field(None, alias="opportunityId")
    lead_id: int | None = Field(None, alias="leadId")
    occurred_at: datetime = Field(alias="occurredAt")


class TaskCreate(ApiModel):
    title: str = Field(min_length=1, max_length=200)
    due_on: date = Field(alias="dueOn")
    rep_id: int = Field(alias="repId")
    account_id: int | None = Field(None, alias="accountId")
    opportunity_id: int | None = Field(None, alias="opportunityId")


class TaskMove(ApiModel):
    to: Literal["OPEN", "DONE", "CANCELLED"]


class InquiryCreate(ApiModel):
    """번호는 서버가 센다(`INQ-YYYYMMDD-NNN`)."""

    account_id: int = Field(alias="accountId")
    contact_id: int | None = Field(None, alias="contactId")
    kind: InquiryKind
    subject: str = Field(min_length=1, max_length=200)
    content: str = Field(min_length=1, max_length=2000)
    item_code: str | None = Field(None, alias="itemCode", max_length=40)
    lot_no: str | None = Field(None, alias="lotNo", max_length=50)


class InquiryAnswer(ApiModel):
    answer: str = Field(min_length=1, max_length=2000)
