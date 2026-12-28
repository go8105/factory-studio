"""TMS 요청 본문 (DSN-23 F01~F05). 수치는 문자열로 받아 Decimal로 다룬다."""

from __future__ import annotations

from datetime import date
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field

CODE = r"^[A-Z0-9][A-Z0-9_-]{0,29}$"
MONEY = r"^\d{1,16}(\.\d{1,2})?$"
TONNAGE = r"^\d{1,4}(\.\d)?$"
WEIGHT = r"^\d{1,9}(\.\d)?$"
VOLUME = r"^\d{1,6}(\.\d{1,2})?$"
Ownership = Literal["OWN", "HIRED"]
Code = Annotated[str, Field(pattern=CODE)]


class ApiModel(BaseModel):
    model_config = ConfigDict(
        extra="forbid", populate_by_name=True, str_strip_whitespace=True
    )


class CarrierCreate(ApiModel):
    code: Code
    name: str = Field(min_length=1, max_length=200)
    # ERP 거래처 코드 스냅샷. 이어 두면 정산이 ERP 매입으로 간다(Q5).
    erp_partner_code: str | None = Field(None, alias="erpPartnerCode", max_length=40)
    phone: str | None = Field(None, max_length=30)
    is_active: bool = Field(True, alias="isActive")


class CarrierUpdate(ApiModel):
    name: str | None = Field(None, min_length=1, max_length=200)
    erp_partner_code: str | None = Field(None, alias="erpPartnerCode", max_length=40)
    phone: str | None = Field(None, max_length=30)
    is_active: bool | None = Field(None, alias="isActive")


class VehicleCreate(ApiModel):
    vehicle_no: str = Field(alias="vehicleNo", min_length=1, max_length=20)
    ownership: Ownership = "OWN"
    carrier_id: int | None = Field(None, alias="carrierId")
    tonnage: str = Field(pattern=TONNAGE)
    max_weight_kg: str = Field(alias="maxWeightKg", pattern=WEIGHT)
    max_volume_m3: str = Field(alias="maxVolumeM3", pattern=VOLUME)
    is_active: bool = Field(True, alias="isActive")


class VehicleUpdate(ApiModel):
    vehicle_no: str | None = Field(None, alias="vehicleNo", min_length=1, max_length=20)
    ownership: Ownership | None = None
    carrier_id: int | None = Field(None, alias="carrierId")
    tonnage: str | None = Field(None, pattern=TONNAGE)
    max_weight_kg: str | None = Field(None, alias="maxWeightKg", pattern=WEIGHT)
    max_volume_m3: str | None = Field(None, alias="maxVolumeM3", pattern=VOLUME)
    is_active: bool | None = Field(None, alias="isActive")


class DriverCreate(ApiModel):
    code: Code
    name: str = Field(min_length=1, max_length=60)
    phone: str | None = Field(None, max_length=30)
    # 비우면 자사 기사다.
    carrier_id: int | None = Field(None, alias="carrierId")
    is_active: bool = Field(True, alias="isActive")


class DriverUpdate(ApiModel):
    name: str | None = Field(None, min_length=1, max_length=60)
    phone: str | None = Field(None, max_length=30)
    carrier_id: int | None = Field(None, alias="carrierId")
    is_active: bool | None = Field(None, alias="isActive")


class ZoneCreate(ApiModel):
    code: Code
    name: str = Field(min_length=1, max_length=100)
    is_active: bool = Field(True, alias="isActive")


class ZoneUpdate(ApiModel):
    name: str | None = Field(None, min_length=1, max_length=100)
    is_active: bool | None = Field(None, alias="isActive")


class PointCreate(ApiModel):
    code: Code
    partner_code: str = Field(alias="partnerCode", min_length=1, max_length=40)
    name: str = Field(min_length=1, max_length=200)
    address: str = Field(min_length=1, max_length=300)
    zone_id: int = Field(alias="zoneId")
    unload_note: str | None = Field(None, alias="unloadNote", max_length=300)
    is_active: bool = Field(True, alias="isActive")


class PointUpdate(ApiModel):
    partner_code: str | None = Field(
        None, alias="partnerCode", min_length=1, max_length=40
    )
    name: str | None = Field(None, min_length=1, max_length=200)
    address: str | None = Field(None, min_length=1, max_length=300)
    zone_id: int | None = Field(None, alias="zoneId")
    unload_note: str | None = Field(None, alias="unloadNote", max_length=300)
    is_active: bool | None = Field(None, alias="isActive")


class RateCreate(ApiModel):
    zone_id: int = Field(alias="zoneId")
    tonnage: str = Field(pattern=TONNAGE)
    base_rate: str = Field(alias="baseRate", pattern=MONEY)
    extra_stop_rate: str = Field("0", alias="extraStopRate", pattern=MONEY)
    waiting_rate_per_hour: str = Field("0", alias="waitingRatePerHour", pattern=MONEY)
    valid_from: date = Field(alias="validFrom")


class RateUpdate(ApiModel):
    base_rate: str | None = Field(None, alias="baseRate", pattern=MONEY)
    extra_stop_rate: str | None = Field(None, alias="extraStopRate", pattern=MONEY)
    waiting_rate_per_hour: str | None = Field(
        None, alias="waitingRatePerHour", pattern=MONEY
    )


class StopPlan(ApiModel):
    shipment_order_no: str = Field(alias="shipmentOrderNo", min_length=1, max_length=40)
    delivery_point_code: Code = Field(alias="deliveryPointCode")


class DispatchPlan(ApiModel):
    dispatch_on: date = Field(alias="dispatchOn")
    vehicle_id: int = Field(alias="vehicleId")
    driver_id: int = Field(alias="driverId")
    # 방문이 없는 배차는 빈 차를 보내는 것이다.
    stops: list[StopPlan] = Field(min_length=1, max_length=30)


class DispatchCancel(ApiModel):
    reason: str = Field(min_length=1, max_length=300)


class StopFinish(ApiModel):
    """방문 끝내기 (R-07). 인수자·사유의 짝은 `delivery._checked`가 맞춰 본다."""

    result: Literal["DELIVERED", "PARTIAL", "FAILED"]
    receiver_name: str | None = Field(None, alias="receiverName", max_length=60)
    fail_reason: Literal["ABSENT", "REFUSED", "DAMAGED", "OTHER"] | None = Field(
        None, alias="failReason"
    )
    note: str | None = Field(None, max_length=300)


class PickupPlan(ApiModel):
    """조달 방문 (R-05). 발주·입고 예정 중 하나는 있어야 한다(CHECK c2254)."""

    pickup_point_code: Code = Field(alias="pickupPointCode")
    po_no: str | None = Field(None, alias="poNo", max_length=40)
    inbound_notice_no: str | None = Field(None, alias="inboundNoticeNo", max_length=40)


class InboundPlan(ApiModel):
    dispatch_on: date = Field(alias="dispatchOn")
    vehicle_id: int = Field(alias="vehicleId")
    driver_id: int = Field(alias="driverId")
    stops: list[PickupPlan] = Field(min_length=1, max_length=30)


class ChargeCreate(ApiModel):
    """사람이 적는 비용 (R-08). 운임(BASE·EXTRA_STOP)은 운행 완료가 만든다."""

    kind: Literal["WAITING", "TOLL", "FUEL", "OTHER"]
    amount: str = Field(pattern=MONEY)
    note: str | None = Field(None, max_length=300)


class SettlementCreate(ApiModel):
    carrier_id: int = Field(alias="carrierId")
    settle_month: str = Field(alias="settleMonth", pattern=r"^\d{4}-(0[1-9]|1[0-2])$")


class SettlementCancel(ApiModel):
    reason: str = Field(min_length=1, max_length=300)
