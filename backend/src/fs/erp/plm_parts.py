"""ERP의 "PLM에서 가져오기" (DSN-24 F41·Q1, 화면 E-16).

규칙과 셈은 `fs.common.plm_import`에 있다. 여기서 정하는 것은 **ERP 칸으로의 짝짓기**뿐이다.
PLM은 과세 구분을 모르므로 새 품목은 과세로 시작하고 사람이 고친다.
"""

from __future__ import annotations

from typing import Any

from fs.common.auth import AuthContext
from fs.common.engine import action, read
from fs.common.plm_import import apply, candidates
from fs.common.scope import read_scope

MODULE = "erp"
TABLE = "erp.item"
FIELDS = {"base_unit": "unit", "spec": "dimensions"}
CONSTANTS = {"tax_category": "TAXABLE"}
# erp.item의 기준 단위 CHECK. 밖의 단위는 가져오기에서 막고 이유를 말한다.
UNITS = ("EA", "BOX", "KG", "M", "L", "SET")


def plm_candidates(context: AuthContext) -> dict[str, Any]:
    with read() as connection:
        scoped = read_scope(connection, context, MODULE)
        return candidates(connection, scoped, TABLE, UNITS)


def import_parts(context: AuthContext, part_nos: list[str], key: str):
    def run(connection, scoped: AuthContext):
        done = apply(
            connection,
            scoped,
            TABLE,
            part_nos,
            fields=FIELDS,
            constants=CONSTANTS,
            units=UNITS,
        )
        return done, "erp_item", 0

    return action(MODULE, context, "erp.item.plm_import", key, {"parts": part_nos}, run)
