"""TMS 공통 조각 — 범위·오류·행 읽기.

업무 규칙은 `dispatch.py`에, 기준정보는 `masters.py`에 있다. 여기 두는 것은 그 둘이 함께 쓰는
짧은 것들뿐이다.
"""

from __future__ import annotations

from typing import Any

from sqlalchemy import Connection, text

from fs.common.auth import AuthContext
from fs.common.errors import ApiError
from fs.common.master import camel

MODULE = "tms"
_S = "workspace_id=:w AND generation_id=:g"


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


def _conflict(message: str, reason: str) -> ApiError:
    return ApiError(409, "PRECONDITION_NOT_MET", message, {"reason": reason})


def _missing(message: str) -> ApiError:
    return ApiError(404, "NOT_FOUND", message)


def _exists(
    connection: Connection, scoped: AuthContext, table: str, row_id: int | None
) -> bool:
    if row_id is None:
        return True
    return (
        connection.execute(
            text(f"SELECT 1 FROM {table} WHERE {_S} AND id=:id"),
            {**_scope(scoped), "id": row_id},
        ).first()
        is not None
    )


def _row(
    connection: Connection, scoped: AuthContext, sql: str, **params: Any
) -> dict[str, Any] | None:
    found = (
        connection.execute(text(sql), {**_scope(scoped), **params}).mappings().first()
    )
    return dict(found) if found else None
