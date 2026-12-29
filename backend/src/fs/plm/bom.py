"""E-BOM — 구성·대체 부품과 전개 (DSN-24 F11~F14, 화면 PD-03·PD-04).

**하위는 리비전이 아니라 품목이다.** 그래서 다단계 전개는 내려갈 때마다 그 품목의 **현재 배포
리비전**을 따라간다(F11). 배포본이 없는 품목에서는 더 내려가지 않고 그 자리에서 멈춘다 —
0으로 세거나 작업 중 리비전을 몰래 쓰지 않는다. **1e ECO 전에는 배포본이 없으므로 전개가 한
단계에서 끝난다**(화면이 그렇게 말한다).

전개·역전개·비교는 모두 **조회 계산**이고 아무것도 저장하지 않는다.

상위 리비전이 배포되면 구성은 불변이다. 순환은 **어느 리비전이든** 타고 막는다 — 작업 중
리비전으로 고리를 만들어 두고 나중에 배포하면 그때는 이미 늦다.
"""

from __future__ import annotations

from typing import Any

from sqlalchemy import Connection, text

from fs.common.auth import AuthContext
from fs.common.engine import action, read
from fs.common.master import present
from fs.common.scope import read_scope
from fs.plm.design import _PART_REVISION_SQL, DRAFT, _revision
from fs.plm.service import _S, MODULE, _conflict, _invalid, _missing, _row, _scope

MAX_LEVEL = 6

_LINE_SQL = """
SELECT b.id, b.line_no, b.child_part_id, b.qty, b.unit, b.note,
       p.part_no child_part_no, p.name child_name, p.unit child_unit,
       (SELECT r.rev FROM plm.part_revision r
         WHERE r.workspace_id=b.workspace_id AND r.generation_id=b.generation_id
           AND r.part_id=b.child_part_id AND r.status='RELEASED') child_released_rev
FROM plm.bom_line b
JOIN plm.part p ON p.workspace_id=b.workspace_id
 AND p.generation_id=b.generation_id AND p.id=b.child_part_id
WHERE b.workspace_id=:w AND b.generation_id=:g
"""
_SUBSTITUTE_SQL = """
SELECT s.id, s.bom_line_id, s.priority, s.note,
       p.part_no, p.name
FROM plm.substitute s
JOIN plm.part p ON p.workspace_id=s.workspace_id
 AND p.generation_id=s.generation_id AND p.id=s.substitute_part_id
WHERE s.workspace_id=:w AND s.generation_id=:g AND s.bom_line_id = ANY(:ids)
ORDER BY s.bom_line_id, s.priority
"""
# 전개: 내려갈 때마다 그 품목의 배포 리비전을 따라간다. 수량은 곱해서 쌓는다.
# CTE만 따로 둔다 — 설계 원가(cost.py)가 같은 전개를 말단만 추려 쓴다.
_TREE = """
WITH RECURSIVE tree AS (
  SELECT 1 AS level,
         lpad(b.line_no::text, 4, '0') AS path,
         b.child_part_id, CAST(b.qty AS numeric) qty, b.unit
  FROM plm.bom_line b
  WHERE b.workspace_id=:w AND b.generation_id=:g AND b.parent_revision_id=:id
  UNION ALL
  SELECT t.level + 1,
         t.path || '.' || lpad(b.line_no::text, 4, '0'),
         b.child_part_id, t.qty * b.qty, b.unit
  FROM tree t
  JOIN plm.part_revision r ON r.workspace_id=:w AND r.generation_id=:g
   AND r.part_id=t.child_part_id AND r.status='RELEASED'
  JOIN plm.bom_line b ON b.workspace_id=:w AND b.generation_id=:g
   AND b.parent_revision_id=r.id
  WHERE t.level < :max
)
"""
_EXPLODE = (
    _TREE
    + """
-- 단계마다 곱하면 소수 자릿수가 쌓인다. 보여 줄 때는 구성 수량과 같은 6자리로 맞춘다.
SELECT t.level, t.path id, round(t.qty, 6) qty, t.unit, p.part_no, p.name,
       rel.rev released_rev,
       COALESCE((SELECT count(*) FROM plm.bom_line c
                  WHERE c.workspace_id=:w AND c.generation_id=:g
                    AND c.parent_revision_id=rel.id), 0) child_count
FROM tree t
JOIN plm.part p ON p.workspace_id=:w AND p.generation_id=:g AND p.id=t.child_part_id
LEFT JOIN plm.part_revision rel ON rel.workspace_id=:w AND rel.generation_id=:g
 AND rel.part_id=t.child_part_id AND rel.status='RELEASED'
ORDER BY t.path
"""
)
# 역전개: 어디에 쓰이는가. 위로 올라갈 때는 리비전 상태를 가리지 않는다 —
# 작업 중 리비전이 이 부품을 쓰고 있다는 사실도 영향 분석에 필요하다.
_WHERE_USED = """
WITH RECURSIVE up AS (
  SELECT 1 AS level, r.id revision_id, r.part_id, b.qty, b.unit
  FROM plm.bom_line b
  JOIN plm.part_revision r ON r.workspace_id=:w AND r.generation_id=:g
   AND r.id=b.parent_revision_id
  WHERE b.workspace_id=:w AND b.generation_id=:g AND b.child_part_id=:id
  UNION ALL
  SELECT u.level + 1, r.id, r.part_id, b.qty, b.unit
  FROM up u
  JOIN plm.bom_line b ON b.workspace_id=:w AND b.generation_id=:g
   AND b.child_part_id=u.part_id
  JOIN plm.part_revision r ON r.workspace_id=:w AND r.generation_id=:g
   AND r.id=b.parent_revision_id
  WHERE u.level < :max
)
SELECT DISTINCT (r.id::text || ':' || u.level::text) id,
       u.level, u.qty, u.unit, p.part_no, p.name, r.rev, r.status
FROM up u
JOIN plm.part_revision r ON r.workspace_id=:w AND r.generation_id=:g AND r.id=u.revision_id
JOIN plm.part p ON p.workspace_id=:w AND p.generation_id=:g AND p.id=u.part_id
ORDER BY u.level, p.part_no, r.rev
"""
# 비교: 같은 줄은 빼고 달라진 것만 준다(F13 — 추가·삭제·수량 변경).
_COMPARE = """
SELECT COALESCE(l.part_no, r.part_no) id,
       COALESCE(l.part_no, r.part_no) part_no,
       COALESCE(l.name, r.name) name,
       l.qty left_qty, r.qty right_qty, COALESCE(l.unit, r.unit) unit
FROM (SELECT p.id, p.part_no, p.name, b.qty, b.unit FROM plm.bom_line b
      JOIN plm.part p ON p.workspace_id=:w AND p.generation_id=:g AND p.id=b.child_part_id
      WHERE b.workspace_id=:w AND b.generation_id=:g AND b.parent_revision_id=:left) l
FULL JOIN (SELECT p.id, p.part_no, p.name, b.qty, b.unit FROM plm.bom_line b
      JOIN plm.part p ON p.workspace_id=:w AND p.generation_id=:g AND p.id=b.child_part_id
      WHERE b.workspace_id=:w AND b.generation_id=:g AND b.parent_revision_id=:right) r
  ON r.id = l.id
WHERE l.qty IS DISTINCT FROM r.qty
ORDER BY 1
"""


def _rows(connection: Connection, scoped: AuthContext, sql: str, **params: Any):
    found = connection.execute(text(sql), {**_scope(scoped), **params}).mappings()
    return [present(row) for row in found]


def _lines(connection: Connection, scoped: AuthContext, revision_id: int):
    """구성과 그 대체 부품. 같은 트랜잭션에서 읽는다(방금 넣은 줄을 바로 돌려줘야 한다)."""
    lines = _rows(
        connection,
        scoped,
        _LINE_SQL + " AND b.parent_revision_id=:id ORDER BY b.line_no",
        id=revision_id,
    )
    subs = _rows(
        connection,
        scoped,
        _SUBSTITUTE_SQL,
        ids=[line["id"] for line in lines],
    )
    for line in lines:
        line["substitutes"] = [s for s in subs if s["bomLineId"] == line["id"]]
    return lines


def bom_lines(context: AuthContext, revision_id: int) -> list[dict[str, Any]]:
    """PD-03 한 리비전의 구성."""
    with read() as connection:
        return _lines(connection, read_scope(connection, context, MODULE), revision_id)


def _editable(connection: Connection, scoped: AuthContext, revision_id: int):
    """상위 리비전이 손댈 수 있는 상태인지. 배포한 구성은 불변이다."""
    found = _revision(connection, scoped, _PART_REVISION_SQL, revision_id)
    if found["status"] not in DRAFT:
        raise _conflict(
            "배포한 리비전의 구성은 바꿀 수 없습니다. 새 리비전을 만드세요.",
            "REVISION_RELEASED",
            current=found["status"],
        )
    return found


def _cycle(
    connection: Connection, scoped: AuthContext, parent_part_id: int, child_part_id: int
) -> bool:
    """하위를 타고 내려가다 상위 품목을 만나면 고리다. **리비전 상태를 가리지 않는다.**"""
    if parent_part_id == child_part_id:
        return True
    return (
        connection.execute(
            text("""
WITH RECURSIVE down AS (
  SELECT CAST(:child AS bigint) part_id
  UNION
  SELECT b.child_part_id
  FROM down d
  JOIN plm.part_revision r ON r.workspace_id=:w AND r.generation_id=:g
   AND r.part_id=d.part_id
  JOIN plm.bom_line b ON b.workspace_id=:w AND b.generation_id=:g
   AND b.parent_revision_id=r.id
)
SELECT 1 FROM down WHERE part_id=:parent LIMIT 1
"""),
            {**_scope(scoped), "child": child_part_id, "parent": parent_part_id},
        ).first()
        is not None
    )


def add_line(context: AuthContext, revision_id: int, values: dict[str, Any], key: str):
    """구성 한 줄. 줄 번호는 서버가 센다 — 사람이 적을 거리가 아니다."""

    def run(connection: Connection, scoped: AuthContext):
        head = _editable(connection, scoped, revision_id)
        child = _row(
            connection,
            scoped,
            f"SELECT id, unit FROM plm.part WHERE {_S} AND id=:id",
            id=values["child_part_id"],
        )
        if child is None:
            raise _invalid("child_part_id", "현재 공간의 설계 품목을 고르세요.")
        if _cycle(connection, scoped, head["partId"], child["id"]):
            raise _conflict(
                "그 부품은 이 품목을 (직접 또는 아래 단계에서) 쓰고 있습니다. 고리가 생깁니다.",
                "BOM_CYCLE",
            )
        if _row(
            connection,
            scoped,
            f"SELECT 1 one FROM plm.bom_line WHERE {_S} "
            "AND parent_revision_id=:r AND child_part_id=:c",
            r=revision_id,
            c=child["id"],
        ):
            raise _invalid(
                "child_part_id", "이미 구성에 있는 부품입니다. 수량을 고치세요."
            )
        line_no = connection.execute(
            text(
                f"SELECT COALESCE(max(line_no), 0) + 1 FROM plm.bom_line WHERE {_S} "
                "AND parent_revision_id=:r"
            ),
            {**_scope(scoped), "r": revision_id},
        ).scalar_one()
        connection.execute(
            text(
                "INSERT INTO plm.bom_line (workspace_id, generation_id, "
                "parent_revision_id, line_no, child_part_id, qty, unit, note) "
                "VALUES (:w, :g, :r, :no, :c, :qty, :unit, :note)"
            ),
            {
                **_scope(scoped),
                "r": revision_id,
                "no": line_no,
                "c": child["id"],
                "qty": values["qty"],
                "unit": values.get("unit") or child["unit"],
                "note": values.get("note"),
            },
        )
        return _lines(connection, scoped, revision_id), "plm_bom_line", revision_id

    body = {"revision": revision_id, **values}
    return action(MODULE, context, "plm.bom_line.add", key, body, run, 201)


def _line(connection: Connection, scoped: AuthContext, line_id: int):
    found = _row(
        connection,
        scoped,
        f"SELECT id, parent_revision_id FROM plm.bom_line WHERE {_S} AND id=:id",
        id=line_id,
    )
    if found is None:
        raise _missing("구성 줄을 찾을 수 없습니다.")
    return found


def update_line(context: AuthContext, line_id: int, values: dict[str, Any], key: str):
    """수량·단위·메모만 고친다. 부품을 바꾸려면 줄을 지우고 다시 넣는다."""

    def run(connection: Connection, scoped: AuthContext):
        line = _line(connection, scoped, line_id)
        _editable(connection, scoped, line["parent_revision_id"])
        changed = {k: v for k, v in values.items() if k in ("qty", "unit", "note")}
        if changed:
            sets = ", ".join(f"{column}=:{column}" for column in changed)
            connection.execute(
                text(f"UPDATE plm.bom_line SET {sets} WHERE {_S} AND id=:id"),
                {**_scope(scoped), "id": line_id, **changed},
            )
        return (
            _lines(connection, scoped, line["parent_revision_id"]),
            "plm_bom_line",
            line_id,
        )

    return action(
        MODULE, context, "plm.bom_line.update", key, {"id": line_id, **values}, run
    )


def delete_line(context: AuthContext, line_id: int, key: str):
    """줄과 그 대체 부품을 함께 지운다. 줄 번호는 다시 매기지 않는다."""

    def run(connection: Connection, scoped: AuthContext):
        line = _line(connection, scoped, line_id)
        _editable(connection, scoped, line["parent_revision_id"])
        connection.execute(
            text(f"DELETE FROM plm.substitute WHERE {_S} AND bom_line_id=:id"),
            {**_scope(scoped), "id": line_id},
        )
        connection.execute(
            text(f"DELETE FROM plm.bom_line WHERE {_S} AND id=:id"),
            {**_scope(scoped), "id": line_id},
        )
        return (
            _lines(connection, scoped, line["parent_revision_id"]),
            "plm_bom_line",
            line_id,
        )

    return action(MODULE, context, "plm.bom_line.delete", key, {"id": line_id}, run)


def add_substitute(
    context: AuthContext, line_id: int, values: dict[str, Any], key: str
):
    """설계가 승인한 대체품(F14). MES 대체 자재의 원천이다."""

    def run(connection: Connection, scoped: AuthContext):
        line = _row(
            connection,
            scoped,
            f"SELECT id, parent_revision_id, child_part_id FROM plm.bom_line "
            f"WHERE {_S} AND id=:id",
            id=line_id,
        )
        if line is None:
            raise _missing("구성 줄을 찾을 수 없습니다.")
        _editable(connection, scoped, line["parent_revision_id"])
        part_id = values["substitute_part_id"]
        if part_id == line["child_part_id"]:
            raise _invalid("substitute_part_id", "같은 부품은 대체품이 될 수 없습니다.")
        if not _row(
            connection,
            scoped,
            f"SELECT 1 one FROM plm.part WHERE {_S} AND id=:id",
            id=part_id,
        ):
            raise _invalid("substitute_part_id", "현재 공간의 설계 품목을 고르세요.")
        if _row(
            connection,
            scoped,
            f"SELECT 1 one FROM plm.substitute WHERE {_S} "
            "AND bom_line_id=:l AND substitute_part_id=:p",
            l=line_id,
            p=part_id,
        ):
            raise _conflict("이미 등록한 대체품입니다.", "SUBSTITUTE_EXISTS")
        priority = (
            values.get("priority")
            or connection.execute(
                text(
                    f"SELECT COALESCE(max(priority), 0) + 1 FROM plm.substitute WHERE {_S} "
                    "AND bom_line_id=:l"
                ),
                {**_scope(scoped), "l": line_id},
            ).scalar_one()
        )
        connection.execute(
            text(
                "INSERT INTO plm.substitute (workspace_id, generation_id, "
                "bom_line_id, substitute_part_id, priority, note) "
                "VALUES (:w, :g, :l, :p, :priority, :note)"
            ),
            {
                **_scope(scoped),
                "l": line_id,
                "p": part_id,
                "priority": priority,
                "note": values.get("note"),
            },
        )
        return (
            _lines(connection, scoped, line["parent_revision_id"]),
            "plm_substitute",
            line_id,
        )

    body = {"line": line_id, **values}
    return action(MODULE, context, "plm.substitute.add", key, body, run, 201)


def delete_substitute(context: AuthContext, substitute_id: int, key: str):
    def run(connection: Connection, scoped: AuthContext):
        found = _row(
            connection,
            scoped,
            "SELECT s.id, b.parent_revision_id FROM plm.substitute s "
            "JOIN plm.bom_line b ON b.workspace_id=s.workspace_id "
            " AND b.generation_id=s.generation_id AND b.id=s.bom_line_id "
            "WHERE s.workspace_id=:w AND s.generation_id=:g AND s.id=:id",
            id=substitute_id,
        )
        if found is None:
            raise _missing("대체품을 찾을 수 없습니다.")
        _editable(connection, scoped, found["parent_revision_id"])
        connection.execute(
            text(f"DELETE FROM plm.substitute WHERE {_S} AND id=:id"),
            {**_scope(scoped), "id": substitute_id},
        )
        return (
            _lines(connection, scoped, found["parent_revision_id"]),
            "plm_substitute",
            substitute_id,
        )

    return action(
        MODULE, context, "plm.substitute.delete", key, {"id": substitute_id}, run
    )


# ---- 조회 계산 (PD-04) ----
def explode(context: AuthContext, revision_id: int) -> dict[str, Any]:
    """다단계 전개. 배포본이 없는 품목에서 멈춘다 — `releasedRev`가 None인 자리가 그 끝이다."""
    with read() as connection:
        scoped = read_scope(connection, context, MODULE)
        head = _revision(connection, scoped, _PART_REVISION_SQL, revision_id)
        rows = _rows(connection, scoped, _EXPLODE, id=revision_id, max=MAX_LEVEL)
        return {
            "rev": head["rev"],
            "status": head["status"],
            "maxLevel": MAX_LEVEL,
            # 더 내려갈 수 있는데 배포본이 없어 멈춘 자리. 화면이 "여기서 끊긴다"고 말한다.
            "blockedCount": sum(1 for r in rows if r["releasedRev"] is None),
            "rows": rows,
        }


def where_used(context: AuthContext, part_id: int) -> list[dict[str, Any]]:
    """역전개 — 이 부품이 어디에 쓰이는가. 작업 중 리비전도 센다(영향 분석의 근거다)."""
    with read() as connection:
        scoped = read_scope(connection, context, MODULE)
        return _rows(connection, scoped, _WHERE_USED, id=part_id, max=MAX_LEVEL)


def compare(context: AuthContext, left_id: int, right_id: int) -> dict[str, Any]:
    """두 리비전의 구성 차이. **같은 줄은 돌려주지 않는다** — 달라진 것만 본다(F13)."""
    with read() as connection:
        scoped = read_scope(connection, context, MODULE)
        left = _revision(connection, scoped, _PART_REVISION_SQL, left_id)
        right = _revision(connection, scoped, _PART_REVISION_SQL, right_id)
        rows = _rows(connection, scoped, _COMPARE, left=left_id, right=right_id)
        for row in rows:
            row["change"] = (
                "ADDED"
                if row["leftQty"] is None
                else "REMOVED"
                if row["rightQty"] is None
                else "CHANGED"
            )
        return {
            "left": {"rev": left["rev"], "status": left["status"]},
            "right": {"rev": right["rev"], "status": right["status"]},
            "rows": rows,
        }
