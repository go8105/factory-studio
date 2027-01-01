"""재고 정책 — SC-07 (DSN-26 F31·F32, Q5).

수요 이력의 **변동**에서 안전재고와 재주문점을 낸다. 셈 자체는 `statistics.policy`에 DB 없이 있다.

품목마다 제안은 하나다 — 다시 산정하면 옛 제안은 물러난다. WMS가 `inventory_policies()`로
가져가 안전재고에 반영한다. **SCM이 WMS 값을 고치지 않는다**(Q1).
"""

from __future__ import annotations

from decimal import Decimal
from typing import Any

from sqlalchemy import Connection, text

from fs.common.auth import AuthContext
from fs.common.engine import action, read
from fs.common.master import present
from fs.common.scope import read_scope
from fs.scm import statistics as st
from fs.scm.service import _S, MODULE, _conflict, _on, _scope

WINDOW = 12  # 변동을 재는 최근 달 수

_LIST = f"""
SELECT c.id, c.item_code, c.calc_month, c.avg_monthly_demand, c.demand_std,
       c.lead_time_days, c.service_level, c.z_value, c.safety_stock,
       c.reorder_point, c.status, c.created_at, p.item_name, p.unit
FROM scm.inventory_policy c
LEFT JOIN scm.plan_item p ON p.workspace_id=c.workspace_id
 AND p.generation_id=c.generation_id AND p.item_code=c.item_code
WHERE {_on("c")}
"""


def policies(
    context: AuthContext,
    *,
    status: str | None = "proposed",
    offset: int = 0,
    limit: int = 50,
) -> tuple[list[dict[str, Any]], int]:
    where, params = "", {"offset": offset, "limit": limit}
    if status:
        where = " AND c.status=:status"
        params["status"] = status
    with read() as connection:
        scoped = read_scope(connection, context, MODULE)
        params.update(_scope(scoped))
        total = connection.execute(
            text(
                f"SELECT count(*) FROM scm.inventory_policy c WHERE {_on('c')}{where}"
            ),
            params,
        ).scalar_one()
        rows = connection.execute(
            text(
                _LIST
                + where
                + " ORDER BY c.calc_month DESC, c.item_code OFFSET :offset LIMIT :limit"
            ),
            params,
        ).mappings()
        return [present(row) for row in rows], total


def _history(connection: Connection, scoped: AuthContext, calc_month: str):
    """품목별 최근 수요 `{코드: [수량]}`. 산정 월까지만 본다."""
    found: dict[str, list[Decimal]] = {}
    for row in connection.execute(
        text(
            f"SELECT item_code, qty FROM scm.demand_history WHERE {_S} "
            "AND history_month <= :month ORDER BY item_code, history_month"
        ),
        {**_scope(scoped), "month": calc_month},
    ):
        found.setdefault(row[0], []).append(row[1])
    return {code: values[-WINDOW:] for code, values in found.items()}


def calculate(context: AuthContext, calc_month: str, key: str) -> dict[str, Any]:
    """계획 대상 품목의 안전재고·재주문점을 다시 낸다.

    돌려주는 것: `{month, proposed, skipped:[…]}`. **이력이 두 달이 안 되는 품목은 건너뛴다** —
    변동을 모르면 안전재고는 0이 되고, 0은 "변동이 없다"는 거짓말이 된다.
    """

    def run(connection: Connection, scoped: AuthContext):
        items = (
            connection.execute(
                text(
                    f"SELECT item_code, service_level, lead_time_days FROM scm.plan_item "
                    f"WHERE {_S} AND is_planned ORDER BY item_code"
                ),
                _scope(scoped),
            )
            .mappings()
            .all()
        )
        if not items:
            raise _conflict(
                "계획 대상 품목이 없습니다. SC-09에서 먼저 고르세요.", "NO_PLAN_ITEM"
            )
        histories = _history(connection, scoped, calc_month)
        proposed, skipped = 0, []
        for item in items:
            code = item["item_code"]
            found = st.policy(
                histories.get(code, []), item["lead_time_days"], item["service_level"]
            )
            if found is None:
                skipped.append(code)
                continue
            average, deviation, safety, reorder = found
            connection.execute(
                text(
                    f"UPDATE scm.inventory_policy SET status='superseded' WHERE {_S} "
                    "AND item_code=:code AND status='proposed'"
                ),
                {**_scope(scoped), "code": code},
            )
            connection.execute(
                text(
                    "INSERT INTO scm.inventory_policy (workspace_id, generation_id, "
                    "item_code, calc_month, avg_monthly_demand, demand_std, "
                    "lead_time_days, service_level, z_value, safety_stock, "
                    "reorder_point, status) VALUES (:w, :g, :code, :month, :avg, :std, "
                    ":lead, :level, :z, :safety, :reorder, 'proposed')"
                ),
                {
                    **_scope(scoped),
                    "code": code,
                    "month": calc_month,
                    "avg": average,
                    "std": deviation,
                    "lead": item["lead_time_days"],
                    "level": item["service_level"],
                    "z": st.z_for(item["service_level"]),
                    "safety": safety,
                    "reorder": reorder,
                },
            )
            proposed += 1
        result = {"month": calc_month, "proposed": proposed, "skipped": skipped}
        return result, "inventory_policy", 0

    return action(
        MODULE,
        context,
        "scm.inventory_policy.calculate",
        key,
        {"month": calc_month},
        run,
    )
