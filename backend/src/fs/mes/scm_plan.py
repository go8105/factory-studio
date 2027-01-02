"""MES가 보는 **확정 S&OP 참고** (DSN-26 Q4, 화면 M-11).

가져오기가 아니다. S&OP는 품목 × **월**이고 생산계획은 품목 × **주**라서 그대로 옮길 수 없고,
능력도 개략값이다 — 숫자를 베껴 넣으면 계획을 세운 것처럼 보이지만 아무도 그 수를 책임지지
않는다. 그래서 **읽어 보여 주기만** 하고, 주로 펴는 것은 사람이 MES에서 한다.
"""

from __future__ import annotations

from typing import Any

from fs.common.auth import AuthContext
from fs.common.engine import read
from fs.common.scope import read_scope
from fs.scm import interface as scm

MODULE = "mes"


def sop_reference(context: AuthContext, month: str | None = None) -> dict[str, Any]:
    """가장 최근(또는 그 달) 확정 S&OP의 계획 생산. SCM이 꺼져 있으면 `sourceOff`가 'scm'."""
    with read() as connection:
        scoped = read_scope(connection, context, MODULE)
        lines = scm.sop_plan(connection, scoped, month)
        if lines is None:
            return {"sourceOff": "scm", "rows": []}
        return {"sourceOff": None, "rows": lines}
