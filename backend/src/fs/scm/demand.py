"""수요 이력 — SC-03 (DSN-26 F11).

ERP 확정 출하(반품 차감)를 월로 접어 둔 **스냅샷**이다. 확정 데이터가 아니라 파생이라
다시 가져오면 덮어쓴다. 예측을 확정할 때 쓴 값은 예측 명세에 따로 굳는다.

**계획 품목으로 등록한 것만** 받는다 — 팔리는 것 전부를 쌓아 두면 예측 대상이 흐려진다.
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import Any

from sqlalchemy import Connection, text

from fs.common.auth import AuthContext
from fs.common.engine import action, read
from fs.common.master import present
from fs.common.scope import read_scope
from fs.erp import interface as erp
from fs.scm.service import _S, MODULE, _conflict, _on, _scope

_LIST = f"""
SELECT h.id, h.item_code, h.history_month, h.qty, h.captured_at, p.item_name, p.unit
FROM scm.demand_history h
LEFT JOIN scm.plan_item p ON p.workspace_id=h.workspace_id
 AND p.generation_id=h.generation_id AND p.item_code=h.item_code
WHERE {_on("h")}
"""


def history(
    context: AuthContext,
    *,
    item_code: str | None = None,
    month_from: str | None = None,
    month_to: str | None = None,
    offset: int = 0,
    limit: int = 50,
) -> tuple[list[dict[str, Any]], int]:
    where, params = "", {"offset": offset, "limit": limit}
    if item_code:
        where += " AND h.item_code=:item_code"
        params["item_code"] = item_code
    if month_from:
        where += " AND h.history_month >= :month_from"
        params["month_from"] = month_from
    if month_to:
        where += " AND h.history_month <= :month_to"
        params["month_to"] = month_to
    with read() as connection:
        scoped = read_scope(connection, context, MODULE)
        params.update(_scope(scoped))
        total = connection.execute(
            text(f"SELECT count(*) FROM scm.demand_history h WHERE {_on('h')}{where}"),
            params,
        ).scalar_one()
        rows = connection.execute(
            text(
                _LIST
                + where
                + " ORDER BY h.history_month DESC, h.item_code OFFSET :offset LIMIT :limit"
            ),
            params,
        ).mappings()
        return [present(row) for row in rows], total


_UPSERT = """
INSERT INTO scm.demand_history (workspace_id, generation_id, item_code, history_month, qty, captured_at)
VALUES (:w, :g, :item_code, :month, :qty, now())
ON CONFLICT (workspace_id, generation_id, item_code, history_month)
DO UPDATE SET qty=EXCLUDED.qty, captured_at=EXCLUDED.captured_at
WHERE scm.demand_history.qty IS DISTINCT FROM EXCLUDED.qty
RETURNING (xmax = 0) inserted
"""


def _planned(connection: Connection, scoped: AuthContext) -> set[str]:
    return {
        r[0]
        for r in connection.execute(
            text(f"SELECT item_code FROM scm.plan_item WHERE {_S}"), _scope(scoped)
        )
    }


def capture(
    context: AuthContext, date_from: date, date_to: date, key: str
) -> dict[str, Any]:
    """ERP 출하 실적을 기간만큼 가져와 월로 접어 둔다. 같은 달을 다시 가져오면 덮어쓴다.

    돌려주는 것: `{added, updated, unchanged, clamped, skipped, months}`.
    **반품이 출하보다 많은 달은 음수로 온다**(1b). `scm.demand_history`는 0 아래로 못 가므로
    0으로 깎고 **몇 건을 깎았는지 말한다** — 조용히 고치면 예측이 이유 없이 낙관적이 된다.
    """

    def run(connection: Connection, scoped: AuthContext):
        rows = erp.shipments_monthly(connection, scoped, date_from, date_to)
        if rows is None:
            raise _conflict("ERP를 켜야 출하 실적을 가져올 수 있습니다.", "ERP_OFF")
        planned = _planned(connection, scoped)
        if not planned:
            raise _conflict(
                "계획 품목을 먼저 등록하세요. 등록한 품목만 이력을 쌓습니다.",
                "NO_PLAN_ITEM",
            )
        added = updated = unchanged = clamped = skipped = 0
        months: set[str] = set()
        for row in rows:
            if row["itemCode"] not in planned:
                skipped += 1
                continue
            qty = Decimal(row["qty"])
            if qty < 0:
                qty, clamped = Decimal(0), clamped + 1
            found = connection.execute(
                text(_UPSERT),
                {
                    **_scope(scoped),
                    "item_code": row["itemCode"],
                    "month": row["month"],
                    "qty": qty,
                },
            ).scalar()
            months.add(row["month"])
            if found is None:
                unchanged += 1
            elif found:
                added += 1
            else:
                updated += 1
        result = {
            "added": added,
            "updated": updated,
            "unchanged": unchanged,
            "clamped": clamped,
            "skipped": skipped,
            "months": sorted(months),
        }
        return result, "demand_history", 0

    return action(
        MODULE,
        context,
        "scm.demand_history.capture",
        key,
        {
            "from": date_from.isoformat(),
            "to": date_to.isoformat(),
        },
        run,
    )
