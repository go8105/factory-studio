"""설계 원가 롤업 (DSN-24 F43·Q6, 화면 PD-09).

리비전의 E-BOM을 **말단까지 전개**하고(하위는 그 품목의 현재 배포 리비전) 누적 수량에
**ERP 표준 단가를 곱한다**. 단가는 ERP에서 읽은 **그때의 스냅샷**이다 — 나중에 ERP 단가가
바뀌어도 이미 계산한 원가는 움직이지 않는다. 그래서 다시 보려면 새 버전을 계산한다.

**단가가 없는 부품은 합에서 빼고 개수만 센다.** 0원으로 세면 합이 조용히 틀린다.

확정은 리비전당 한 건이다(부분 유니크). 새 버전을 확정하면 **이전 확정본을 먼저 내려야**
한다 — 순서가 거꾸로면 DB가 거부한다. ECO 배포와 같은 자리다.
"""

from __future__ import annotations

from decimal import ROUND_HALF_UP, Decimal
from typing import Any

from sqlalchemy import Connection, text

from fs.common.auth import AuthContext
from fs.common.engine import action, read
from fs.common.master import present
from fs.common.scope import read_scope
from fs.erp import interface as erp
from fs.plm.bom import _TREE, MAX_LEVEL
from fs.plm.design import _PART_REVISION_SQL, _revision
from fs.plm.service import _S, MODULE, _conflict, _missing, _row, _scope

CENT = Decimal("0.01")

# 전개 말단만 — 배포 구성이 더 없는 품목이 끝이다(PD-04 전개가 멈추는 그 자리).
# 같은 부품이 여러 경로에서 나오면 한 줄로 합친다(원가 명세는 부품당 한 줄이다).
_LEAVES = (
    _TREE
    + """
SELECT t.child_part_id part_id, p.part_no, p.name, p.unit,
       min(t.level) level, round(sum(t.qty), 6) extended_qty
FROM tree t
JOIN plm.part p ON p.workspace_id=:w AND p.generation_id=:g AND p.id=t.child_part_id
WHERE NOT EXISTS (
  SELECT 1 FROM plm.part_revision r
  JOIN plm.bom_line b ON b.workspace_id=:w AND b.generation_id=:g
   AND b.parent_revision_id=r.id
  WHERE r.workspace_id=:w AND r.generation_id=:g
    AND r.part_id=t.child_part_id AND r.status='RELEASED')
GROUP BY t.child_part_id, p.part_no, p.name, p.unit
ORDER BY p.part_no
"""
)
_ROLLUP_SQL = """
SELECT c.id, c.part_revision_id, c.version, c.status, c.material_cost, c.currency,
       c.missing_price_count, c.calculated_at, c.confirmed_at,
       r.rev, r.status rev_status, p.id part_id, p.part_no, p.name part_name,
       (SELECT count(*) FROM plm.cost_rollup_line l
         WHERE l.workspace_id=c.workspace_id AND l.generation_id=c.generation_id
           AND l.cost_rollup_id=c.id) line_count
FROM plm.cost_rollup c
JOIN plm.part_revision r ON r.workspace_id=c.workspace_id
 AND r.generation_id=c.generation_id AND r.id=c.part_revision_id
JOIN plm.part p ON p.workspace_id=r.workspace_id
 AND p.generation_id=r.generation_id AND p.id=r.part_id
WHERE c.workspace_id=:w AND c.generation_id=:g
"""
_LINE_SQL = """
SELECT l.id, l.part_id, l.level, l.extended_qty, l.unit_cost, l.cost,
       p.part_no, p.name, p.unit
FROM plm.cost_rollup_line l
JOIN plm.part p ON p.workspace_id=l.workspace_id
 AND p.generation_id=l.generation_id AND p.id=l.part_id
WHERE l.workspace_id=:w AND l.generation_id=:g AND l.cost_rollup_id=:id
ORDER BY p.part_no
"""


def _rows(connection: Connection, scoped: AuthContext, sql: str, **params: Any):
    found = connection.execute(text(sql), {**_scope(scoped), **params}).mappings()
    return [present(row) for row in found]


def rollups(context: AuthContext, part_id: int) -> list[dict[str, Any]]:
    """한 품목의 원가 전부 — **리비전을 가리지 않는다**.

    리비전 간 비교(F43)가 따로 있는 화면이 아니라 이 목록이다. A와 B의 재료비가 한 표에
    나란히 서면 그것이 비교다.
    """
    with read() as connection:
        scoped = read_scope(connection, context, MODULE)
        return _rows(
            connection,
            scoped,
            _ROLLUP_SQL + " AND p.id=:part ORDER BY r.rev DESC, c.version DESC",
            part=part_id,
        )


def _rollup(connection: Connection, scoped: AuthContext, rollup_id: int):
    found = _row(connection, scoped, _ROLLUP_SQL + " AND c.id=:id", id=rollup_id)
    if found is None:
        raise _missing("설계 원가를 찾을 수 없습니다.")
    return present(found)


def rollup(context: AuthContext, rollup_id: int) -> dict[str, Any]:
    with read() as connection:
        scoped = read_scope(connection, context, MODULE)
        head = _rollup(connection, scoped, rollup_id)
        return {**head, "lines": _rows(connection, scoped, _LINE_SQL, id=rollup_id)}


def calculate(context: AuthContext, revision_id: int, key: str):
    """새 버전 한 건. ERP가 꺼져 있으면 **계산하지 않는다** — 0원짜리 기록을 남기지 않는다."""

    def run(connection: Connection, scoped: AuthContext):
        head = _revision(connection, scoped, _PART_REVISION_SQL, revision_id)
        leaves = _rows(connection, scoped, _LEAVES, id=revision_id, max=MAX_LEVEL)
        if not leaves:
            raise _conflict(
                "구성이 없는 리비전입니다. E-BOM을 먼저 넣으세요.", "BOM_EMPTY"
            )
        prices = erp.standard_costs(
            connection, scoped, [leaf["partNo"] for leaf in leaves]
        )
        if prices is None:
            raise _conflict(
                "ERP를 사용하지 않아 표준 단가를 읽을 수 없습니다.",
                "SOURCE_OFF",
                source="erp",
            )
        lines: list[dict[str, Any]] = []
        total = Decimal(0)
        missing = 0
        for leaf in leaves:
            price = prices.get(leaf["partNo"])
            cost = None
            if price is None:
                missing += 1
            else:
                cost = (Decimal(leaf["extendedQty"]) * Decimal(price)).quantize(
                    CENT, rounding=ROUND_HALF_UP
                )
                total += cost
            lines.append(
                {
                    "part": leaf["partId"],
                    "level": leaf["level"],
                    "qty": leaf["extendedQty"],
                    "unit_cost": price,
                    "cost": None if cost is None else str(cost),
                }
            )
        version = connection.execute(
            text(
                f"SELECT COALESCE(max(version), 0) + 1 FROM plm.cost_rollup "
                f"WHERE {_S} AND part_revision_id=:r"
            ),
            {**_scope(scoped), "r": revision_id},
        ).scalar_one()
        rollup_id = connection.execute(
            text(
                "INSERT INTO plm.cost_rollup (workspace_id, generation_id, "
                "part_revision_id, version, material_cost, missing_price_count, "
                "calculated_at) VALUES (:w, :g, :r, :version, :total, :missing, "
                "clock_timestamp()) RETURNING id"
            ),
            {
                **_scope(scoped),
                "r": revision_id,
                "version": version,
                "total": str(total),
                "missing": missing,
            },
        ).scalar_one()
        connection.execute(
            text(
                "INSERT INTO plm.cost_rollup_line (workspace_id, generation_id, "
                "cost_rollup_id, part_id, level, extended_qty, unit_cost, cost) "
                "VALUES (:w, :g, :rollup, :part, :level, :qty, :unit_cost, :cost)"
            ),
            [{**_scope(scoped), "rollup": rollup_id, **line} for line in lines],
        )
        found = _rollup(connection, scoped, rollup_id)
        return (
            {**found, "lines": _rows(connection, scoped, _LINE_SQL, id=rollup_id)},
            "plm_cost_rollup",
            head["id"],
        )

    body = {"revision": revision_id}
    return action(MODULE, context, "plm.cost_rollup.calculate", key, body, run, 201)


def confirm(context: AuthContext, rollup_id: int, key: str):
    """확정. **이전 확정본을 먼저 내린다** — 리비전당 확정은 하나다."""

    def run(connection: Connection, scoped: AuthContext):
        found = _rollup(connection, scoped, rollup_id)
        if found["status"] != "draft":
            raise _conflict(
                "이미 확정한 원가입니다.", "ROLLUP_NOT_DRAFT", current=found["status"]
            )
        connection.execute(
            text(
                "UPDATE plm.cost_rollup SET status='superseded' "
                f"WHERE {_S} AND part_revision_id=:r AND status='confirmed'"
            ),
            {**_scope(scoped), "r": found["partRevisionId"]},
        )
        connection.execute(
            text(
                "UPDATE plm.cost_rollup SET status='confirmed', "
                f"confirmed_at=clock_timestamp() WHERE {_S} AND id=:id"
            ),
            {**_scope(scoped), "id": rollup_id},
        )
        head = _rollup(connection, scoped, rollup_id)
        return (
            {**head, "lines": _rows(connection, scoped, _LINE_SQL, id=rollup_id)},
            "plm_cost_rollup",
            rollup_id,
        )

    return action(
        MODULE, context, "plm.cost_rollup.confirm", key, {"id": rollup_id}, run
    )


def delete_rollup(context: AuthContext, rollup_id: int, key: str):
    """계산만 해 둔 것을 지운다. 확정·대체된 기록은 남긴다."""

    def run(connection: Connection, scoped: AuthContext):
        found = _rollup(connection, scoped, rollup_id)
        if found["status"] != "draft":
            raise _conflict(
                "확정한 원가는 지울 수 없습니다.",
                "ROLLUP_NOT_DRAFT",
                current=found["status"],
            )
        connection.execute(
            text(f"DELETE FROM plm.cost_rollup_line WHERE {_S} AND cost_rollup_id=:id"),
            {**_scope(scoped), "id": rollup_id},
        )
        connection.execute(
            text(f"DELETE FROM plm.cost_rollup WHERE {_S} AND id=:id"),
            {**_scope(scoped), "id": rollup_id},
        )
        return None, "plm_cost_rollup", rollup_id

    return action(
        MODULE, context, "plm.cost_rollup.delete", key, {"id": rollup_id}, run
    )
