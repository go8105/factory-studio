"""개발 프로젝트와 단계 게이트 (DSN-24 F31·F32·Q5, 화면 PD-08).

    기획(PLAN) → 설계(DESIGN) → 시작(PROTO) → 양산 승인(MASS)

**게이트 넷은 프로젝트를 만들 때 함께 생긴다.** 사람이 단계를 빠뜨리거나 순서를 바꿔 만들
거리가 아니다 — 계획일만 시작일과 목표일 사이로 고르게 놓고, 뒤에 고친다.

**통과는 두 가지를 함께 본다**(Q5): 앞 게이트가 모두 통과했고, 이 게이트의 **필수 산출물이
모두 완료**여야 한다. 불합격한 게이트는 다시 열어 재판정한다 — 통과한 게이트는 되돌리지
않는다.
"""

from __future__ import annotations

from typing import Any

from sqlalchemy import Connection, text

from fs.common.auth import AuthContext
from fs.common.engine import action, read
from fs.common.master import present
from fs.common.scope import read_scope
from fs.plm.service import (
    _S,
    MODULE,
    _conflict,
    _exists,
    _invalid,
    _missing,
    _row,
    _scope,
    next_no,
)

# 순서는 DB CHECK(seq 1~4)와 같다. 화면 이름은 프런트가 붙인다.
GATE_KINDS = ("PLAN", "DESIGN", "PROTO", "MASS")
# 불합격은 되돌릴 수 있다. 통과는 되돌리지 않는다 — 뒤 게이트가 이미 그것을 믿고 지나간다.
GATE_MOVES = {("OPEN", "PASSED"), ("OPEN", "FAILED"), ("FAILED", "OPEN")}

_PROJECT_SQL = """
SELECT j.id, j.project_no, j.name, j.target_part_id, j.owner_name,
       j.start_on, j.target_on, j.status, j.created_at,
       p.part_no target_part_no, p.name target_part_name,
       (SELECT count(*) FROM plm.gate g
         WHERE g.workspace_id=j.workspace_id AND g.generation_id=j.generation_id
           AND g.project_id=j.id AND g.status='PASSED') passed_count,
       (SELECT g.gate_kind FROM plm.gate g
         WHERE g.workspace_id=j.workspace_id AND g.generation_id=j.generation_id
           AND g.project_id=j.id AND g.status <> 'PASSED'
         ORDER BY g.seq LIMIT 1) current_gate
FROM plm.project j
LEFT JOIN plm.part p ON p.workspace_id=j.workspace_id
 AND p.generation_id=j.generation_id AND p.id=j.target_part_id
WHERE j.workspace_id=:w AND j.generation_id=:g
"""
_GATE_SQL = """
SELECT g.id, g.project_id, g.gate_kind, g.seq, g.planned_on, g.status,
       g.decided_at, g.note
FROM plm.gate g
WHERE g.workspace_id=:w AND g.generation_id=:g AND g.project_id=:id
ORDER BY g.seq
"""
_DELIVERABLE_SQL = """
SELECT d.id, d.gate_id, d.seq, d.name, d.is_required, d.done_at,
       d.document_revision_id, c.doc_no, c.title doc_title, v.rev doc_rev
FROM plm.gate_deliverable d
LEFT JOIN plm.document_revision v ON v.workspace_id=d.workspace_id
 AND v.generation_id=d.generation_id AND v.id=d.document_revision_id
LEFT JOIN plm.document c ON c.workspace_id=v.workspace_id
 AND c.generation_id=v.generation_id AND c.id=v.document_id
WHERE d.workspace_id=:w AND d.generation_id=:g AND d.gate_id = ANY(:ids)
ORDER BY d.gate_id, d.seq
"""
# 게이트 넷을 한 번에. 계획일은 시작일과 목표일 사이를 넷으로 나눠 놓는다.
_MAKE_GATES = """
INSERT INTO plm.gate (workspace_id, generation_id, project_id, gate_kind, seq,
                      planned_on)
SELECT :w, :g, :project, k.kind, k.seq,
       CAST(:start_on AS date)
         + ((CAST(:target_on AS date) - CAST(:start_on AS date)) * k.seq / 4)
FROM (VALUES ('PLAN', 1), ('DESIGN', 2), ('PROTO', 3), ('MASS', 4)) k(kind, seq)
"""


def _rows(connection: Connection, scoped: AuthContext, sql: str, **params: Any):
    found = connection.execute(text(sql), {**_scope(scoped), **params}).mappings()
    return [present(row) for row in found]


def _project(connection: Connection, scoped: AuthContext, project_id: int):
    found = _row(connection, scoped, _PROJECT_SQL + " AND j.id=:id", id=project_id)
    if found is None:
        raise _missing("개발 프로젝트를 찾을 수 없습니다.")
    return present(found)


def _detail(connection: Connection, scoped: AuthContext, project_id: int):
    """프로젝트 한 건과 그 게이트·산출물. 같은 트랜잭션에서 읽는다."""
    head = _project(connection, scoped, project_id)
    gates = _rows(connection, scoped, _GATE_SQL, id=project_id)
    items = _rows(
        connection, scoped, _DELIVERABLE_SQL, ids=[gate["id"] for gate in gates]
    )
    for gate in gates:
        gate["deliverables"] = [i for i in items if i["gateId"] == gate["id"]]
    return {**head, "gates": gates}


def projects(context: AuthContext) -> list[dict[str, Any]]:
    with read() as connection:
        scoped = read_scope(connection, context, MODULE)
        return _rows(connection, scoped, _PROJECT_SQL + " ORDER BY j.project_no DESC")


def project(context: AuthContext, project_id: int) -> dict[str, Any]:
    with read() as connection:
        scoped = read_scope(connection, context, MODULE)
        return _detail(connection, scoped, project_id)


def create_project(context: AuthContext, values: dict[str, Any], key: str):
    """프로젝트 한 건과 **게이트 넷**. 번호는 서버가 센다."""

    def run(connection: Connection, scoped: AuthContext):
        if not _exists(connection, scoped, "plm.part", values.get("target_part_id")):
            raise _invalid("target_part_id", "현재 공간의 설계 품목을 고르세요.")
        if values["target_on"] < values["start_on"]:
            raise _invalid("target_on", "양산 목표일은 시작일 뒤여야 합니다.")
        no = next_no(connection, scoped, "plm.project", "project_no", "PRJ")
        project_id = connection.execute(
            text(
                "INSERT INTO plm.project (workspace_id, generation_id, project_no, "
                "name, target_part_id, owner_name, start_on, target_on) VALUES "
                "(:w, :g, :no, :name, :part, :owner, :start_on, :target_on) "
                "RETURNING id"
            ),
            {
                **_scope(scoped),
                "no": no,
                "name": values["name"],
                "part": values.get("target_part_id"),
                "owner": values["owner_name"],
                "start_on": values["start_on"],
                "target_on": values["target_on"],
            },
        ).scalar_one()
        connection.execute(
            text(_MAKE_GATES),
            {
                **_scope(scoped),
                "project": project_id,
                "start_on": values["start_on"],
                "target_on": values["target_on"],
            },
        )
        return _detail(connection, scoped, project_id), "plm_project", project_id

    return action(MODULE, context, "plm.project.create", key, values, run, 201)


def update_project(
    context: AuthContext, project_id: int, values: dict[str, Any], key: str
):
    """이름·담당·일정·상태·대상 품목. 게이트 계획일은 따로 고친다."""

    def run(connection: Connection, scoped: AuthContext):
        head = _project(connection, scoped, project_id)
        if "target_part_id" in values and not _exists(
            connection, scoped, "plm.part", values["target_part_id"]
        ):
            raise _invalid("target_part_id", "현재 공간의 설계 품목을 고르세요.")
        start = values.get("start_on", head["startOn"])
        target = values.get("target_on", head["targetOn"])
        if str(target) < str(start):
            raise _invalid("target_on", "양산 목표일은 시작일 뒤여야 합니다.")
        changed = {
            k: v
            for k, v in values.items()
            if k
            in (
                "name",
                "target_part_id",
                "owner_name",
                "start_on",
                "target_on",
                "status",
            )
        }
        if changed:
            sets = ", ".join(f"{column}=:{column}" for column in changed)
            connection.execute(
                text(f"UPDATE plm.project SET {sets} WHERE {_S} AND id=:id"),
                {**_scope(scoped), "id": project_id, **changed},
            )
        return _detail(connection, scoped, project_id), "plm_project", project_id

    body = {"id": project_id, **values}
    return action(MODULE, context, "plm.project.update", key, body, run)


def _gate(connection: Connection, scoped: AuthContext, gate_id: int):
    found = _row(
        connection,
        scoped,
        "SELECT g.id, g.project_id, g.gate_kind, g.seq, g.status, j.status "
        "project_status FROM plm.gate g "
        "JOIN plm.project j ON j.workspace_id=g.workspace_id "
        " AND j.generation_id=g.generation_id AND j.id=g.project_id "
        "WHERE g.workspace_id=:w AND g.generation_id=:g AND g.id=:id",
        id=gate_id,
    )
    if found is None:
        raise _missing("게이트를 찾을 수 없습니다.")
    if found["project_status"] != "ACTIVE":
        raise _conflict(
            "진행 중인 프로젝트에서만 게이트를 다룹니다.",
            "PROJECT_NOT_ACTIVE",
            current=found["project_status"],
        )
    return found


def move_gate(context: AuthContext, gate_id: int, values: dict[str, Any], key: str):
    """판정. **앞 게이트가 모두 통과**하고 **필수 산출물이 모두 완료**여야 통과한다."""

    def run(connection: Connection, scoped: AuthContext):
        gate = _gate(connection, scoped, gate_id)
        to = values["to"]
        if (gate["status"], to) not in GATE_MOVES:
            raise _conflict(
                "그 상태로는 옮길 수 없습니다.",
                "GATE_MOVE_NOT_ALLOWED",
                current=gate["status"],
            )
        note = (values.get("note") or "").strip() or None
        if to == "PASSED":
            behind = _row(
                connection,
                scoped,
                f"SELECT count(*) n FROM plm.gate WHERE {_S} AND project_id=:p "
                "AND seq < :seq AND status <> 'PASSED'",
                p=gate["project_id"],
                seq=gate["seq"],
            )
            if behind["n"]:
                raise _conflict(
                    "앞 게이트를 먼저 통과시키세요.",
                    "GATE_OUT_OF_ORDER",
                    pending=behind["n"],
                )
            pending = _row(
                connection,
                scoped,
                f"SELECT count(*) n FROM plm.gate_deliverable WHERE {_S} "
                "AND gate_id=:id AND is_required AND done_at IS NULL",
                id=gate_id,
            )
            if pending["n"]:
                raise _conflict(
                    "필수 산출물이 남았습니다.",
                    "DELIVERABLE_PENDING",
                    pending=pending["n"],
                )
        if to == "FAILED" and not note:
            raise _invalid("note", "불합격 사유를 적으세요.")
        connection.execute(
            text(
                f"UPDATE plm.gate SET status=:to, note=:note, decided_at="
                f"{'NULL' if to == 'OPEN' else 'clock_timestamp()'} "
                f"WHERE {_S} AND id=:id"
            ),
            {**_scope(scoped), "id": gate_id, "to": to, "note": note},
        )
        return (
            _detail(connection, scoped, gate["project_id"]),
            "plm_gate",
            gate_id,
        )

    body = {"gate": gate_id, **values}
    return action(MODULE, context, "plm.gate.move", key, body, run)


def update_gate(context: AuthContext, gate_id: int, planned_on: Any, key: str):
    """계획일만 고친다. 판정은 `move_gate`가 한다."""

    def run(connection: Connection, scoped: AuthContext):
        gate = _gate(connection, scoped, gate_id)
        connection.execute(
            text(f"UPDATE plm.gate SET planned_on=:on WHERE {_S} AND id=:id"),
            {**_scope(scoped), "id": gate_id, "on": planned_on},
        )
        return _detail(connection, scoped, gate["project_id"]), "plm_gate", gate_id

    body = {"gate": gate_id, "planned_on": planned_on}
    return action(MODULE, context, "plm.gate.update", key, body, run)


def _open_gate(connection: Connection, scoped: AuthContext, gate_id: int):
    """산출물 목록을 바꿀 수 있는 상태인지. 판정한 게이트의 체크리스트는 그대로 둔다."""
    gate = _gate(connection, scoped, gate_id)
    if gate["status"] != "OPEN":
        raise _conflict(
            "판정한 게이트의 산출물은 바꿀 수 없습니다.",
            "GATE_DECIDED",
            current=gate["status"],
        )
    return gate


def add_deliverable(
    context: AuthContext, gate_id: int, values: dict[str, Any], key: str
):
    """산출물 한 줄. 순서는 서버가 센다."""

    def run(connection: Connection, scoped: AuthContext):
        gate = _open_gate(connection, scoped, gate_id)
        revision = values.get("document_revision_id")
        if not _exists(connection, scoped, "plm.document_revision", revision):
            raise _invalid("document_revision_id", "현재 공간의 문서를 고르세요.")
        seq = connection.execute(
            text(
                f"SELECT COALESCE(max(seq), 0) + 1 FROM plm.gate_deliverable "
                f"WHERE {_S} AND gate_id=:id"
            ),
            {**_scope(scoped), "id": gate_id},
        ).scalar_one()
        connection.execute(
            text(
                "INSERT INTO plm.gate_deliverable (workspace_id, generation_id, "
                "gate_id, seq, name, is_required, document_revision_id) VALUES "
                "(:w, :g, :gate, :seq, :name, :required, :revision)"
            ),
            {
                **_scope(scoped),
                "gate": gate_id,
                "seq": seq,
                "name": values["name"],
                "required": values.get("is_required", True),
                "revision": revision,
            },
        )
        return (
            _detail(connection, scoped, gate["project_id"]),
            "plm_gate_deliverable",
            gate_id,
        )

    body = {"gate": gate_id, **values}
    return action(MODULE, context, "plm.gate_deliverable.add", key, body, run, 201)


def _deliverable(connection: Connection, scoped: AuthContext, row_id: int):
    found = _row(
        connection,
        scoped,
        f"SELECT id, gate_id FROM plm.gate_deliverable WHERE {_S} AND id=:id",
        id=row_id,
    )
    if found is None:
        raise _missing("산출물을 찾을 수 없습니다.")
    return found


def set_deliverable_done(context: AuthContext, row_id: int, done: bool, key: str):
    """완료 표시를 켜고 끈다. 게이트가 열려 있을 때만."""

    def run(connection: Connection, scoped: AuthContext):
        found = _deliverable(connection, scoped, row_id)
        gate = _open_gate(connection, scoped, found["gate_id"])
        connection.execute(
            text(
                f"UPDATE plm.gate_deliverable SET done_at="
                f"{'clock_timestamp()' if done else 'NULL'} WHERE {_S} AND id=:id"
            ),
            {**_scope(scoped), "id": row_id},
        )
        return (
            _detail(connection, scoped, gate["project_id"]),
            "plm_gate_deliverable",
            row_id,
        )

    body = {"id": row_id, "done": done}
    return action(MODULE, context, "plm.gate_deliverable.done", key, body, run)


def delete_deliverable(context: AuthContext, row_id: int, key: str):
    def run(connection: Connection, scoped: AuthContext):
        found = _deliverable(connection, scoped, row_id)
        gate = _open_gate(connection, scoped, found["gate_id"])
        connection.execute(
            text(f"DELETE FROM plm.gate_deliverable WHERE {_S} AND id=:id"),
            {**_scope(scoped), "id": row_id},
        )
        return (
            _detail(connection, scoped, gate["project_id"]),
            "plm_gate_deliverable",
            row_id,
        )

    return action(
        MODULE, context, "plm.gate_deliverable.delete", key, {"id": row_id}, run
    )
