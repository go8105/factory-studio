"""WMS의 "PLM에서 가져오기" (DSN-24 F41·Q1, 화면 W-07).

규칙과 셈은 `fs.common.plm_import`에 있다. 여기서 정하는 것은 **WMS 칸으로의 짝짓기**뿐이다.
PLM은 재고 분류를 모르므로 새 품목은 원자재(LOT 추적 없음)로 시작하고 사람이 고친다(D16).
"""

from __future__ import annotations

from typing import Any

from fs.common.auth import AuthContext
from fs.common.engine import action, read
from fs.common.plm_import import apply, candidates
from fs.common.scope import read_scope

MODULE = "wms"
TABLE = "wms.item"
FIELDS = {"base_unit": "unit"}
CONSTANTS = {"item_class": "RAW", "lot_tracked": False}


def plm_candidates(context: AuthContext) -> dict[str, Any]:
    with read() as connection:
        scoped = read_scope(connection, context, MODULE)
        return candidates(connection, scoped, TABLE)


def import_parts(context: AuthContext, part_nos: list[str], key: str):
    def run(connection, scoped: AuthContext):
        done = apply(
            connection, scoped, TABLE, part_nos, fields=FIELDS, constants=CONSTANTS
        )
        return done, "wms_item", 0

    return action(MODULE, context, "wms.item.plm_import", key, {"parts": part_nos}, run)
