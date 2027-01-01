"""S&OP 수급 균형 — SC-06 (DSN-26 F21~F23, Q4).

확정한 수요 예측 한 벌을 받아 품목 × 월로 **수요 · 능력 · 계획 생산 · 예상 재고**를 편다.
능력은 MES 스냅샷이고, 기초 재고는 WMS 현재고다 — SCM은 둘 다 만들지 않고 읽어 적어 둘 뿐이다.

**막지 않고 알린다.** 계획 생산이 능력을 넘으면 부족, 예상 재고가 목표의 1.5배를 넘으면 과잉으로
표시하되 숫자는 그대로 둔다 — 능력은 개략값이라 계획을 깎을 근거가 되지 못한다.
"""

from __future__ import annotations

from decimal import Decimal
from typing import Any

from sqlalchemy import Connection, text

from fs.common.auth import AuthContext
from fs.common.engine import action, read
from fs.common.master import present
from fs.common.scope import read_scope
from fs.mes import interface as mes
from fs.scm.service import _S, MODULE, _conflict, _missing, _on, _scope
from fs.scm.statistics import MONTH_DAYS
from fs.wms import interface as wms

# 능력 칸은 NULL을 받지 않는다. **0은 '모름'으로 읽는다** — MES가 표준 사이클·설비·근무조 가운데
# 하나라도 모르면 능력을 None으로 주고(1b), 여기서는 0으로 적은 뒤 화면이 '모름'이라 말한다.
# shortcut: 진짜로 0에 가까운 능력(사이클이 한 달보다 긴 품목)도 '모름'으로 보인다.
# 능력 0과 모름을 갈라야 하면 sop_line에 칸을 더한다(새 revision).
UNKNOWN = Decimal(0)

_PLANS = f"""
SELECT p.id, p.sop_month, p.forecast_run_id, p.version, p.status, p.confirmed_at,
       p.note, p.created_at, r.run_no,
       (SELECT count(*) FROM scm.sop_line l
         WHERE l.workspace_id=p.workspace_id AND l.generation_id=p.generation_id
           AND l.sop_plan_id=p.id) line_count
FROM scm.sop_plan p
JOIN scm.forecast_run r ON r.workspace_id=p.workspace_id
 AND r.generation_id=p.generation_id AND r.id=p.forecast_run_id
WHERE {_on("p")}
"""

_LINES = f"""
SELECT l.id, l.item_code, l.target_month, l.demand_qty, l.capacity_qty,
       l.production_qty, l.target_days, l.projected_inventory, p.item_name, p.unit
FROM scm.sop_line l
LEFT JOIN scm.plan_item p ON p.workspace_id=l.workspace_id
 AND p.generation_id=l.generation_id AND p.item_code=l.item_code
WHERE {_on("l")} AND l.sop_plan_id=:plan
ORDER BY l.item_code, l.target_month
"""


def plans(
    context: AuthContext, *, offset: int = 0, limit: int = 20
) -> tuple[list[dict[str, Any]], int]:
    with read() as connection:
        scoped = read_scope(connection, context, MODULE)
        params = {**_scope(scoped), "offset": offset, "limit": limit}
        total = connection.execute(
            text(f"SELECT count(*) FROM scm.sop_plan p WHERE {_on('p')}"), params
        ).scalar_one()
        rows = connection.execute(
            text(
                _PLANS
                + " ORDER BY p.sop_month DESC, p.version DESC OFFSET :offset LIMIT :limit"
            ),
            params,
        ).mappings()
        return [present(row) for row in rows], total


def lines(context: AuthContext, plan_id: int) -> list[dict[str, Any]]:
    """계획 한 벌의 줄. 부족·과잉은 **읽을 때** 가린다 — 규칙이 바뀌면 옛 계획도 같이 따른다."""
    with read() as connection:
        scoped = read_scope(connection, context, MODULE)
        rows = connection.execute(
            text(_LINES), {**_scope(scoped), "plan": plan_id}
        ).mappings()
        return [_flags(present(row), row) for row in rows]


def _flags(shown: dict[str, Any], row) -> dict[str, Any]:
    target = row["demand_qty"] * row["target_days"] / MONTH_DAYS
    return shown | {
        # 능력을 모르면(0) 부족이라 말하지 않는다 — 모르는 것과 모자란 것은 다르다.
        "capacityKnown": row["capacity_qty"] > UNKNOWN,
        "short": row["capacity_qty"] > UNKNOWN
        and row["production_qty"] > row["capacity_qty"],
        "excess": row["projected_inventory"] > target * Decimal("1.5"),
        "targetInventory": str(target.quantize(Decimal("0.001"))),
    }


def _fetch(connection: Connection, scoped: AuthContext, plan_id: int):
    row = (
        connection.execute(
            text(f"SELECT * FROM scm.sop_plan WHERE {_S} AND id=:id"),
            {**_scope(scoped), "id": plan_id},
        )
        .mappings()
        .one_or_none()
    )
    if row is None:
        raise _missing("S&OP 계획을 찾을 수 없습니다.")
    return row


def _confirmed_run(connection: Connection, scoped: AuthContext, month: str):
    row = (
        connection.execute(
            text(
                f"SELECT id, run_no FROM scm.forecast_run WHERE {_S} "
                "AND base_month=:month AND status='confirmed'"
            ),
            {**_scope(scoped), "month": month},
        )
        .mappings()
        .one_or_none()
    )
    if row is None:
        raise _conflict(
            "그 기준 월에 확정한 수요 예측이 없습니다. SC-04에서 먼저 확정하세요.",
            "NO_FORECAST",
        )
    return row


def _demand(connection: Connection, scoped: AuthContext, run_id: int):
    """확정 예측의 품목·월 수요 `{(코드, 월): 수량}`과 월 목록."""
    found: dict[tuple[str, str], Decimal] = {}
    months: set[str] = set()
    for row in connection.execute(
        text(
            f"SELECT item_code, target_month, adjusted_qty FROM scm.forecast_line "
            f"WHERE {_S} AND forecast_run_id=:run"
        ),
        {**_scope(scoped), "run": run_id},
    ):
        found[(row[0], row[1])] = row[2]
        months.add(row[1])
    return found, sorted(months)


def create_plan(
    context: AuthContext,
    sop_month: str,
    target_days: Decimal,
    note: str | None,
    key: str,
) -> dict[str, Any]:
    """확정 예측을 받아 새 S&OP 버전을 편다.

    계획 생산 = 수요 + 목표 기말 재고 − 기초 재고(음수면 0). 목표 기말 재고 = 수요 × 목표 일수 ÷ 30.
    첫 달 기초는 WMS 현재고이고, 다음 달 기초는 앞 달 예상 기말이다.
    """

    def run(connection: Connection, scoped: AuthContext):
        forecast = _confirmed_run(connection, scoped, sop_month)
        demand, months = _demand(connection, scoped, forecast["id"])
        if not months:
            raise _conflict("그 예측에는 줄이 없습니다.", "EMPTY_FORECAST")
        items = sorted({code for code, _ in demand})
        stock = wms.stock_on_hand(connection, scoped, items)
        opening = {
            code: Decimal((stock or {}).get(code, {}).get("qtyOnHand", "0"))
            for code in items
        }
        # 능력은 달마다 다르다(근무일·휴일). 달 하나씩 MES에 묻는다.
        capacity = {
            month: {
                row["itemCode"]: row["capacityQty"]
                for row in (mes.capacity(connection, scoped, month) or [])
            }
            for month in months
        }
        version = connection.execute(
            text(
                f"SELECT coalesce(max(version), 0) + 1 FROM scm.sop_plan "
                f"WHERE {_S} AND sop_month=:month"
            ),
            {**_scope(scoped), "month": sop_month},
        ).scalar_one()
        plan_id = connection.execute(
            text(
                "INSERT INTO scm.sop_plan (workspace_id, generation_id, sop_month, "
                "forecast_run_id, version, status, note) "
                "VALUES (:w, :g, :month, :run, :version, 'draft', :note) RETURNING id"
            ),
            {
                **_scope(scoped),
                "month": sop_month,
                "run": forecast["id"],
                "version": version,
                "note": note,
            },
        ).scalar_one()
        made = unknown = 0
        for code in items:
            carried = opening[code]
            for month in months:
                want = demand.get((code, month), Decimal(0))
                target = want * target_days / MONTH_DAYS
                production = max(Decimal(0), want + target - carried)
                carried = carried + production - want
                able = capacity[month].get(code)
                if able is None:
                    unknown += 1
                connection.execute(
                    text(
                        "INSERT INTO scm.sop_line (workspace_id, generation_id, "
                        "sop_plan_id, item_code, target_month, demand_qty, capacity_qty, "
                        "production_qty, target_days, projected_inventory) VALUES "
                        "(:w, :g, :plan, :code, :month, :demand, :capacity, "
                        ":production, :days, :projected)"
                    ),
                    {
                        **_scope(scoped),
                        "plan": plan_id,
                        "code": code,
                        "month": month,
                        "demand": want,
                        "capacity": UNKNOWN if able is None else Decimal(able),
                        "production": production,
                        "days": target_days,
                        "projected": carried,
                    },
                )
                made += 1
        result = present(_fetch(connection, scoped, plan_id)) | {
            "runNo": forecast["run_no"],
            "lineCount": made,
            "itemCount": len(items),
            "months": months,
            # 읽은 쪽이 꺼져 있었으면 숫자가 아니라 그 사실을 말한다.
            "stockOff": stock is None,
            "unknownCapacity": unknown,
        }
        return result, "sop_plan", plan_id

    return action(
        MODULE,
        context,
        "scm.sop_plan.create",
        key,
        {"month": sop_month, "targetDays": str(target_days)},
        run,
        201,
    )


def confirm(context: AuthContext, plan_id: int, key: str) -> dict[str, Any]:
    """확정. 같은 기준 월의 옛 확정본은 물러난다 — MES가 확정본 하나만 읽어 간다(Q4)."""

    def run(connection: Connection, scoped: AuthContext):
        found = _fetch(connection, scoped, plan_id)
        if found["status"] != "draft":
            raise _conflict(
                "확정했거나 물러난 계획은 고치지 않습니다. 새 버전을 만드세요.",
                "NOT_DRAFT",
            )
        empty = connection.execute(
            text(f"SELECT count(*) FROM scm.sop_line WHERE {_S} AND sop_plan_id=:plan"),
            {**_scope(scoped), "plan": plan_id},
        ).scalar_one()
        if not empty:
            raise _conflict("줄이 없는 계획은 확정하지 않습니다.", "EMPTY_PLAN")
        connection.execute(
            text(
                f"UPDATE scm.sop_plan SET status='superseded' WHERE {_S} "
                f"AND sop_month=:month AND status='confirmed'"
            ),
            {**_scope(scoped), "month": found["sop_month"]},
        )
        updated = (
            connection.execute(
                text(
                    f"UPDATE scm.sop_plan SET status='confirmed', confirmed_at=now() "
                    f"WHERE {_S} AND id=:id RETURNING *"
                ),
                {**_scope(scoped), "id": plan_id},
            )
            .mappings()
            .one()
        )
        return present(updated), "sop_plan", plan_id

    return action(MODULE, context, "scm.sop_plan.confirm", key, {"id": plan_id}, run)
