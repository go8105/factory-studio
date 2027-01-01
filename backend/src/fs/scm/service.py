"""SCM 공통 조각 — 범위·오류·이웃 목록.

기준정보 선언은 `masters.py`에 있다. 여기 두는 것은 여럿이 함께 쓰는 짧은 것들뿐이다.
본보기는 `fs/crm/service.py`.
"""

from __future__ import annotations

from typing import Any

from fs.common.auth import AuthContext
from fs.common.engine import read
from fs.common.errors import ApiError
from fs.common.master import camel
from fs.common.scope import read_scope
from fs.erp import interface as erp
from fs.mes import interface as mes

MODULE = "scm"
_S = "workspace_id=:w AND generation_id=:g"


def _on(alias: str) -> str:
    """별칭을 쓰는 질의의 범위 조건. `f"{alias}.{_S}"`로 붙이면 **뒤 칸이 별칭 없이 남아**
    여러 표를 이은 질의에서 `generation_id is ambiguous`로 터진다."""
    return f"{alias}.workspace_id=:w AND {alias}.generation_id=:g"


def _scope(context: AuthContext) -> dict[str, int]:
    return {"w": context.workspace_id, "g": context.generation_id}


def _invalid(field: str, message: str) -> ApiError:
    """입력 칸 하나를 가리키는 400. 칸 이름은 화면이 쓰는 이름(camelCase)으로 돌려준다."""
    return ApiError(
        400,
        "VALIDATION_FAILED",
        "입력값을 확인해 주세요.",
        {"fields": {camel(field): message}},
    )


def _conflict(message: str, reason: str, **details: Any) -> ApiError:
    return ApiError(409, "PRECONDITION_NOT_MET", message, {"reason": reason, **details})


def _missing(message: str) -> ApiError:
    return ApiError(404, "NOT_FOUND", message)


def item_candidates(context: AuthContext) -> list[dict[str, Any]] | None:
    """계획 품목으로 고를 수 있는 MES 품목. MES가 꺼져 있으면 None(화면이 직접 입력으로 바뀐다)."""
    with read() as connection:
        scoped = read_scope(connection, context, MODULE)
        return mes.items(connection, scoped, item_type=None)


def partner_candidates(context: AuthContext) -> list[dict[str, Any]] | None:
    """공급처로 고를 수 있는 ERP 거래처(매입처). ERP가 꺼져 있으면 None."""
    with read() as connection:
        scoped = read_scope(connection, context, MODULE)
        return erp.partners(connection, scoped, "SUPPLIER")
