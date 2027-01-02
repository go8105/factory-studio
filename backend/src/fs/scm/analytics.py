"""공급망 가시성 — SC-01 대시보드 · SC-02 품목 수급 현황 (DSN-26 F34·F41·F42).

둘 다 **저장하지 않는다.** 결품 위험도 예측 정확도도 읽을 때 센다 — 규칙이 바뀌면 옛 계획도
같이 따르고, 스냅샷이 또 한 벌 늘지 않는다.

기준은 **가장 최근에 확정한** S&OP 한 벌이다. 작성 중인 계획은 숫자가 조용히 바뀌므로 경보의
근거가 되지 못한다. 확정 계획이 없으면 '위험 없음'이 아니라 **아직 모른다**고 말한다.
"""

from __future__ import annotations

from typing import Any

from sqlalchemy import text

from fs.common.auth import AuthContext
from fs.common.engine import read
from fs.common.master import present
from fs.common.scope import read_scope
from fs.scm.interface import monthly_summary
from fs.scm.service import MODULE, _missing, _on, _scope
from fs.wms import interface as wms

_LATEST_PLAN = f"""
SELECT p.id, p.sop_month, p.version, p.confirmed_at, r.run_no
FROM scm.sop_plan p
JOIN scm.forecast_run r ON r.workspace_id=p.workspace_id
 AND r.generation_id=p.generation_id AND r.id=p.forecast_run_id
WHERE {_on("p")} AND p.status='confirmed'
ORDER BY p.sop_month DESC, p.version DESC LIMIT 1
"""

# 결품 위험 = 예상 기말 재고가 제안 안전재고 밑으로 처음 내려가는 달(F34). 품목마다 한 줄이다 —
# 뒤 달까지 모두 세면 한 품목이 목록을 덮는다.
_RISKS = f"""
SELECT DISTINCT ON (l.item_code) l.item_code, l.target_month, l.projected_inventory,
       l.demand_qty, pol.safety_stock, pol.reorder_point, i.item_name, i.unit
FROM scm.sop_line l
JOIN scm.inventory_policy pol ON {_on("pol")}
 AND pol.item_code=l.item_code AND pol.status='proposed'
LEFT JOIN scm.plan_item i ON {_on("i")} AND i.item_code=l.item_code
WHERE {_on("l")} AND l.sop_plan_id=:plan AND l.projected_inventory < pol.safety_stock
ORDER BY l.item_code, l.target_month
"""

_SHORTS = f"""
SELECT l.item_code, l.target_month, l.production_qty, l.capacity_qty, i.item_name
FROM scm.sop_line l
LEFT JOIN scm.plan_item i ON {_on("i")} AND i.item_code=l.item_code
WHERE {_on("l")} AND l.sop_plan_id=:plan
  AND l.capacity_qty > 0 AND l.production_qty > l.capacity_qty
ORDER BY l.target_month, l.item_code
"""


def dashboard(context: AuthContext, month: str) -> dict[str, Any]:
    """그 달 요약 + 가장 최근 확정 S&OP의 결품 위험·능력 부족 (F34·F41)."""
    with read() as connection:
        scoped = read_scope(connection, context, MODULE)
        params = _scope(scoped)
        plan = connection.execute(text(_LATEST_PLAN), params).mappings().first()
        counts = (
            connection.execute(
                text(
                    "SELECT count(*) FILTER (WHERE is_planned) planned, count(*) items"
                    f" FROM scm.plan_item WHERE {_on('scm.plan_item')}"
                ),
                params,
            )
            .mappings()
            .one()
        )
        if plan is None:
            return {
                "month": month,
                "summary": monthly_summary(connection, scoped, month),
                "plan": None,
                "risks": [],
                "shorts": [],
                **dict(counts),
            }
        scope_plan = {**params, "plan": plan["id"]}
        risks = connection.execute(text(_RISKS), scope_plan).mappings()
        shorts = connection.execute(text(_SHORTS), scope_plan).mappings()
        return {
            "month": month,
            "summary": monthly_summary(connection, scoped, month),
            "plan": present(plan),
            "risks": [present(row) for row in risks],
            "shorts": [present(row) for row in shorts],
            **dict(counts),
        }


_HISTORY = f"""
SELECT history_month "month", qty FROM scm.demand_history
WHERE {_on("scm.demand_history")} AND item_code=:code
"""

_FORECAST = f"""
SELECT l.target_month "month", l.adjusted_qty qty, r.run_no
FROM scm.forecast_line l
JOIN scm.forecast_run r ON {_on("r")} AND r.id=l.forecast_run_id
 AND r.status='confirmed'
WHERE {_on("l")} AND l.item_code=:code
 AND r.base_month=(SELECT max(fr.base_month) FROM scm.forecast_run fr
                    WHERE {_on("fr")} AND fr.status='confirmed')
"""

_SOP = f"""
SELECT l.target_month "month", l.production_qty, l.capacity_qty, l.projected_inventory,
       l.demand_qty
FROM scm.sop_line l
WHERE {_on("l")} AND l.sop_plan_id=:plan AND l.item_code=:code
"""


def item_supply(context: AuthContext, item_code: str) -> dict[str, Any]:
    """품목 하나의 수요·공급·재고 월 시계열 (F42).

    **실적과 계획을 한 칸에 섞지 않는다.** 지난 달은 출하 실적(`actualQty`)이고 앞 달은
    확정 예측(`forecastQty`)이다 — 한 줄로 합치면 어느 쪽이 사실인지 화면이 말할 수 없다.
    """
    with read() as connection:
        scoped = read_scope(connection, context, MODULE)
        params = {**_scope(scoped), "code": item_code}
        item = (
            connection.execute(
                text(
                    "SELECT item_code, item_name, unit, is_planned, lead_time_days,"
                    f" service_level FROM scm.plan_item WHERE {_on('scm.plan_item')}"
                    " AND item_code=:code"
                ),
                params,
            )
            .mappings()
            .first()
        )
        if item is None:
            raise _missing("계획 품목을 찾을 수 없습니다.")
        plan = connection.execute(text(_LATEST_PLAN), _scope(scoped)).mappings().first()
        months: dict[str, dict[str, Any]] = {}

        def at(month: str) -> dict[str, Any]:
            return months.setdefault(
                month,
                {
                    "month": month,
                    "actualQty": None,
                    "forecastQty": None,
                    "productionQty": None,
                    "capacityQty": None,
                    "capacityKnown": None,
                    "projectedInventory": None,
                },
            )

        for row in connection.execute(text(_HISTORY), params).mappings():
            at(row["month"])["actualQty"] = str(row["qty"])
        for row in connection.execute(text(_FORECAST), params).mappings():
            at(row["month"])["forecastQty"] = str(row["qty"])
        if plan is not None:
            for row in connection.execute(
                text(_SOP), {**params, "plan": plan["id"]}
            ).mappings():
                cell = at(row["month"])
                cell["productionQty"] = str(row["production_qty"])
                # 능력 0은 '모름'이다(1e). 모르는 것을 0으로 그리면 "못 만든다"는 거짓말이 된다.
                cell["capacityKnown"] = row["capacity_qty"] > 0
                cell["capacityQty"] = str(row["capacity_qty"])
                cell["projectedInventory"] = str(row["projected_inventory"])
        stock = wms.stock_on_hand(connection, scoped, [item_code])
        here = None if stock is None else stock.get(item_code)
        policy = (
            connection.execute(
                text(
                    "SELECT safety_stock, reorder_point, calc_month FROM scm.inventory_policy"
                    f" WHERE {_on('scm.inventory_policy')} AND item_code=:code"
                    " AND status='proposed'"
                ),
                params,
            )
            .mappings()
            .first()
        )
        return {
            **present(item),
            "plan": present(plan) if plan is not None else None,
            "rows": [months[key] for key in sorted(months)],
            # WMS가 꺼져 있으면 '재고 0'이 아니라 '모른다'다.
            "wmsOff": stock is None,
            "stockOnHand": None if here is None else here["qtyOnHand"],
            "wmsSafetyStock": None if here is None else here["safetyStock"],
            "policy": present(policy) if policy is not None else None,
        }
