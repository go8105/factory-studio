"""POP 호출 — 자재·품질·보전·관리자 부르기 (DSN-22 F34, 화면 T-16·T-22).

현장이 멈추는 이유의 절반은 "사람을 부를 길이 없어서"다. 호출은 **POP 안에서만** 산다 —
CMMS 작업요청으로 넘기지 않는다(Q4). 현황판과 관리 화면만 본다.

단말·종류당 진행 중인 호출은 하나다(DB 부분 유니크 인덱스). 같은 단말에서 자재를 두 번
부르면 두 줄이 아니라 "이미 불렀습니다"다 — 재촉은 새 호출이 아니라 같은 호출의 기다림이다.

상태는 **OPEN → ACK → DONE** 한 방향이다. 누가 받았는지(ACK) 없이 끝낼 수 없다.
"""

from __future__ import annotations

from typing import Any

from sqlalchemy import Connection, text

from fs.common.auth import AuthContext
from fs.common.engine import action, read
from fs.common.errors import ApiError
from fs.common.master import present
from fs.common.scope import read_scope
from fs.pop.entries import _open_session
from fs.pop.service import MODULE, _invalid, _scope

_S = "workspace_id=:w AND generation_id=:g"
# 조인한 질의에서는 별칭을 붙여 쓴다.
_CS = "c.workspace_id=:w AND c.generation_id=:g"

KIND_LABEL = {
    "MATERIAL": "자재",
    "QUALITY": "품질",
    "MAINTENANCE": "보전",
    "SUPERVISOR": "관리자",
}

CALL_SQL = """
SELECT c.id, c.call_no, c.call_kind, c.status, c.raised_at, c.acked_at, c.done_at,
       c.responder_name, c.note, t.code terminal_code, t.name terminal_name,
       t.location_code, o.code operator_code, o.name operator_name
FROM pop.call c
JOIN pop.terminal t ON t.workspace_id=c.workspace_id
 AND t.generation_id=c.generation_id AND t.id=c.terminal_id
JOIN pop.operator o ON o.workspace_id=c.workspace_id
 AND o.generation_id=c.generation_id AND o.id=c.operator_id
WHERE c.workspace_id=:w AND c.generation_id=:g
"""


def _one(connection: Connection, scoped: AuthContext, call_id: int):
    return present(
        connection.execute(
            text(CALL_SQL + " AND c.id=:id"), {**_scope(scoped), "id": call_id}
        )
        .mappings()
        .one()
    )


def _open_call(connection: Connection, scoped: AuthContext, call_no: str):
    found = (
        connection.execute(
            text(CALL_SQL + " AND c.call_no=:no"), {**_scope(scoped), "no": call_no}
        )
        .mappings()
        .first()
    )
    if found is None:
        raise ApiError(404, "NOT_FOUND", "호출을 찾을 수 없습니다.")
    return found


def raise_call(context: AuthContext, values: dict[str, Any], key: str):
    """현장이 사람을 부른다. 같은 단말·종류로 이미 부른 것이 있으면 **그것을 돌려준다**."""

    def run(connection: Connection, scoped: AuthContext):
        terminal, session = _open_session(connection, scoped, values["terminal_code"])
        kind = values["call_kind"]
        # 유니크 인덱스가 터지기 전에 현장 말로 막는다 — 재촉은 새 호출이 아니다.
        already = connection.execute(
            text(
                f"SELECT id FROM pop.call WHERE {_S} AND terminal_id=:t "
                "AND call_kind=:k AND status <> 'DONE'"
            ),
            {**_scope(scoped), "t": terminal["id"], "k": kind},
        ).scalar_one_or_none()
        if already is not None:
            raise ApiError(
                409,
                "PRECONDITION_NOT_MET",
                f"{KIND_LABEL[kind]} 호출은 이미 올려 두었습니다. 오는 중입니다.",
                {"reason": "ALREADY_OPEN"},
            )
        call_no = connection.execute(
            text(
                "WITH s AS (SELECT 'CL-' || to_char(clock_timestamp() AT TIME ZONE "
                "'Asia/Seoul', 'YYYYMMDD') || '-' stem) "
                "SELECT s.stem || lpad(CAST(count(c.id) + 1 AS text), 3, '0') FROM s "
                f"LEFT JOIN pop.call c ON {_CS} AND c.call_no LIKE s.stem || '%' "
                "GROUP BY s.stem"
            ),
            _scope(scoped),
        ).scalar_one()
        call_id = connection.execute(
            text(
                "INSERT INTO pop.call (workspace_id, generation_id, call_no, terminal_id, "
                "operator_id, call_kind, raised_at, status, note) "
                "VALUES (:w, :g, :no, :t, :o, :k, clock_timestamp(), 'OPEN', :note) "
                "RETURNING id"
            ),
            {
                **_scope(scoped),
                "no": call_no,
                "t": terminal["id"],
                "o": session["operator_id"],
                "k": kind,
                "note": values.get("note"),
            },
        ).scalar_one()
        return _one(connection, scoped, call_id), "call", call_id

    return action(MODULE, context, "pop.call.raise", key, values, run, 201)


def ack_call(context: AuthContext, call_no: str, values: dict[str, Any], key: str):
    """받았다. **누가** 받았는지를 함께 적는다 — 현장이 기다릴 사람을 안다."""

    def run(connection: Connection, scoped: AuthContext):
        call = _open_call(connection, scoped, call_no)
        if call["status"] != "OPEN":
            raise _invalid("callNo", "이미 받은 호출입니다.")
        responder = (values.get("responder_name") or "").strip()
        if not responder:
            raise _invalid("responderName", "받는 사람 이름이 필요합니다.")
        connection.execute(
            text(
                f"UPDATE pop.call SET status='ACK', acked_at=clock_timestamp(), "
                f"responder_name=:name WHERE {_S} AND id=:id"
            ),
            {**_scope(scoped), "id": call["id"], "name": responder},
        )
        return _one(connection, scoped, call["id"]), "call", call["id"]

    return action(MODULE, context, "pop.call.ack", key, {"callNo": call_no}, run)


def finish_call(context: AuthContext, call_no: str, key: str):
    """끝냈다. 받지 않은 호출은 끝낼 수 없다 — 아무도 가지 않았는데 끝날 수는 없다."""

    def run(connection: Connection, scoped: AuthContext):
        call = _open_call(connection, scoped, call_no)
        if call["status"] == "DONE":
            raise _invalid("callNo", "이미 끝난 호출입니다.")
        if call["status"] != "ACK":
            raise _invalid("callNo", "아직 아무도 받지 않았습니다. 먼저 받으세요.")
        connection.execute(
            text(
                f"UPDATE pop.call SET status='DONE', done_at=clock_timestamp() "
                f"WHERE {_S} AND id=:id"
            ),
            {**_scope(scoped), "id": call["id"]},
        )
        return _one(connection, scoped, call["id"]), "call", call["id"]

    return action(MODULE, context, "pop.call.finish", key, {"callNo": call_no}, run)


def list_calls(
    context: AuthContext,
    terminal: str | None,
    status: str | None,
    offset: int,
    limit: int,
) -> tuple[list[dict[str, Any]], int]:
    """호출 목록(T-22). 기본은 전부 — 끝난 것도 보여야 "얼마나 걸렸나"를 말할 수 있다."""
    where = ""
    params: dict[str, Any] = {"terminal": terminal, "status": status}
    if terminal:
        where += " AND t.code=:terminal"
    if status:
        where += " AND c.status=:status"
    with read() as connection:
        scoped = read_scope(connection, context, MODULE)
        params |= _scope(scoped)
        total = connection.execute(
            text(
                "SELECT count(*) FROM pop.call c JOIN pop.terminal t "
                "ON t.workspace_id=c.workspace_id AND t.generation_id=c.generation_id "
                f"AND t.id=c.terminal_id WHERE {_CS}" + where
            ),
            params,
        ).scalar_one()
        rows = connection.execute(
            text(
                CALL_SQL
                + where
                + " ORDER BY c.raised_at DESC, c.id DESC OFFSET :offset LIMIT :limit"
            ),
            {**params, "offset": offset, "limit": limit},
        ).mappings()
        return [present(r) for r in rows], total
