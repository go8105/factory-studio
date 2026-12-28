"""배송 현황판·운송 지표 (DSN-23 F51·F52, 화면 R-01·R-14).

**아무것도 저장하지 않는다.** 둘 다 조회 계산이고, 원천이 꺼져 있으면 숫자를 지어내지 않고
None으로 둔다 — 0%와 '모른다'는 다른 말이다.

- 현황판은 **고른 날 하루**다(기본은 오늘). 운행일 기준이고 취소한 배차·방문은 세지 않는다.
- 지표는 **한 달**이다. 정시율·건수·운송비는 `interface.monthly_summary()`가 이미 세고,
  여기서는 평균 적재율·평균 리드타임·매출 대비 운송비를 더한다.
"""

from __future__ import annotations

from datetime import date, datetime, timedelta
from decimal import Decimal
from typing import Any

from sqlalchemy import Connection, text

from fs.common.auth import AuthContext
from fs.common.clock import business_today
from fs.common.engine import read
from fs.common.master import present
from fs.common.scope import read_scope
from fs.erp import interface as erp
from fs.tms import interface as tms
from fs.tms.service import MODULE, _scope
from fs.wms import interface as wms

# 하루치 배차 요약. 취소는 운행 기록이 아니다.
_DAY = """
SELECT d.status, count(*) runs,
       count(*) FILTER (WHERE d.direction='INBOUND') inbound
FROM tms.dispatch d
WHERE d.workspace_id=:w AND d.generation_id=:g AND d.dispatch_on=:on
GROUP BY d.status
"""
_DAY_STOPS = """
SELECT s.status, count(*) stops
FROM tms.dispatch_stop s
JOIN tms.dispatch d ON d.workspace_id=s.workspace_id
 AND d.generation_id=s.generation_id AND d.id=s.dispatch_id
WHERE s.workspace_id=:w AND s.generation_id=:g AND d.dispatch_on=:on
  AND s.status <> 'CANCELLED'
GROUP BY s.status
"""
_RUNNING = """
SELECT d.dispatch_no, d.direction, d.status, v.vehicle_no, r.name driver_name,
       (SELECT count(*) FROM tms.dispatch_stop s
         WHERE s.workspace_id=d.workspace_id AND s.generation_id=d.generation_id
           AND s.dispatch_id=d.id AND s.status <> 'CANCELLED') stop_count,
       (SELECT count(*) FROM tms.dispatch_stop s
         WHERE s.workspace_id=d.workspace_id AND s.generation_id=d.generation_id
           AND s.dispatch_id=d.id AND s.finished_at IS NOT NULL) finished_count
FROM tms.dispatch d
JOIN tms.vehicle v ON v.workspace_id=d.workspace_id
 AND v.generation_id=d.generation_id AND v.id=d.vehicle_id
JOIN tms.driver r ON r.workspace_id=d.workspace_id
 AND r.generation_id=d.generation_id AND r.id=d.driver_id
WHERE d.workspace_id=:w AND d.generation_id=:g AND d.dispatch_on=:on
  AND d.status IN ('PLANNED', 'LOADED', 'DEPARTED')
ORDER BY d.dispatch_no
"""

DISPATCH_STATES = ("PLANNED", "LOADED", "DEPARTED", "COMPLETED", "CANCELLED")
STOP_STATES = ("PENDING", "LOADED", "ARRIVED", "DELIVERED", "PARTIAL", "FAILED")


def board(context: AuthContext, on: date | None = None) -> dict[str, Any]:
    """R-01 배송 현황판. 고른 날의 배차·방문 상태와 아직 가는 중인 운행."""
    day = on or business_today()
    with read() as connection:
        scoped = read_scope(connection, context, MODULE)
        params = {**_scope(scoped), "on": day}
        runs = {
            r["status"]: r["runs"]
            for r in connection.execute(text(_DAY), params).mappings()
        }
        stops = {
            r["status"]: r["stops"]
            for r in connection.execute(text(_DAY_STOPS), params).mappings()
        }
        running = [
            present(dict(r))
            for r in connection.execute(text(_RUNNING), params).mappings()
        ]
        return {
            "on": day.isoformat(),
            "dispatches": {state: runs.get(state, 0) for state in DISPATCH_STATES},
            "stops": {state: stops.get(state, 0) for state in STOP_STATES},
            "running": running,
        }


_LOAD_RATES = """
SELECT d.total_weight_kg, v.max_weight_kg
FROM tms.dispatch d
JOIN tms.vehicle v ON v.workspace_id=d.workspace_id
 AND v.generation_id=d.generation_id AND v.id=d.vehicle_id
WHERE d.workspace_id=:w AND d.generation_id=:g AND d.status='COMPLETED'
  AND d.direction='OUTBOUND' AND to_char(d.dispatch_on, 'YYYY-MM')=:month
  AND d.total_weight_kg IS NOT NULL AND d.total_weight_kg > 0
"""
_DELIVERED_AT = """
SELECT s.shipment_order_no, s.finished_at
FROM tms.dispatch_stop s
JOIN tms.dispatch d ON d.workspace_id=s.workspace_id
 AND d.generation_id=s.generation_id AND d.id=s.dispatch_id
WHERE s.workspace_id=:w AND s.generation_id=:g AND s.shipment_order_no IS NOT NULL
  AND s.status IN ('DELIVERED', 'PARTIAL') AND s.finished_at IS NOT NULL
  AND to_char(d.dispatch_on, 'YYYY-MM')=:month
"""


def _average_load(connection: Connection, params: dict[str, Any]) -> str | None:
    """완료한 출하 운행의 평균 적재율. 실은 것이 없으면 **0%가 아니라 None**이다."""
    rows = connection.execute(text(_LOAD_RATES), params).mappings().all()
    if not rows:
        return None
    total = sum(
        Decimal(str(r["total_weight_kg"])) / Decimal(str(r["max_weight_kg"]))
        for r in rows
    )
    return str(round(total / len(rows) * 100, 1))


def _lead_time(
    connection: Connection, scoped: AuthContext, params: dict[str, Any]
) -> dict[str, Any]:
    """피킹 완료 → 인수까지 걸린 평균 시간(시). WMS가 꺼져 있으면 '모른다'(None)."""
    picked = wms.picked_shipments(connection, scoped)
    if picked is None:
        return {"hours": None, "known": False, "count": 0}
    at = {
        p["shipmentOrderNo"]: p["pickedAt"] for p in picked if p["pickedAt"] is not None
    }
    spans = []
    for row in connection.execute(text(_DELIVERED_AT), params).mappings():
        start = at.get(row["shipment_order_no"])
        if start is None:
            continue
        spans.append(
            (row["finished_at"] - datetime.fromisoformat(start)).total_seconds() / 3600
        )
    if not spans:
        # 피킹 기록이 있는 배송이 하나도 없다 — 0시간이 아니라 잴 것이 없다.
        return {"hours": None, "known": True, "count": 0}
    return {
        "hours": str(round(sum(spans) / len(spans), 1)),
        "known": True,
        "count": len(spans),
    }


def metrics(context: AuthContext, month: str) -> dict[str, Any]:
    """R-14 운송 지표. 정시율·건수·운송비는 EIP가 읽는 `monthly_summary()`와 같은 값이다."""
    with read() as connection:
        scoped = read_scope(connection, context, MODULE)
        params = {**_scope(scoped), "month": month}
        summary = tms.monthly_summary(connection, scoped, month) or {}
        first = date.fromisoformat(f"{month}-01")
        next_month = date(
            first.year + (first.month == 12),
            1 if first.month == 12 else first.month + 1,
            1,
        )
        sales = erp.sales_summary(
            connection, scoped, first, next_month - timedelta(days=1)
        )
        freight = Decimal(summary.get("freightAmount") or 0)
        sales_amount = None if sales is None else Decimal(sales["salesAmount"])
        return {
            **summary,
            "month": month,
            "averageLoadRate": _average_load(connection, params),
            "leadTime": _lead_time(connection, scoped, params),
            "salesAmount": None if sales_amount is None else str(sales_amount),
            # 매출을 모르거나 0이면 비율을 내지 않는다 — 0으로 나누지도, 0%라고 하지도 않는다.
            "freightToSales": None
            if not sales_amount
            else str(round(freight / sales_amount * 100, 2)),
            "salesKnown": sales is not None,
        }
