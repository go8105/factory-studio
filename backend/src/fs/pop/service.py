"""POP 단말 세션 — 시작·교대·종료 (DSN-22 F02, 화면 T-01).

현장은 로그인 화면이 아니라 **작업자 바코드**로 단말을 연다. 단말 하나에 열린 세션은 하나뿐이고
(DB 부분 유니크 인덱스가 받친다), 다른 작업자가 바코드를 찍으면 **교대**다 — 앞사람 세션을
닫고 새로 연다. 한 트랜잭션에서 한다: 둘로 나누면 아무도 열려 있지 않은 순간이 생긴다.

**작업자 역할과 단말 모드가 맞아야 한다.** 생산 단말에 창고 전용 작업자를 세우면 그 단말의
화면이 그 사람에게 쓸모가 없다. 역할 BOTH는 양쪽 다 선다.
"""

from __future__ import annotations

from typing import Any

from sqlalchemy import Connection, text

from fs.common.auth import AuthContext
from fs.common.engine import action, read
from fs.common.errors import ApiError
from fs.common.master import present
from fs.common.scope import read_scope

MODULE = "pop"
_S = "workspace_id=:w AND generation_id=:g"
# 단말 모드별로 설 수 있는 작업자 역할.
_ROLES = {"PRODUCTION": ("PRODUCTION", "BOTH"), "WAREHOUSE": ("WAREHOUSE", "BOTH")}

SESSION_SQL = """
SELECT s.id, s.started_at, s.ended_at, t.code terminal_code, t.name terminal_name,
       t.kind terminal_kind, t.mode terminal_mode, t.location_code,
       o.code operator_code, o.name operator_name, o.role operator_role
FROM pop.session s
JOIN pop.terminal t ON t.workspace_id=s.workspace_id
 AND t.generation_id=s.generation_id AND t.id=s.terminal_id
JOIN pop.operator o ON o.workspace_id=s.workspace_id
 AND o.generation_id=s.generation_id AND o.id=s.operator_id
WHERE s.workspace_id=:w AND s.generation_id=:g
"""


def _scope(context: AuthContext) -> dict[str, int]:
    return {"w": context.workspace_id, "g": context.generation_id}


def _invalid(field: str, message: str) -> ApiError:
    return ApiError(
        400,
        "VALIDATION_FAILED",
        "입력값을 확인해 주세요.",
        {"fields": {field: message}},
    )


def _row(connection: Connection, scoped: AuthContext, table: str, code: str):
    return (
        connection.execute(
            text(f"SELECT * FROM pop.{table} WHERE {_S} AND code=:code"),
            {**_scope(scoped), "code": code},
        )
        .mappings()
        .first()
    )


def _session(connection: Connection, scoped: AuthContext, where: str, **params):
    found = (
        connection.execute(text(SESSION_SQL + where), {**_scope(scoped), **params})
        .mappings()
        .first()
    )
    return None if found is None else present(found)


def current_session(context: AuthContext, terminal_code: str) -> dict[str, Any] | None:
    """그 단말에 열려 있는 세션. 없으면 None — 화면은 '작업자 바코드를 찍으세요'를 보여 준다."""
    with read() as connection:
        scoped = read_scope(connection, context, MODULE)
        if _row(connection, scoped, "terminal", terminal_code) is None:
            raise ApiError(404, "NOT_FOUND", "단말을 찾을 수 없습니다.")
        return _session(
            connection,
            scoped,
            " AND t.code=:code AND s.ended_at IS NULL",
            code=terminal_code,
        )


def start_session(context: AuthContext, values: dict[str, Any], key: str):
    """작업자 바코드로 단말을 연다. 앞사람이 있으면 **같은 트랜잭션에서** 닫고 연다(교대)."""

    def run(connection: Connection, scoped: AuthContext):
        terminal = _row(connection, scoped, "terminal", values["terminal_code"])
        if terminal is None or not terminal["is_active"]:
            raise _invalid("terminalCode", "사용 중인 단말이 아닙니다.")
        operator = _row(connection, scoped, "operator", values["operator_code"])
        if operator is None or not operator["is_active"]:
            raise _invalid(
                "operatorCode", "등록되지 않았거나 사용하지 않는 작업자입니다."
            )
        if operator["role"] not in _ROLES[terminal["mode"]]:
            raise _invalid(
                "operatorCode",
                "이 단말은 "
                + ("생산" if terminal["mode"] == "PRODUCTION" else "창고")
                + " 단말입니다. 그 역할의 작업자만 설 수 있습니다.",
            )
        handover = connection.execute(
            text(
                f"UPDATE pop.session SET ended_at=clock_timestamp() WHERE {_S} "
                "AND terminal_id=:t AND ended_at IS NULL RETURNING operator_id"
            ),
            {**_scope(scoped), "t": terminal["id"]},
        ).scalar_one_or_none()
        session_id = connection.execute(
            text(
                "INSERT INTO pop.session (workspace_id, generation_id, terminal_id, "
                "operator_id, started_at) VALUES (:w, :g, :t, :o, clock_timestamp()) "
                "RETURNING id"
            ),
            {**_scope(scoped), "t": terminal["id"], "o": operator["id"]},
        ).scalar_one()
        body = _session(connection, scoped, " AND s.id=:id", id=session_id)
        # 교대인지 처음 여는 것인지 화면이 말해 줄 수 있게 알려 준다(같은 사람이 다시 찍어도 교대다).
        body["handover"] = handover is not None
        return body, "session", session_id

    return action(MODULE, context, "pop.session.start", key, values, run, 201)


def end_session(context: AuthContext, terminal_code: str, key: str):
    """단말을 닫는다. 이미 닫혀 있으면 404 — 아무 일도 하지 않았다고 말한다."""

    def run(connection: Connection, scoped: AuthContext):
        session_id = connection.execute(
            text(
                "UPDATE pop.session s SET ended_at=clock_timestamp() "
                "FROM pop.terminal t "
                "WHERE s.workspace_id=:w AND s.generation_id=:g "
                "AND t.workspace_id=s.workspace_id AND t.generation_id=s.generation_id "
                "AND t.id=s.terminal_id AND t.code=:code AND s.ended_at IS NULL "
                "RETURNING s.id"
            ),
            {**_scope(scoped), "code": terminal_code},
        ).scalar_one_or_none()
        if session_id is None:
            raise ApiError(404, "NOT_FOUND", "열려 있는 세션이 없습니다.")
        return (
            _session(connection, scoped, " AND s.id=:id", id=session_id),
            "session",
            session_id,
        )

    return action(
        MODULE, context, "pop.session.end", key, {"terminalCode": terminal_code}, run
    )
