"""SCM 기준정보 — 계획 품목·공급처 품목 (DSN-26 F01~F03, 화면 SC-09·SC-10).

둘 다 공통 엔진(`fs.common.master`)에 **선언**만 한다. 목록·중복·저장 SQL은 거기 한 벌뿐이다.

**SCM은 품목도 거래처도 만들지 않는다**(Q1). 코드는 MES 품목·ERP 거래처의 스냅샷이고, 업무
스키마 간 FK가 아니라 문자열이다 — 그쪽에서 이름이 바뀌어도 여기는 따라가지 않는다.
"""

from __future__ import annotations

from decimal import Decimal
from typing import Any

from sqlalchemy import Connection, text

from fs.common import master
from fs.common.auth import AuthContext
from fs.erp import interface as erp
from fs.mes import interface as mes
from fs.scm.service import _S, MODULE, _invalid, _scope

PLAN_ITEM = master.Master(
    module=MODULE,
    table="scm.plan_item",
    columns=(
        "item_code",
        "item_name",
        "unit",
        "is_planned",
        "method_pref",
        "service_level",
        "lead_time_days",
        "moq",
        "order_multiple",
    ),
    sort={"itemCode": "item_code", "itemName": "item_name", "lead": "lead_time_days"},
    default_sort="item_code ASC",
    unique=("item_code",),
    filters={"planned": "is_planned"},
    # scm 안에서 이 행을 id로 가리키는 표가 없다 — 예측·정책은 품목 **코드**로 잇는다.
    # 그래서 삭제를 막지 않는다. 지우면 그 품목의 계획 기준만 없어지고 이력은 남는다.
    not_found="계획 품목을 찾을 수 없습니다.",
    duplicate_field="itemCode",
    duplicate_message="이미 등록한 품목입니다.",
)

SUPPLIER_ITEM = master.Master(
    module=MODULE,
    table="scm.supplier_item",
    columns=(
        "item_code",
        "partner_code",
        "priority",
        "share_pct",
        "contract_lead_time_days",
        "valid_from",
    ),
    sort={
        "itemCode": "item_code",
        "validFrom": "valid_from",
        "priority": "priority",
    },
    default_sort="item_code ASC, valid_from DESC, priority ASC",
    unique=("item_code", "partner_code", "valid_from"),
    not_found="공급처 품목을 찾을 수 없습니다.",
    duplicate_field="partnerCode",
    duplicate_message="같은 품목·적용일에 이미 등록한 공급처입니다.",
)


def _known_item(
    connection: Connection, scoped: AuthContext, code: str
) -> dict[str, Any] | None:
    """MES가 켜져 있으면 코드가 실제 품목인지 본다. 꺼져 있으면 확인할 길이 없어 받는다."""
    items = mes.items(connection, scoped, item_type=None)
    if items is None:
        return None
    found = next((i for i in items if i["itemCode"] == code), None)
    if found is None:
        raise _invalid("item_code", "MES에 있는 품목 코드를 고르세요.")
    return found


def _check_plan_item(connection, scoped, merged, _current, _row_id) -> None:
    found = _known_item(connection, scoped, merged["item_code"])
    # 단위가 어긋나면 수요·능력·재고가 서로 다른 잣대로 더해진다. 틀린 쪽을 알려 준다.
    if found and merged["unit"] != found["baseUnit"]:
        raise _invalid("unit", f"MES 기준 단위는 {found['baseUnit']}입니다.")


_SHARE_SUM = f"""
SELECT COALESCE(sum(share_pct), 0) FROM scm.supplier_item
WHERE {_S} AND item_code=:code AND valid_from=:valid_from AND id IS DISTINCT FROM :id
"""


def _check_supplier_item(connection, scoped, merged, _current, row_id) -> None:
    _known_item(connection, scoped, merged["item_code"])
    partners = erp.partners(connection, scoped, "SUPPLIER")
    if partners is not None and merged["partner_code"] not in {
        p["partnerCode"] for p in partners
    }:
        raise _invalid("partner_code", "ERP 매입처 코드를 고르세요.")
    others = connection.execute(
        text(_SHARE_SUM),
        {
            **_scope(scoped),
            "code": merged["item_code"],
            "valid_from": merged["valid_from"],
            "id": row_id,
        },
    ).scalar_one()
    total = Decimal(others) + Decimal(merged["share_pct"])
    # 100에 **모자란 것은 막지 않는다** — 공급처를 한 곳씩 더해 가는 중일 수 있다.
    # 화면이 남은 비율을 보여 준다. 넘는 것만 막는다(나눠 줄 물량보다 더 나눌 수는 없다).
    if total > 100:
        raise _invalid(
            "share_pct",
            f"같은 품목·적용일의 할당 비율 합이 100%를 넘습니다(다른 공급처 {others}%).",
        )


def _crud(declared: master.Master, check: master.Check | None = None):
    """목록·등록·수정·삭제 네 함수를 한 벌로. 두 표가 같은 모양이다."""

    def listing(context: AuthContext, **kwargs):
        return master.listing(declared, context, **kwargs)

    def create(context: AuthContext, values: dict[str, Any], key: str):
        return master.create(declared, context, values, key, check=check)

    def update(context: AuthContext, row_id: int, values: dict[str, Any], key: str):
        return master.update(declared, context, row_id, values, key, check=check)

    def delete(context: AuthContext, row_id: int, key: str) -> None:
        master.delete(declared, context, row_id, key)

    return listing, create, update, delete


plan_items, create_plan_item, update_plan_item, delete_plan_item = _crud(
    PLAN_ITEM, _check_plan_item
)
supplier_items, create_supplier_item, update_supplier_item, delete_supplier_item = (
    _crud(SUPPLIER_ITEM, _check_supplier_item)
)
