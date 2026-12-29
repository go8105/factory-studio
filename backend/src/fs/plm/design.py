"""리비전 — 품목 리비전과 문서 리비전 (DSN-24 F02·F03·F04, 화면 PD-02·PD-05).

리비전은 기준정보가 아니다. **상태가 있고 배포 뒤에는 불변이라** 공통 Master 엔진에 넣지 않는다.

    작업 중(WORKING) ⇄ 검토(REVIEW) → 배포(RELEASED) → 폐기(OBSOLETE)

**배포는 여기서 하지 않는다 — ECO만 배포한다**(F23, 1e). DB도 그렇게 막아 둔다: `RELEASED`·
`OBSOLETE`는 `released_at`과 `eco_id`가 둘 다 있어야 성립한다. 그래서 1c에서 만들 수 있는 것은
작업 중과 검토 중까지다.

**리비전 글자는 사람이 적지 않는다**(`next_rev`). 중복과 건너뜀을 서버가 막는다.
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
    _invalid,
    _missing,
    _row,
    _scope,
    next_rev,
)

# 손댈 수 있는 상태. 배포·폐기본은 읽기만 한다.
DRAFT = ("WORKING", "REVIEW")
SPEC_COLUMNS = (
    "material",
    "unit_weight_kg",
    "dimensions",
    "color",
    "surface",
    "spec_note",
)

_PART_REVISION_SQL = """
SELECT r.id, r.part_id, r.rev, r.status, r.material, r.unit_weight_kg,
       r.dimensions, r.color, r.surface, r.spec_note, r.released_at,
       r.obsoleted_at, r.created_at, e.eco_no,
       (SELECT count(*) FROM plm.bom_line b
         WHERE b.workspace_id=r.workspace_id AND b.generation_id=r.generation_id
           AND b.parent_revision_id=r.id) bom_line_count
FROM plm.part_revision r
LEFT JOIN plm.eco e ON e.workspace_id=r.workspace_id
 AND e.generation_id=r.generation_id AND e.id=r.eco_id
WHERE r.workspace_id=:w AND r.generation_id=:g
"""
_DOCUMENT_REVISION_SQL = """
SELECT r.id, r.document_id, r.rev, r.status, r.description, r.released_at,
       r.created_at, e.eco_no
FROM plm.document_revision r
LEFT JOIN plm.eco e ON e.workspace_id=r.workspace_id
 AND e.generation_id=r.generation_id AND e.id=r.eco_id
WHERE r.workspace_id=:w AND r.generation_id=:g
"""


def _rows(connection: Connection, scoped: AuthContext, sql: str, **params: Any):
    found = connection.execute(text(sql), {**_scope(scoped), **params}).mappings()
    return [present(row) for row in found]


def _revision(
    connection: Connection, scoped: AuthContext, sql: str, revision_id: int
) -> dict[str, Any]:
    found = _row(connection, scoped, sql + " AND r.id=:id", id=revision_id)
    if found is None:
        raise _missing("리비전을 찾을 수 없습니다.")
    # 멱등 영수증에 그대로 들어가므로 여기서 JSON 꼴(날짜는 ISO 글자)로 바꾼다.
    return present(found)


def _draft_only(found: dict[str, Any]) -> None:
    if found["status"] not in DRAFT:
        raise _conflict(
            "배포한 리비전은 고칠 수 없습니다. 새 리비전을 만드세요.",
            "REVISION_RELEASED",
            current=found["status"],
        )


def _owner(
    connection: Connection, scoped: AuthContext, table: str, row_id: int, what: str
) -> None:
    if (
        connection.execute(
            text(f"SELECT 1 FROM {table} WHERE {_S} AND id=:id"),
            {**_scope(scoped), "id": row_id},
        ).first()
        is None
    ):
        raise _missing(f"{what}을(를) 찾을 수 없습니다.")


# ---- 품목 리비전 (PD-02) ----
def part_revisions(context: AuthContext, part_id: int) -> list[dict[str, Any]]:
    """한 품목의 리비전 전부. 최신 글자가 위로 온다."""
    with read() as connection:
        scoped = read_scope(connection, context, MODULE)
        return _rows(
            connection,
            scoped,
            _PART_REVISION_SQL + " AND r.part_id=:part ORDER BY r.rev DESC",
            part=part_id,
        )


def create_part_revision(context: AuthContext, part_id: int, key: str):
    """다음 리비전 글자로 작업 중 한 건. **작업 중 리비전이 이미 있으면 거절한다.**"""

    def run(connection: Connection, scoped: AuthContext):
        _owner(connection, scoped, "plm.part", part_id, "설계 품목")
        rows = _rows(
            connection,
            scoped,
            _PART_REVISION_SQL + " AND r.part_id=:part ORDER BY r.rev DESC",
            part=part_id,
        )
        open_one = next((r for r in rows if r["status"] in DRAFT), None)
        if open_one is not None:
            raise _conflict(
                "아직 배포하지 않은 리비전이 있습니다. 그것부터 끝내세요.",
                "REVISION_IN_PROGRESS",
                rev=open_one["rev"],
            )
        rev = next_rev(rows[0]["rev"] if rows else None)
        revision_id = connection.execute(
            text(
                "INSERT INTO plm.part_revision (workspace_id, generation_id, "
                "part_id, rev, status) VALUES (:w, :g, :part, :rev, 'WORKING') "
                "RETURNING id"
            ),
            {**_scope(scoped), "part": part_id, "rev": rev},
        ).scalar_one()
        return (
            _revision(connection, scoped, _PART_REVISION_SQL, revision_id),
            "plm_part_revision",
            revision_id,
        )

    return action(
        MODULE, context, "plm.part_revision.create", key, {"part": part_id}, run, 201
    )


def update_part_revision(
    context: AuthContext, revision_id: int, values: dict[str, Any], key: str
):
    """사양 속성을 고친다(F03). 작업 중·검토 중만. 비우면 '없음'이다."""

    def run(connection: Connection, scoped: AuthContext):
        found = _revision(connection, scoped, _PART_REVISION_SQL, revision_id)
        _draft_only(found)
        changed = {k: v for k, v in values.items() if k in SPEC_COLUMNS}
        if changed:
            sets = ", ".join(f"{column}=:{column}" for column in changed)
            connection.execute(
                text(f"UPDATE plm.part_revision SET {sets} WHERE {_S} AND id=:id"),
                {**_scope(scoped), "id": revision_id, **changed},
            )
        return (
            _revision(connection, scoped, _PART_REVISION_SQL, revision_id),
            "plm_part_revision",
            revision_id,
        )

    body = {"id": revision_id, **values}
    return action(MODULE, context, "plm.part_revision.update", key, body, run)


def move_part_revision(context: AuthContext, revision_id: int, to: str, key: str):
    """작업 중 ⇄ 검토. **배포는 여기서 하지 않는다** — ECO가 한다(F23)."""

    def run(connection: Connection, scoped: AuthContext):
        found = _revision(connection, scoped, _PART_REVISION_SQL, revision_id)
        _draft_only(found)
        if (found["status"], to) not in (("WORKING", "REVIEW"), ("REVIEW", "WORKING")):
            raise _conflict(
                "작업 중과 검토 사이에서만 옮길 수 있습니다.",
                "REVISION_MOVE_NOT_ALLOWED",
                current=found["status"],
            )
        connection.execute(
            text(f"UPDATE plm.part_revision SET status=:to WHERE {_S} AND id=:id"),
            {**_scope(scoped), "id": revision_id, "to": to},
        )
        return (
            _revision(connection, scoped, _PART_REVISION_SQL, revision_id),
            "plm_part_revision",
            revision_id,
        )

    return action(
        MODULE,
        context,
        "plm.part_revision.move",
        key,
        {"id": revision_id, "to": to},
        run,
    )


def delete_part_revision(context: AuthContext, revision_id: int, key: str) -> None:
    """잘못 만든 리비전을 지운다. 배포본은 못 지우고, BOM·문서가 걸려 있으면 거절한다."""

    def run(connection: Connection, scoped: AuthContext):
        found = _revision(connection, scoped, _PART_REVISION_SQL, revision_id)
        _draft_only(found)
        for table, column, what in (
            ("plm.bom_line", "parent_revision_id", "BOM 구성"),
            ("plm.part_document", "part_revision_id", "문서 연결"),
            ("plm.eco_item", "part_revision_id", "설계 변경 대상"),
        ):
            if _row(
                connection,
                scoped,
                f"SELECT 1 one FROM {table} WHERE {_S} AND {column}=:id",
                id=revision_id,
            ):
                raise _conflict(
                    f"{what}이(가) 걸린 리비전은 지울 수 없습니다.",
                    "REVISION_REFERENCED",
                    what=what,
                )
        connection.execute(
            text(f"DELETE FROM plm.part_revision WHERE {_S} AND id=:id"),
            {**_scope(scoped), "id": revision_id},
        )
        return None, "plm_part_revision", revision_id

    action(
        MODULE, context, "plm.part_revision.delete", key, {"id": revision_id}, run, 204
    )


# ---- 품목 ↔ 문서 연결 (PD-02 문서 탭) ----
_LINKED_SQL = """
SELECT l.id, d.doc_no, d.title, d.doc_kind, v.rev, v.status, v.description,
       l.document_revision_id
FROM plm.part_document l
JOIN plm.document_revision v ON v.workspace_id=l.workspace_id
 AND v.generation_id=l.generation_id AND v.id=l.document_revision_id
JOIN plm.document d ON d.workspace_id=v.workspace_id
 AND d.generation_id=v.generation_id AND d.id=v.document_id
WHERE l.workspace_id=:w AND l.generation_id=:g
"""


def _links(connection: Connection, scoped: AuthContext, revision_id: int):
    """같은 트랜잭션에서 읽는다 — 방금 넣은 연결을 바로 돌려줘야 한다."""
    return _rows(
        connection,
        scoped,
        _LINKED_SQL + " AND l.part_revision_id=:id ORDER BY d.doc_no, v.rev",
        id=revision_id,
    )


def linked_documents(context: AuthContext, revision_id: int) -> list[dict[str, Any]]:
    """그 품목 리비전에 걸린 문서 리비전."""
    with read() as connection:
        return _links(connection, read_scope(connection, context, MODULE), revision_id)


def link_document(
    context: AuthContext, revision_id: int, document_revision_id: int, key: str
):
    """품목 리비전 ↔ 문서 리비전(여러 대 여러). 배포한 품목 리비전의 연결은 바꾸지 않는다."""

    def run(connection: Connection, scoped: AuthContext):
        found = _revision(connection, scoped, _PART_REVISION_SQL, revision_id)
        _draft_only(found)
        if not _row(
            connection,
            scoped,
            f"SELECT 1 one FROM plm.document_revision WHERE {_S} AND id=:id",
            id=document_revision_id,
        ):
            raise _invalid(
                "document_revision_id", "현재 공간의 문서 리비전을 고르세요."
            )
        if _row(
            connection,
            scoped,
            f"SELECT 1 one FROM plm.part_document WHERE {_S} "
            "AND part_revision_id=:r AND document_revision_id=:d",
            r=revision_id,
            d=document_revision_id,
        ):
            raise _conflict("이미 걸린 문서입니다.", "DOCUMENT_ALREADY_LINKED")
        connection.execute(
            text(
                "INSERT INTO plm.part_document (workspace_id, generation_id, "
                "part_revision_id, document_revision_id) VALUES (:w, :g, :r, :d)"
            ),
            {**_scope(scoped), "r": revision_id, "d": document_revision_id},
        )
        return _links(connection, scoped, revision_id), "plm_part_document", revision_id

    body = {"id": revision_id, "document": document_revision_id}
    return action(MODULE, context, "plm.part_document.link", key, body, run, 201)


def unlink_document(context: AuthContext, revision_id: int, link_id: int, key: str):
    """연결만 끊는다. 문서 자체는 남는다."""

    def run(connection: Connection, scoped: AuthContext):
        found = _revision(connection, scoped, _PART_REVISION_SQL, revision_id)
        _draft_only(found)
        removed = connection.execute(
            text(
                f"DELETE FROM plm.part_document WHERE {_S} AND id=:id "
                "AND part_revision_id=:r"
            ),
            {**_scope(scoped), "id": link_id, "r": revision_id},
        ).rowcount
        if not removed:
            raise _missing("연결을 찾을 수 없습니다.")
        return _links(connection, scoped, revision_id), "plm_part_document", revision_id

    body = {"id": revision_id, "link": link_id}
    return action(MODULE, context, "plm.part_document.unlink", key, body, run)


# ---- 문서 리비전 (PD-05) ----
def document_revisions(context: AuthContext, document_id: int) -> list[dict[str, Any]]:
    """한 문서의 리비전 전부. 최신 글자가 위로 온다."""
    with read() as connection:
        scoped = read_scope(connection, context, MODULE)
        return _rows(
            connection,
            scoped,
            _DOCUMENT_REVISION_SQL + " AND r.document_id=:doc ORDER BY r.rev DESC",
            doc=document_id,
        )


def all_document_revisions(context: AuthContext) -> list[dict[str, Any]]:
    """문서 연결 고를 때 쓰는 전체 목록(번호·제목까지). 배포·폐기본도 고를 수 있다."""
    with read() as connection:
        scoped = read_scope(connection, context, MODULE)
        return _rows(
            connection,
            scoped,
            "SELECT r.id, d.doc_no, d.title, d.doc_kind, r.rev, r.status "
            "FROM plm.document_revision r JOIN plm.document d "
            " ON d.workspace_id=r.workspace_id AND d.generation_id=r.generation_id "
            " AND d.id=r.document_id "
            "WHERE r.workspace_id=:w AND r.generation_id=:g "
            "ORDER BY d.doc_no, r.rev DESC",
        )


def create_document_revision(context: AuthContext, document_id: int, key: str):
    """다음 리비전 글자로 작업 중 한 건. 품목 리비전과 같은 규칙이다."""

    def run(connection: Connection, scoped: AuthContext):
        _owner(connection, scoped, "plm.document", document_id, "문서")
        rows = _rows(
            connection,
            scoped,
            _DOCUMENT_REVISION_SQL + " AND r.document_id=:doc ORDER BY r.rev DESC",
            doc=document_id,
        )
        open_one = next((r for r in rows if r["status"] in DRAFT), None)
        if open_one is not None:
            raise _conflict(
                "아직 배포하지 않은 리비전이 있습니다. 그것부터 끝내세요.",
                "REVISION_IN_PROGRESS",
                rev=open_one["rev"],
            )
        rev = next_rev(rows[0]["rev"] if rows else None)
        revision_id = connection.execute(
            text(
                "INSERT INTO plm.document_revision (workspace_id, generation_id, "
                "document_id, rev, status) VALUES (:w, :g, :doc, :rev, 'WORKING') "
                "RETURNING id"
            ),
            {**_scope(scoped), "doc": document_id, "rev": rev},
        ).scalar_one()
        return (
            _revision(connection, scoped, _DOCUMENT_REVISION_SQL, revision_id),
            "plm_document_revision",
            revision_id,
        )

    return action(
        MODULE,
        context,
        "plm.document_revision.create",
        key,
        {"document": document_id},
        run,
        201,
    )


def update_document_revision(
    context: AuthContext, revision_id: int, description: str | None, key: str
):
    """설명만 고친다. 작업 중·검토 중만."""

    def run(connection: Connection, scoped: AuthContext):
        found = _revision(connection, scoped, _DOCUMENT_REVISION_SQL, revision_id)
        _draft_only(found)
        connection.execute(
            text(
                f"UPDATE plm.document_revision SET description=:d WHERE {_S} AND id=:id"
            ),
            {**_scope(scoped), "id": revision_id, "d": description},
        )
        return (
            _revision(connection, scoped, _DOCUMENT_REVISION_SQL, revision_id),
            "plm_document_revision",
            revision_id,
        )

    body = {"id": revision_id, "description": description}
    return action(MODULE, context, "plm.document_revision.update", key, body, run)


def move_document_revision(context: AuthContext, revision_id: int, to: str, key: str):
    """작업 중 ⇄ 검토. 배포는 ECO가 한다."""

    def run(connection: Connection, scoped: AuthContext):
        found = _revision(connection, scoped, _DOCUMENT_REVISION_SQL, revision_id)
        _draft_only(found)
        if (found["status"], to) not in (("WORKING", "REVIEW"), ("REVIEW", "WORKING")):
            raise _conflict(
                "작업 중과 검토 사이에서만 옮길 수 있습니다.",
                "REVISION_MOVE_NOT_ALLOWED",
                current=found["status"],
            )
        connection.execute(
            text(f"UPDATE plm.document_revision SET status=:to WHERE {_S} AND id=:id"),
            {**_scope(scoped), "id": revision_id, "to": to},
        )
        return (
            _revision(connection, scoped, _DOCUMENT_REVISION_SQL, revision_id),
            "plm_document_revision",
            revision_id,
        )

    return action(
        MODULE,
        context,
        "plm.document_revision.move",
        key,
        {"id": revision_id, "to": to},
        run,
    )


def delete_document_revision(context: AuthContext, revision_id: int, key: str) -> None:
    """잘못 만든 문서 리비전을 지운다. 품목에 걸려 있거나 ECO 대상이면 거절한다."""

    def run(connection: Connection, scoped: AuthContext):
        found = _revision(connection, scoped, _DOCUMENT_REVISION_SQL, revision_id)
        _draft_only(found)
        for table, column, what in (
            ("plm.part_document", "document_revision_id", "품목 연결"),
            ("plm.eco_item", "document_revision_id", "설계 변경 대상"),
        ):
            if _row(
                connection,
                scoped,
                f"SELECT 1 one FROM {table} WHERE {_S} AND {column}=:id",
                id=revision_id,
            ):
                raise _conflict(
                    f"{what}이(가) 걸린 리비전은 지울 수 없습니다.",
                    "REVISION_REFERENCED",
                    what=what,
                )
        connection.execute(
            text(f"DELETE FROM plm.document_revision WHERE {_S} AND id=:id"),
            {**_scope(scoped), "id": revision_id},
        )
        return None, "plm_document_revision", revision_id

    action(
        MODULE,
        context,
        "plm.document_revision.delete",
        key,
        {"id": revision_id},
        run,
        204,
    )
