"""SCM 요청 본문 (DSN-26 F01~F04). 품목·거래처 코드는 ERP·MES 코드 그대로 받는다."""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import Annotated, Literal

from pydantic import BaseModel, BeforeValidator, ConfigDict, Field

CODE = r"^[A-Z0-9][A-Za-z0-9_.\-]{0,39}$"
Code = Annotated[str, Field(pattern=CODE)]
Method = Literal["AUTO", "MA", "SES", "SEASONAL"]
# 화면은 비운 선택 입력을 빈 글자로 보낸다. 숫자 칸은 그 자리에서 터지므로(`Decimal("")`)
# 모델에 닿기 전에 '없음'으로 바꾼다 — 글자 칸은 라우터의 `_values`가 같은 일을 한다.
Blankable = Annotated[Decimal | None, BeforeValidator(lambda v: None if v == "" else v)]


class ApiModel(BaseModel):
    model_config = ConfigDict(
        extra="forbid", populate_by_name=True, str_strip_whitespace=True
    )


class PlanItemCreate(ApiModel):
    """품목 코드·단위는 ERP·MES 스냅샷이다(Q1) — SCM이 품목을 만들지 않는다."""

    item_code: Code = Field(alias="itemCode")
    item_name: str = Field(alias="itemName", min_length=1, max_length=200)
    unit: str = Field(min_length=1, max_length=10)
    is_planned: bool = Field(True, alias="isPlanned")
    method_pref: Method = Field("AUTO", alias="methodPref")
    service_level: Decimal = Field(
        Decimal("0.95"), alias="serviceLevel", ge=Decimal("0.8"), le=Decimal("0.995")
    )
    lead_time_days: int = Field(alias="leadTimeDays", ge=0, le=365)
    moq: Blankable = Field(None, gt=0)
    order_multiple: Blankable = Field(None, alias="orderMultiple", gt=0)


class PlanItemUpdate(ApiModel):
    item_name: str | None = Field(None, alias="itemName", min_length=1, max_length=200)
    unit: str | None = Field(None, min_length=1, max_length=10)
    is_planned: bool | None = Field(None, alias="isPlanned")
    method_pref: Method | None = Field(None, alias="methodPref")
    service_level: Decimal | None = Field(
        None, alias="serviceLevel", ge=Decimal("0.8"), le=Decimal("0.995")
    )
    lead_time_days: int | None = Field(None, alias="leadTimeDays", ge=0, le=365)
    moq: Blankable = Field(None, gt=0)
    order_multiple: Blankable = Field(None, alias="orderMultiple", gt=0)


class SupplierItemCreate(ApiModel):
    """같은 품목·적용일의 할당 비율 합은 100을 넘을 수 없다(F03)."""

    item_code: Code = Field(alias="itemCode")
    partner_code: Code = Field(alias="partnerCode")
    priority: int = Field(1, ge=1, le=99)
    share_pct: Decimal = Field(alias="sharePct", gt=Decimal(0), le=Decimal(100))
    contract_lead_time_days: int = Field(alias="contractLeadTimeDays", ge=0, le=365)
    valid_from: date = Field(alias="validFrom")


class SupplierItemUpdate(ApiModel):
    priority: int | None = Field(None, ge=1, le=99)
    share_pct: Decimal | None = Field(
        None, alias="sharePct", gt=Decimal(0), le=Decimal(100)
    )
    contract_lead_time_days: int | None = Field(
        None, alias="contractLeadTimeDays", ge=0, le=365
    )
