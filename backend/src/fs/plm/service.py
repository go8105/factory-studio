"""PLM 공통 조각 — 범위·오류·행 읽기.

기준정보 선언은 `masters.py`, 리비전 규칙은 `design.py`에 있다. 여기 두는 것은 둘이 함께
쓰는 짧은 것들뿐이다. 본보기는 `fs/tms/service.py`.
"""

from __future__ import annotations

from typing import Any

from sqlalchemy import Connection, text

from fs.common.auth import AuthContext
from fs.common.clock import business_today
from fs.common.errors import ApiError
from fs.common.master import camel

MODULE = "plm"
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


def next_rev(current: str | None) -> str:
    """A → B → … → Z → AA → AB … 두 글자까지(DB CHECK가 `^[A-Z]{1,2}$`다).

    리비전 글자는 사람이 적지 않는다 — 중복과 건너뜀을 막으려고 서버가 센다.
    """
    if not current:
        return "A"
    number = 0
    for ch in current:
        number = number * 26 + (ord(ch) - 64)
    number += 1
    if number > 26 * 26 + 26:
        raise _conflict(
            "리비전 글자를 다 썼습니다. 새 부품 번호로 나누세요.",
            "REVISION_EXHAUSTED",
            current=current,
        )
    letters = ""
    while number:
        number, rest = divmod(number - 1, 26)
        letters = chr(65 + rest) + letters
    return letters


def next_no(
    connection: Connection, scoped: AuthContext, table: str, column: str, prefix: str
) -> str:
    """`<접두어>-YYYYMMDD-NNN`. 번호도 사람이 적지 않는다 — 중복과 빠짐을 서버가 막는다."""
    head = f"{prefix}-{business_today():%Y%m%d}-"
    used = connection.execute(
        text(
            f"SELECT {column} FROM {table} WHERE {_S} "
            f"AND {column} LIKE :prefix ORDER BY {column} DESC LIMIT 1"
        ),
        {**_scope(scoped), "prefix": head + "%"},
    ).scalar_one_or_none()
    return f"{head}{(int(used[-3:]) + 1) if used else 1:03d}"
