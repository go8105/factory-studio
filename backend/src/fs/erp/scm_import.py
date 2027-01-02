"""ERP의 "SCM에서 가져오기" — 확정 수요 예측 → 판매계획 초안 (DSN-26 Q3, 화면 E-03).

**SCM은 남의 전표를 만들지 않는다.** 예측을 확정해도 판매계획은 생기지 않는다 — ERP가 여기서
사람이 누를 때 **직접 복사해 넣는다**. 자동 동기화도 없다: 뒤에 예측을 새로 확정해도 이미 만든
판매계획은 그대로다.

가져온 것은 **초안**이다. 확정은 ERP에서 사람이 한다 — 예측은 예측이고 약속이 아니다.

한 달에 판매계획 하나다. 같은 달을 다시 누르면 '그대로'로 세고 아무것도 바꾸지 않는다
(`scm_forecast_ref`에 어느 예측에서 왔는지 적어 둔다 — 추적용이고 유니크는 아니다).
"""

from __future__ import annotations

from decimal import Decimal
from typing import Any

from sqlalchemy import Connection, text

from fs.common.auth import AuthContext
from fs.common.engine import action, read
from fs.common.scope import read_scope
from fs.scm import interface as scm

MODULE = "erp"
_S = "workspace_id=:w AND generation_id=:g"
NEW, SAME, BLOCKED = "NEW", "SAME", "BLOCKED"


def _s(scoped: AuthContext) -> dict[str, int]:
    return {"w": scoped.workspace_id, "g": scoped.generation_id}


def _plan_code(month: str) -> str:
    return f"SP-{month}"


def _rows(connection: Connection, scoped: AuthContext) -> dict[str, Any]:
    """가져올 수 있는 달. SCM이 꺼져 있으면 `sourceOff`가 'scm'이고 목록은 비어 있다."""
    found = scm.demand_forecast(connection, scoped)
    if found is None:
        return {"sourceOff": "scm", "rows": []}
    items = {
        row[0]: row[1]
        for row in connection.execute(
            text(f"SELECT item_code, base_unit FROM erp.item WHERE {_S}"), _s(scoped)
        )
    }
    plans = {
        row[0]: (row[1], row[2])
        for row in connection.execute(
            text(
                f"SELECT target_month, plan_code, scm_forecast_ref FROM erp.sales_plan WHERE {_S}"
            ),
            _s(scoped),
        )
    }
    months: dict[str, dict[str, Any]] = {}
    for line in found:
        month = months.setdefault(
            line["month"],
            {"runNo": line["runNo"], "qty": Decimal(0), "items": 0, "unknown": []},
        )
        month["qty"] += Decimal(line["qty"])
        month["items"] += 1
        if line["itemCode"] not in items:
            month["unknown"].append(line["itemCode"])
    rows = []
    for month, info in sorted(months.items()):
        here = plans.get(month)
        known = info["items"] - len(info["unknown"])
        same = bool(here) and here[1] == info["runNo"]
        # 판매계획은 달마다 하나다. 이미 있으면 덮어쓰지 않는다 — 고치는 것은 ERP에서 한다.
        blocked = (
            None
            if same
            else f"{month} 판매계획 {here[0]}이(가) 이미 있습니다."
            if here
            else "ERP에 같은 코드의 품목이 하나도 없습니다."
            if not known
            else None
        )
        rows.append(
            {
                "ref": month,
                "name": f"{info['items']}개 품목",
                "caption": str(info["qty"]),
                "detail": f"{info['runNo']} 확정 예측",
                "localCode": here[0] if here else None,
                "note": f"ERP 품목에 없는 {len(info['unknown'])}건은 빼고 만듭니다."
                if info["unknown"] and known
                else None,
                "blockedReason": blocked,
                "state": SAME if same else BLOCKED if blocked else NEW,
            }
        )
    return {"sourceOff": None, "rows": rows}


def forecast_candidates(context: AuthContext) -> dict[str, Any]:
    with read() as connection:
        return _rows(connection, read_scope(connection, context, MODULE))


def import_forecast(context: AuthContext, months: list[str], key: str):
    """고른 달의 확정 예측을 판매계획 **초안**으로 만든다. 확정은 ERP에서 사람이 한다."""

    def run(connection: Connection, scoped: AuthContext):
        found = _rows(connection, scoped)
        if found["sourceOff"]:
            return {"sourceOff": "scm", "created": 0, "same": 0, "blocked": 0}, "erp", 0
        items = {
            row[0]: (row[1], row[2])
            for row in connection.execute(
                text(f"SELECT item_code, id, base_unit FROM erp.item WHERE {_S}"),
                _s(scoped),
            )
        }
        lines = scm.demand_forecast(connection, scoped) or []
        counts = {"created": 0, "same": 0, "blocked": 0}
        for row in found["rows"]:
            if row["ref"] not in set(months):
                continue
            if row["state"] != NEW:
                counts["same" if row["state"] == SAME else "blocked"] += 1
                continue
            month = row["ref"]
            taken = connection.execute(
                text(f"SELECT 1 FROM erp.sales_plan WHERE {_S} AND plan_code=:code"),
                {**_s(scoped), "code": _plan_code(month)},
            ).first()
            if taken:
                counts["blocked"] += 1
                continue
            made = [line for line in lines if line["month"] == month]
            plan_id = connection.execute(
                text(
                    "INSERT INTO erp.sales_plan (workspace_id, generation_id, plan_code,"
                    " target_month, scm_forecast_ref) VALUES (:w, :g, :code, :month,"
                    " :ref) RETURNING id"
                ),
                {
                    **_s(scoped),
                    "code": _plan_code(month),
                    "month": month,
                    "ref": made[0]["runNo"],
                },
            ).scalar_one()
            for line in made:
                if line["itemCode"] not in items:
                    continue
                item_id, unit = items[line["itemCode"]]
                connection.execute(
                    text(
                        "INSERT INTO erp.sales_plan_line (workspace_id, generation_id,"
                        " sales_plan_id, item_id, plan_qty, unit)"
                        " VALUES (:w, :g, :plan, :item, :qty, :unit)"
                    ),
                    {
                        **_s(scoped),
                        "plan": plan_id,
                        "item": item_id,
                        "qty": line["qty"],
                        "unit": unit,
                    },
                )
            counts["created"] += 1
        return {"sourceOff": None, **counts}, "erp_sales_plan", 0

    return action(
        MODULE, context, "erp.sales_plan.scm_import", key, {"months": months}, run
    )
