"""TMS 기준정보 — 운송사·차량·기사·권역·배송지·운임표 (DSN-23 F01~F05, 화면 R-10~R-13).

여섯 표 모두 공통 엔진(`fs.common.master`)에 **선언**만 한다. 목록·중복·참조·저장 SQL은 거기 한 벌뿐이다.

바깥 솔루션은 **코드 스냅샷**으로만 들어온다 — 운송사의 ERP 거래처 코드, 배송지의 ERP 거래처
코드가 그렇다. 무결성을 강제하지 않는다(FS-013 §6). 이어 두면 정산이 ERP 매입으로 가고,
안 이어도 TMS는 그대로 돈다.
"""

from __future__ import annotations

from decimal import Decimal
from typing import Any

from sqlalchemy import Connection, text

from fs.common import master
from fs.common.auth import AuthContext
from fs.common.errors import ApiError

MODULE = "tms"


def _invalid(field: str, message: str) -> ApiError:
    return ApiError(
        400,
        "VALIDATION_FAILED",
        "입력값을 확인해 주세요.",
        {"fields": {master.camel(field): message}},
    )


def _exists(
    connection: Connection, scoped: AuthContext, table: str, row_id: int | None
) -> bool:
    if row_id is None:
        return True
    return (
        connection.execute(
            text(
                f"SELECT 1 FROM {table} "
                "WHERE workspace_id=:w AND generation_id=:g AND id=:id"
            ),
            {"w": scoped.workspace_id, "g": scoped.generation_id, "id": row_id},
        ).first()
        is not None
    )


CARRIER = master.Master(
    module=MODULE,
    table="tms.carrier",
    columns=("code", "name", "erp_partner_code", "phone", "is_active"),
    sort={"code": "code", "name": "name"},
    default_sort="code ASC",
    unique=("code",),
    filters={"active": "is_active"},
    references=(
        master.Reference("tms.vehicle", "carrier_id", "차량"),
        master.Reference("tms.driver", "carrier_id", "기사"),
        master.Reference("tms.settlement", "carrier_id", "정산서"),
    ),
    not_found="운송사를 찾을 수 없습니다.",
    duplicate_field="code",
    duplicate_message="이미 있는 운송사 코드입니다.",
    referenced_message="차량·기사·정산서가 걸린 운송사는 삭제할 수 없습니다. 사용 안 함으로 바꾸세요.",
)
VEHICLE = master.Master(
    module=MODULE,
    table="tms.vehicle",
    columns=(
        "vehicle_no",
        "ownership",
        "carrier_id",
        "tonnage",
        "max_weight_kg",
        "max_volume_m3",
        "is_active",
    ),
    sort={"vehicleNo": "vehicle_no", "tonnage": "tonnage", "ownership": "ownership"},
    default_sort="vehicle_no ASC",
    unique=("vehicle_no",),
    filters={"active": "is_active"},
    references=(master.Reference("tms.dispatch", "vehicle_id", "배차"),),
    not_found="차량을 찾을 수 없습니다.",
    duplicate_field="vehicleNo",
    duplicate_message="이미 있는 차량 번호입니다.",
    referenced_message="배차 기록이 있는 차량은 삭제할 수 없습니다. 사용 안 함으로 바꾸세요.",
)
DRIVER = master.Master(
    module=MODULE,
    table="tms.driver",
    columns=("code", "name", "phone", "carrier_id", "is_active"),
    sort={"code": "code", "name": "name"},
    default_sort="code ASC",
    unique=("code",),
    filters={"active": "is_active"},
    references=(master.Reference("tms.dispatch", "driver_id", "배차"),),
    not_found="기사를 찾을 수 없습니다.",
    duplicate_field="code",
    duplicate_message="이미 있는 기사 코드입니다. 코드가 곧 기사 화면의 열쇠입니다.",
    referenced_message="배차 기록이 있는 기사는 삭제할 수 없습니다. 사용 안 함으로 바꾸세요.",
)
ZONE = master.Master(
    module=MODULE,
    table="tms.zone",
    columns=("code", "name", "is_active"),
    sort={"code": "code", "name": "name"},
    default_sort="code ASC",
    unique=("code",),
    filters={"active": "is_active"},
    references=(
        master.Reference("tms.delivery_point", "zone_id", "배송지"),
        master.Reference("tms.freight_rate", "zone_id", "운임표"),
    ),
    not_found="권역을 찾을 수 없습니다.",
    duplicate_field="code",
    duplicate_message="이미 있는 권역 코드입니다.",
    referenced_message="배송지나 운임표가 쓰는 권역은 삭제할 수 없습니다. 사용 안 함으로 바꾸세요.",
)
DELIVERY_POINT = master.Master(
    module=MODULE,
    table="tms.delivery_point",
    columns=(
        "code",
        "partner_code",
        "name",
        "address",
        "zone_id",
        "unload_note",
        "is_active",
    ),
    sort={"code": "code", "name": "name"},
    default_sort="code ASC",
    unique=("code",),
    filters={"active": "is_active"},
    references=(master.Reference("tms.dispatch_stop", "delivery_point_id", "방문"),),
    not_found="배송지를 찾을 수 없습니다.",
    duplicate_field="code",
    duplicate_message="이미 있는 배송지 코드입니다.",
    referenced_message="배차 방문이 있는 배송지는 삭제할 수 없습니다. 사용 안 함으로 바꾸세요.",
)
# 운임표는 적용일 이력이다 — 고치지 않고 적용일을 달리해 새 줄을 더한다(F05).
FREIGHT_RATE = master.Master(
    module=MODULE,
    table="tms.freight_rate",
    columns=(
        "zone_id",
        "tonnage",
        "base_rate",
        "extra_stop_rate",
        "waiting_rate_per_hour",
        "valid_from",
    ),
    sort={"validFrom": "valid_from", "tonnage": "tonnage"},
    default_sort="valid_from DESC, zone_id ASC, tonnage ASC",
    unique=("zone_id", "tonnage", "valid_from"),
    filters={"zone": "zone_id"},
    not_found="운임을 찾을 수 없습니다.",
    duplicate_field="validFrom",
    duplicate_message="같은 권역·톤수에 같은 적용일이 이미 있습니다.",
)


def _positive(merged: dict[str, Any], field: str, message: str) -> None:
    """0은 글자 모양으로 거를 수 없다(Pydantic의 정규식에는 전방탐색이 없다)."""
    value = merged.get(field)
    if value is not None and Decimal(str(value)) <= 0:
        raise _invalid(field, message)


def _check_vehicle(connection, scoped, merged, _current, _row_id) -> None:
    """용차면 운송사가 있어야 하고, 자차면 없어야 한다(DB CHECK와 같은 규칙)."""
    _positive(merged, "tonnage", "톤수는 0보다 커야 합니다.")
    _positive(merged, "max_weight_kg", "적재 중량은 0보다 커야 합니다.")
    _positive(merged, "max_volume_m3", "적재 용적은 0보다 커야 합니다.")
    carrier_id = merged.get("carrier_id")
    if merged.get("ownership") == "HIRED" and carrier_id is None:
        raise _invalid("carrier_id", "용차는 운송사를 골라야 합니다.")
    if merged.get("ownership") == "OWN" and carrier_id is not None:
        raise _invalid("carrier_id", "자차는 운송사를 비워 두세요.")
    if not _exists(connection, scoped, "tms.carrier", carrier_id):
        raise _invalid("carrier_id", "현재 공간의 운송사를 선택하세요.")


def _check_driver(connection, scoped, merged, _current, _row_id) -> None:
    if not _exists(connection, scoped, "tms.carrier", merged.get("carrier_id")):
        raise _invalid("carrier_id", "현재 공간의 운송사를 선택하세요.")


def _check_zone_ref(connection, scoped, merged, _current, _row_id) -> None:
    if not _exists(connection, scoped, "tms.zone", merged.get("zone_id")):
        raise _invalid("zone_id", "현재 공간의 권역을 선택하세요.")


def _crud(declared: master.Master, check: master.Check | None = None):
    """목록·등록·수정·삭제 네 함수를 한 벌로 만든다. 여섯 표가 같은 모양이다."""

    def listing(context: AuthContext, **kwargs):
        return master.listing(declared, context, **kwargs)

    def create(context: AuthContext, values: dict[str, Any], key: str):
        return master.create(declared, context, values, key, check=check)

    def update(context: AuthContext, row_id: int, values: dict[str, Any], key: str):
        return master.update(declared, context, row_id, values, key, check=check)

    def delete(context: AuthContext, row_id: int, key: str) -> None:
        master.delete(declared, context, row_id, key)

    return listing, create, update, delete


carriers, create_carrier, update_carrier, delete_carrier = _crud(CARRIER)
vehicles, create_vehicle, update_vehicle, delete_vehicle = _crud(
    VEHICLE, _check_vehicle
)
drivers, create_driver, update_driver, delete_driver = _crud(DRIVER, _check_driver)
zones, create_zone, update_zone, delete_zone = _crud(ZONE)
points, create_point, update_point, delete_point = _crud(
    DELIVERY_POINT, _check_zone_ref
)


def _check_rate(connection, scoped, merged, current, row_id) -> None:
    _positive(merged, "tonnage", "톤수는 0보다 커야 합니다.")
    _check_zone_ref(connection, scoped, merged, current, row_id)


rates, create_rate, update_rate, delete_rate = _crud(FREIGHT_RATE, _check_rate)
