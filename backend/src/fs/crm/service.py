"""CRM 공통 조각 — 범위·오류·행 읽기.

기준정보 선언은 `masters.py`, 리드 전환과 고객 담당자는 `customer.py`에 있다. 여기 두는 것은
여럿이 함께 쓰는 짧은 것들뿐이다. 본보기는 `fs/plm/service.py`.
"""

from __future__ import annotations

from typing import Any

from sqlalchemy import Connection, text

from fs.common.auth import AuthContext
from fs.common.clock import business_today
from fs.common.errors import ApiError
from fs.common.master import camel

MODULE = "crm"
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


def _conflict(message: str, reason: str, **details: Any) -> ApiError:
    return ApiError(409, "PRECONDITION_NOT_MET", message, {"reason": reason, **details})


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


def next_no(
    connection: Connection, scoped: AuthContext, table: str, column: str, prefix: str
) -> str:
    """`<접두어>-YYYYMMDD-NNN`. 번호는 사람이 적지 않는다 — 중복과 빠짐을 서버가 막는다."""
    head = f"{prefix}-{business_today():%Y%m%d}-"
    used = connection.execute(
        text(
            f"SELECT {column} FROM {table} WHERE {_S} "
            f"AND {column} LIKE :prefix ORDER BY {column} DESC LIMIT 1"
        ),
        {**_scope(scoped), "prefix": head + "%"},
    ).scalar_one_or_none()
    return f"{head}{(int(used[-3:]) + 1) if used else 1:03d}"
