"""WMS의 "SCM에서 가져오기" — 제안 안전재고 (DSN-26 Q5, 화면 W-03).

**SCM은 남의 칸에 쓰지 않는다.** 산정은 SCM이 하고, 반영은 WMS가 사람이 누를 때 한다.
자동 동기화는 없다 — SCM이 다시 산정해도 WMS의 안전재고는 그대로다.

**재주문점은 가져오지 않는다.** WMS에 그 칸이 없다(발주점은 ERP 구매가 본다). 화면에서는
보여 주되 옮기는 것은 안전재고뿐이다 — 없는 칸을 만들려고 스키마를 늘리지 않는다.
"""

from __future__ import annotations

from decimal import Decimal
from typing import Any

from sqlalchemy import Connection, text

from fs.common.auth import AuthContext
from fs.common.engine import action, read
from fs.common.scope import read_scope
from fs.scm import interface as scm

MODULE = "wms"
_S = "workspace_id=:w AND generation_id=:g"
NEW, SAME, BLOCKED = "NEW", "SAME", "BLOCKED"


def _s(scoped: AuthContext) -> dict[str, int]:
    return {"w": scoped.workspace_id, "g": scoped.generation_id}


def _items(connection: Connection, scoped: AuthContext) -> dict[str, Any]:
    rows = connection.execute(
        text(
            f"SELECT item_code, name, safety_stock, base_unit FROM wms.item WHERE {_S}"
        ),
        _s(scoped),
    ).mappings()
    return {row["item_code"]: dict(row) for row in rows}


def _rows(connection: Connection, scoped: AuthContext) -> dict[str, Any]:
    found = scm.inventory_policies(connection, scoped)
    if found is None:
        return {"sourceOff": "scm", "rows": []}
    items = _items(connection, scoped)
    rows = []
    for policy in found:
        here = items.get(policy["itemCode"])
        proposed = Decimal(policy["safetyStock"])
        # 같은 값이면 다시 쓰지 않는다. 고칠 것이 없는데 '가져오기'를 권하면 거짓말이다.
        same = (
            here is not None
            and here["safety_stock"] is not None
            and here["safety_stock"] == proposed
        )
        rows.append(
            {
                "ref": policy["itemCode"],
                "name": here["name"] if here else "—",
                "caption": str(proposed),
                "detail": f"재주문점 {policy['reorderPoint']} · 리드타임 {policy['leadTimeDays']}일",
                "localCode": None
                if here is None or here["safety_stock"] is None
                else str(here["safety_stock"]),
                "note": None
                if here is None
                else "재주문점은 WMS에 칸이 없어 옮기지 않습니다.",
                "blockedReason": None
                if here
                else f"WMS 품목에 {policy['itemCode']}이(가) 없습니다.",
                "state": BLOCKED if here is None else SAME if same else NEW,
            }
        )
    return {"sourceOff": None, "rows": rows}


def policy_candidates(context: AuthContext) -> dict[str, Any]:
    with read() as connection:
        return _rows(connection, read_scope(connection, context, MODULE))


def import_policies(context: AuthContext, codes: list[str], key: str):
    """고른 품목의 안전재고를 SCM 제안값으로 바꾼다."""

    def run(connection: Connection, scoped: AuthContext):
        found = _rows(connection, scoped)
        if found["sourceOff"]:
            return {"sourceOff": "scm", "created": 0, "same": 0, "blocked": 0}, "wms", 0
        proposed = {
            policy["itemCode"]: policy["safetyStock"]
            for policy in scm.inventory_policies(connection, scoped) or []
        }
        counts = {"created": 0, "same": 0, "blocked": 0}
        for row in found["rows"]:
            if row["ref"] not in set(codes):
                continue
            if row["state"] != NEW:
                counts["same" if row["state"] == SAME else "blocked"] += 1
                continue
            connection.execute(
                text(
                    f"UPDATE wms.item SET safety_stock=:qty WHERE {_S} AND item_code=:code"
                ),
                {
                    **_s(scoped),
                    "qty": Decimal(proposed[row["ref"]]),
                    "code": row["ref"],
                },
            )
            counts["created"] += 1
        return {"sourceOff": None, **counts}, "wms_item", 0

    return action(MODULE, context, "wms.item.scm_import", key, {"codes": codes}, run)
