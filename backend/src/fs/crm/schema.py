"""CRM 요청 본문 (DSN-25 F01~F06). 코드는 대문자·숫자·`-`·`_`만 받는다."""

from __future__ import annotations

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
