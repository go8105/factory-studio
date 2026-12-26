"""TMS 읽기 전용 조회 인터페이스 (DSN-23 §6).

TMS는 **ERP·WMS를 바꾸지 않는다**(Q1). 상차·배송·조달 도착·정산을 여기로 내주고,
ERP는 출하 확정 대기와 납품 확인을, WMS는 입고 예정 차량·도착을 읽어 자기 화면에 보여 준다.
TMS가 꺼져 있으면 None이다 — 빈 목록('아직 없다')과 구분하라고 그렇게 한다.

`since`를 주면 그 시각 **뒤에** 생긴 것만 준다. 안 주면 전부다.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import Connection, text

from fs.common.auth import AuthContext
from fs.common.scope import module_available


def enabled(connection: Connection, scoped: AuthContext) -> bool:
    """TMS 사용 여부. None 반환이 '꺼짐'인지 '대상 없음'인지 구분할 때 쓴다."""
    return module_available(connection, scoped.workspace_id, "tms")


def _s(scoped: AuthContext) -> dict[str, Any]:
    return {"w": scoped.workspace_id, "g": scoped.generation_id}


def _iso(value: Any) -> str | None:
    return None if value is None else value.isoformat()


# 취소한 방문은 운행 기록이 아니다. 배차·차량은 어느 조회에나 붙는다.
_STOP = """
FROM tms.dispatch_stop s
JOIN tms.dispatch d ON d.workspace_id=s.workspace_id
 AND d.generation_id=s.generation_id AND d.id=s.dispatch_id
JOIN tms.vehicle v ON v.workspace_id=d.workspace_id
 AND v.generation_id=d.generation_id AND v.id=d.vehicle_id
WHERE s.workspace_id=:w AND s.generation_id=:g AND s.status <> 'CANCELLED'
"""
_SINCE = " AND (CAST(:since AS timestamptz) IS NULL OR {column} > :since)"


def loaded_shipments(
    connection: Connection, scoped: AuthContext, since: datetime | None = None
) -> list[dict[str, Any]] | None:
    """상차를 마친 출하지시 `[{shipmentOrderNo, dispatchNo, vehicleNo, loadedAt}]`. TMS 꺼짐이면 None.

    ERP가 '출하 확정 대기'로 보여 주는 목록이다(Q1). **확정은 사람이 ERP에서 한다** —
    TMS는 차에 실렸다는 사실만 말한다.

    **실패한 방문은 빠진다.** 물건이 차에 실렸다가 그대로 돌아왔으므로 확정할 출하가 아니다.
    무슨 일이 있었는지는 `deliveries()`가 말한다.
    """
    if not enabled(connection, scoped):
        return None
    rows = connection.execute(
        text(
            "SELECT s.shipment_order_no, d.dispatch_no, v.vehicle_no, s.loaded_at"
            + _STOP
            + " AND s.status <> 'FAILED'"
            + " AND s.shipment_order_no IS NOT NULL AND s.loaded_at IS NOT NULL"
            + _SINCE.format(column="s.loaded_at")
            + " ORDER BY s.loaded_at, s.shipment_order_no"
        ),
        {**_s(scoped), "since": since},
    ).mappings()
    return [
        {
            "shipmentOrderNo": r["shipment_order_no"],
            "dispatchNo": r["dispatch_no"],
            "vehicleNo": r["vehicle_no"],
            "loadedAt": _iso(r["loaded_at"]),
        }
        for r in rows
    ]


def deliveries(
    connection: Connection, scoped: AuthContext, since: datetime | None = None
) -> list[dict[str, Any]] | None:
    """끝난 배송 `[{shipmentOrderNo, dispatchNo, vehicleNo, status, receiverName, failReason, note, finishedAt}]`.

    TMS가 꺼져 있으면 None. ERP가 납품 확인과 반품 후보(PARTIAL·FAILED)를 가릴 때 읽는다.
    아직 가는 중(PENDING·LOADED·ARRIVED)인 방문은 빠진다.
    """
    if not enabled(connection, scoped):
        return None
    rows = connection.execute(
        text(
            "SELECT s.shipment_order_no, d.dispatch_no, v.vehicle_no, s.status, "
            "       s.receiver_name, s.fail_reason, s.note, s.finished_at"
            + _STOP
            + " AND s.shipment_order_no IS NOT NULL AND s.finished_at IS NOT NULL"
            + _SINCE.format(column="s.finished_at")
            + " ORDER BY s.finished_at, s.shipment_order_no"
        ),
        {**_s(scoped), "since": since},
    ).mappings()
    return [
        {
            "shipmentOrderNo": r["shipment_order_no"],
            "dispatchNo": r["dispatch_no"],
            "vehicleNo": r["vehicle_no"],
            "status": r["status"],
            "receiverName": r["receiver_name"],
            "failReason": r["fail_reason"],
            "note": r["note"],
            "finishedAt": _iso(r["finished_at"]),
        }
        for r in rows
    ]


def inbound_arrivals(
    connection: Connection, scoped: AuthContext, since: datetime | None = None
) -> list[dict[str, Any]] | None:
    """조달 차량의 공장 도착 `[{inboundNoticeNo, poNo, dispatchNo, vehicleNo, arrivedAt}]`. TMS 꺼짐이면 None.

    WMS 입고 예정 화면이 차량·도착을 채울 때 읽는다(Q6). **도착은 조달 운행 완료 시각이다** —
    방문(상차)은 공급처에서 일어나고, 차가 공장에 들어온 때는 그 운행이 끝난 때다.
    """
    if not enabled(connection, scoped):
        return None
    rows = connection.execute(
        text(
            "SELECT s.inbound_notice_no, s.po_no, d.dispatch_no, v.vehicle_no, "
            "       d.completed_at"
            + _STOP
            + " AND d.direction='INBOUND' AND s.inbound_notice_no IS NOT NULL"
            " AND d.completed_at IS NOT NULL"
            + _SINCE.format(column="d.completed_at")
            + " ORDER BY d.completed_at, s.inbound_notice_no"
        ),
        {**_s(scoped), "since": since},
    ).mappings()
    return [
        {
            "inboundNoticeNo": r["inbound_notice_no"],
            "poNo": r["po_no"],
            "dispatchNo": r["dispatch_no"],
            "vehicleNo": r["vehicle_no"],
            "arrivedAt": _iso(r["completed_at"]),
        }
        for r in rows
    ]


def carrier_settlements(
    connection: Connection, scoped: AuthContext, month: str
) -> list[dict[str, Any]] | None:
    """그 달 **확정된** 운송사 정산 `[{settlementNo, carrierCode, carrierName, erpPartnerCode, …}]`.

    TMS가 꺼져 있으면 None. ERP가 직접 매입을 만들 때 읽는다(Q5). 작성 중(draft)·취소는 빼고,
    거래처 코드가 비어 있으면 ERP가 이어 붙이지 못한다 — 그대로 None으로 준다.
    """
    if not enabled(connection, scoped):
        return None
    rows = connection.execute(
        text(
            "SELECT t.settlement_no, t.settle_month, t.total_amount, t.currency, "
            "       t.confirmed_at, c.code carrier_code, c.name carrier_name, "
            "       c.erp_partner_code "
            "FROM tms.settlement t "
            "JOIN tms.carrier c ON c.workspace_id=t.workspace_id "
            " AND c.generation_id=t.generation_id AND c.id=t.carrier_id "
            "WHERE t.workspace_id=:w AND t.generation_id=:g "
            " AND t.status='confirmed' AND t.settle_month=:month "
            "ORDER BY c.code"
        ),
        {**_s(scoped), "month": month},
    ).mappings()
    return [
        {
            "settlementNo": r["settlement_no"],
            "carrierCode": r["carrier_code"],
            "carrierName": r["carrier_name"],
            "erpPartnerCode": r["erp_partner_code"],
            "settleMonth": r["settle_month"],
            "totalAmount": str(r["total_amount"]),
            "currency": r["currency"],
            "confirmedAt": _iso(r["confirmed_at"]),
        }
        for r in rows
    ]


# 정시 = 인수 완료이고 인수 시각(한국 날짜)이 운행일을 넘지 않은 것. 약속 시각 칸은 없다.
_SUMMARY_STOPS = """
SELECT count(*) FILTER (WHERE s.finished_at IS NOT NULL) finished,
       count(*) FILTER (WHERE s.status='DELIVERED') delivered,
       count(*) FILTER (WHERE s.status='PARTIAL') partial,
       count(*) FILTER (WHERE s.status='FAILED') failed,
       count(*) FILTER (WHERE s.status='DELIVERED'
         AND (s.finished_at AT TIME ZONE 'Asia/Seoul')::date <= d.dispatch_on) on_time
FROM tms.dispatch_stop s
JOIN tms.dispatch d ON d.workspace_id=s.workspace_id
 AND d.generation_id=s.generation_id AND d.id=s.dispatch_id
WHERE s.workspace_id=:w AND s.generation_id=:g AND s.status <> 'CANCELLED'
  AND d.status <> 'CANCELLED' AND d.direction='OUTBOUND'
  AND to_char(d.dispatch_on, 'YYYY-MM') = :month
"""
_SUMMARY_COST = """
SELECT count(*) dispatches,
       COALESCE((SELECT sum(c.amount) FROM tms.dispatch_charge c
                 JOIN tms.dispatch d2 ON d2.workspace_id=c.workspace_id
                  AND d2.generation_id=c.generation_id AND d2.id=c.dispatch_id
                 WHERE c.workspace_id=:w AND c.generation_id=:g
                   AND d2.status <> 'CANCELLED'
                   AND to_char(d2.dispatch_on, 'YYYY-MM') = :month), 0) amount
FROM tms.dispatch d
WHERE d.workspace_id=:w AND d.generation_id=:g AND d.status <> 'CANCELLED'
  AND to_char(d.dispatch_on, 'YYYY-MM') = :month
"""


def monthly_summary(
    connection: Connection, scoped: AuthContext, month: str
) -> dict[str, Any] | None:
    """그 달 운송 요약 `{month, dispatchCount, finishedCount, deliveredCount, …, onTimeRate, freightAmount}`.

    TMS가 꺼져 있으면 None. EIP 타일이 읽는다(F52). 운행일('YYYY-MM') 기준이고
    취소한 배차·방문은 세지 않는다. **끝난 방문이 없으면 정시율은 0%가 아니라 None이다.**
    운송비는 출하·조달을 합친 그 달 운행 비용 전부다.
    """
    if not enabled(connection, scoped):
        return None
    params = {**_s(scoped), "month": month}
    stops = connection.execute(text(_SUMMARY_STOPS), params).mappings().one()
    cost = connection.execute(text(_SUMMARY_COST), params).mappings().one()
    finished = stops["finished"]
    return {
        "month": month,
        "dispatchCount": cost["dispatches"],
        "finishedCount": finished,
        "deliveredCount": stops["delivered"],
        "partialCount": stops["partial"],
        "failedCount": stops["failed"],
        "onTimeRate": None
        if not finished
        else str(round(stops["on_time"] / finished * 100, 1)),
        "freightAmount": str(cost["amount"]),
        "currency": "KRW",
    }
