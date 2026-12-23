"""POP 기준정보 — 단말과 현장 작업자 (DSN-22 F01·F02, 화면 T-20).

둘 다 공통 엔진(`fs.common.master`)에 **선언**만 한다. 목록·중복·참조·저장 SQL은 거기 한 벌뿐이다.

작업자는 **POP가 자기 것으로 가진다**(Q2). MES 작업자와 코드가 같아도 다른 행이다 —
독립 솔루션 원칙대로 마스터는 각자 소유하고, 가져갈 때 코드로 잇는다(없으면 거부).
`code`가 곧 **작업자 바코드**다.
"""

from __future__ import annotations

from typing import Any

from fs.common import master
from fs.common.auth import AuthContext

MODULE = "pop"

TERMINAL = master.Master(
    module=MODULE,
    table="pop.terminal",
    columns=("code", "name", "kind", "mode", "location_code", "is_active"),
    sort={"code": "code", "name": "name", "mode": "mode"},
    default_sort="mode ASC, code ASC",
    unique=("code",),
    filters={"mode": "mode", "isActive": "is_active"},
    references=(
        master.Reference("pop.session", "terminal_id", "단말 세션"),
        master.Reference("pop.call", "terminal_id", "호출"),
    ),
    not_found="단말을 찾을 수 없습니다.",
    duplicate_field="code",
    duplicate_message="이미 있는 단말 코드입니다.",
    referenced_message="세션이나 호출 기록이 있는 단말은 삭제할 수 없습니다. 사용 안 함으로 바꾸세요.",
)
OPERATOR = master.Master(
    module=MODULE,
    table="pop.operator",
    columns=("code", "name", "role", "hr_employee_code", "is_active"),
    sort={"code": "code", "name": "name", "role": "role"},
    default_sort="code ASC",
    unique=("code",),
    filters={"role": "role", "isActive": "is_active"},
    references=(
        master.Reference("pop.session", "operator_id", "단말 세션"),
        master.Reference("pop.call", "operator_id", "호출"),
    ),
    not_found="작업자를 찾을 수 없습니다.",
    duplicate_field="code",
    duplicate_message="이미 있는 작업자 코드입니다. 코드가 곧 작업자 바코드입니다.",
    referenced_message="세션이나 호출 기록이 있는 작업자는 삭제할 수 없습니다. 사용 안 함으로 바꾸세요.",
)


def terminals(context: AuthContext, **kwargs):
    return master.listing(TERMINAL, context, **kwargs)


def create_terminal(context: AuthContext, values: dict[str, Any], key: str):
    return master.create(TERMINAL, context, values, key)


def update_terminal(
    context: AuthContext, row_id: int, values: dict[str, Any], key: str
):
    return master.update(TERMINAL, context, row_id, values, key)


def delete_terminal(context: AuthContext, row_id: int, key: str) -> None:
    master.delete(TERMINAL, context, row_id, key)


def operators(context: AuthContext, **kwargs):
    return master.listing(OPERATOR, context, **kwargs)


def create_operator(context: AuthContext, values: dict[str, Any], key: str):
    return master.create(OPERATOR, context, values, key)


def update_operator(
    context: AuthContext, row_id: int, values: dict[str, Any], key: str
):
    return master.update(OPERATOR, context, row_id, values, key)


def delete_operator(context: AuthContext, row_id: int, key: str) -> None:
    master.delete(OPERATOR, context, row_id, key)
