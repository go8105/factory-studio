"""WMS 읽기 전용 조회 인터페이스 (FS-013 §6 · DSN-21 Q6).

CMMS가 WMS를 이 모듈로만 읽어 예비품 재고를 보고, ERP가 입고·수불을 읽어 매입·재고자산 평가를 한다
(DSN-11 F23·F35). **재고 원장은 WMS만 가진다**(FS-029 D50) — 읽는 쪽은 수량을 저장하지 않고
볼 때마다 여기서 읽는다.
WMS를 꺼 두었으면 None을 돌려주고, CMMS는 재고 칸 없이 동작한다.

호출자의 범위(scoped: 활성 세대가 확정된 AuthContext)로만 조회한다.
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import Any

from sqlalchemy import Connection, text

from fs.common.auth import AuthContext
from fs.common.scope import module_available


def enabled(connection: Connection, scoped: AuthContext) -> bool:
    """WMS 사용 여부. None 반환이 '꺼짐'인지 '대상 없음'인지 구분할 때 쓴다."""
    return module_available(connection, scoped.workspace_id, "wms")


def stock_on_hand(
    connection: Connection, scoped: AuthContext, item_codes: list[str]
) -> dict[str, dict[str, Any]] | None:
    """품목 코드별 재고 `{itemCode: {qtyOnHand, unit, safetyStock, isShort}}`. WMS가 꺼져 있으면 None.

    재고는 `wms.stock_move`의 합이다(CMMS는 저장하지 않는다). 안전 재고가 설정된 품목만
    부족 여부를 가린다 — 기준이 없으면 '부족'이라고 말할 수 없다.

    목록에 없는(WMS에 등록되지 않은) 코드는 결과에서 빠진다. 호출 쪽이 '연결 안 됨'으로 다룬다.
    """
    if not enabled(connection, scoped):
        return None
    if not item_codes:
        return {}
    rows = connection.execute(
        text(
            "SELECT i.item_code, i.base_unit, i.safety_stock, "
            " COALESCE((SELECT sum(m.qty_delta) FROM wms.stock_move m "
            "   WHERE m.workspace_id=i.workspace_id AND m.generation_id=i.generation_id "
            "     AND m.item_id=i.id), 0) qty_on_hand "
            "FROM wms.item i WHERE i.workspace_id=:w AND i.generation_id=:g "
            "  AND i.item_code = ANY(:codes)"
        ),
        {
            "w": scoped.workspace_id,
            "g": scoped.generation_id,
            "codes": list(item_codes),
        },
    ).mappings()
    out: dict[str, dict[str, Any]] = {}
    for row in rows:
        on_hand = Decimal(str(row["qty_on_hand"]))
        safety = row["safety_stock"]
        out[row["item_code"]] = {
            "qtyOnHand": f"{on_hand:.3f}",
            "unit": row["base_unit"],
            "safetyStock": None if safety is None else f"{Decimal(str(safety)):.3f}",
            # 기준이 없으면 '부족하지 않다'가 아니라 **판단하지 않는다**(None).
            "isShort": None if safety is None else on_hand < Decimal(str(safety)),
        }
    return out


def supply_items(
    connection: Connection, scoped: AuthContext
) -> list[dict[str, Any]] | None:
    """소모품(SUPPLY) 품목 `[{itemCode, name, baseUnit, safetyStock}]`. WMS가 꺼져 있으면 None.

    CMMS 예비품을 WMS 품목에 이어 붙일 때 고르는 목록이다(DSN-21 Q6).
    """
    if not enabled(connection, scoped):
        return None
    rows = connection.execute(
        text(
            "SELECT item_code, name, base_unit, safety_stock FROM wms.item "
            "WHERE workspace_id=:w AND generation_id=:g AND item_class='SUPPLY' AND is_active "
            "ORDER BY item_code"
        ),
        {"w": scoped.workspace_id, "g": scoped.generation_id},
    ).mappings()
    return [
        {
            "itemCode": row["item_code"],
            "name": row["name"],
            "baseUnit": row["base_unit"],
            "safetyStock": None
            if row["safety_stock"] is None
            else f"{Decimal(str(row['safety_stock'])):.3f}",
        }
        for row in rows
    ]


# 검수에서 격리로 뺀 줄 = QMS 수입 검사 대상(DSN-13 F18). 공지 1건·줄 1개가 검사 1건의 원천이다.
_TO_INSPECT = """
SELECT n.notice_no, n.notice_kind, n.partner_ref, n.inspected_at, l.line_no, l.lot_no,
       l.quarantined_qty, i.item_code, i.name item_name, i.base_unit
FROM wms.inbound_notice n
JOIN wms.inbound_notice_line l ON l.workspace_id=n.workspace_id
 AND l.generation_id=n.generation_id AND l.notice_id=n.id
JOIN wms.item i ON i.workspace_id=l.workspace_id AND i.generation_id=l.generation_id
 AND i.id=l.item_id
WHERE n.workspace_id=:w AND n.generation_id=:g AND n.status='INSPECTED'
  AND l.quarantined_qty > 0
ORDER BY n.inspected_at DESC, n.notice_no, l.line_no
"""


def inbound_lots_to_inspect(
    connection: Connection, scoped: AuthContext
) -> list[dict[str, Any]] | None:
    """검수에서 격리된 입고 줄 `[{sourceRef, noticeNo, noticeKind, partnerCode, lotNo, itemCode, qty, unit}]`.

    WMS가 꺼져 있으면 None. QMS 수입·반품 검사의 대상 목록이다(DSN-14 F11) —
    `noticeKind`가 SALES_RETURN이면 반품 검사, 나머지는 수입 검사다.
    이미 검사한 줄을 거르지 않는다. QMS가 자기 `source_ref`로 가린다.
    """
    if not enabled(connection, scoped):
        return None
    rows = connection.execute(
        text(_TO_INSPECT), {"w": scoped.workspace_id, "g": scoped.generation_id}
    ).mappings()
    return [
        {
            "sourceRef": f"{row['notice_no']}:{row['line_no']}",
            "noticeNo": row["notice_no"],
            "noticeKind": row["notice_kind"],
            "partnerCode": row["partner_ref"],
            "inspectedAt": row["inspected_at"].isoformat(),
            "lotNo": row["lot_no"],
            "itemCode": row["item_code"],
            "itemName": row["item_name"],
            "qty": f"{Decimal(str(row['quarantined_qty'])):.3f}",
            "unit": row["base_unit"],
        }
        for row in rows
    ]


def lots(
    connection: Connection, scoped: AuthContext, item_code: str | None = None
) -> list[dict[str, Any]] | None:
    """LOT 대장 `[{lotNo, itemCode, origin, status, receivedOn, supplierLotNo, expiryDate}]`. WMS 꺼짐이면 None.

    품목 코드를 주면 그 품목만. QMS가 검사 대상 LOT을 직접 고를 때 쓴다.
    """
    if not enabled(connection, scoped):
        return None
    rows = connection.execute(
        text(
            "SELECT t.lot_no, t.origin, t.status, t.received_on, t.supplier_lot_no, "
            " t.expiry_date, i.item_code, i.name item_name, i.base_unit "
            "FROM wms.lot t "
            "JOIN wms.item i ON i.workspace_id=t.workspace_id "
            " AND i.generation_id=t.generation_id AND i.id=t.item_id "
            "WHERE t.workspace_id=:w AND t.generation_id=:g "
            "  AND (CAST(:code AS text) IS NULL OR i.item_code=:code) "
            "ORDER BY t.received_on DESC, t.lot_no"
        ),
        {"w": scoped.workspace_id, "g": scoped.generation_id, "code": item_code},
    ).mappings()
    return [
        {
            "lotNo": row["lot_no"],
            "itemCode": row["item_code"],
            "itemName": row["item_name"],
            "unit": row["base_unit"],
            "origin": row["origin"],
            "status": row["status"],
            "receivedOn": row["received_on"].isoformat(),
            "supplierLotNo": row["supplier_lot_no"],
            "expiryDate": None
            if row["expiry_date"] is None
            else row["expiry_date"].isoformat(),
        }
        for row in rows
    ]


def receipts(
    connection: Connection, scoped: AuthContext, date_from: date, date_to: date
) -> list[dict[str, Any]] | None:
    """검수를 마친 입고 `[{noticeNo, noticeKind, partnerRef, inspectedAt, lines:[...]}]`. WMS 꺼짐이면 None.

    ERP 매입이 발주 입고분을 읽는다(DSN-11 F23 PO_RECEIPT). **검수한 것만** 준다 —
    도착만 하고 검수 전인 입고는 아직 받은 수량이 정해지지 않았다.
    `acceptedQty`는 정상 입고, `quarantinedQty`는 격리다. 격리분은 매입 대상이 아니라고 읽는 쪽이 정한다.
    """
    if not enabled(connection, scoped):
        return None
    rows = connection.execute(
        text(
            "SELECT n.notice_no, n.notice_kind, n.partner_ref, n.inspected_at, n.warehouse_id, "
            "       l.line_no, i.item_code, i.base_unit, l.accepted_qty, l.quarantined_qty, l.shortage_qty "
            "FROM wms.inbound_notice n "
            "JOIN wms.inbound_notice_line l ON l.workspace_id=n.workspace_id "
            " AND l.generation_id=n.generation_id AND l.notice_id=n.id "
            "JOIN wms.item i ON i.workspace_id=l.workspace_id AND i.generation_id=l.generation_id "
            " AND i.id=l.item_id "
            "WHERE n.workspace_id=:w AND n.generation_id=:g AND n.status='INSPECTED' "
            "  AND n.inspected_at >= CAST(:date_from AS date) "
            "  AND n.inspected_at < CAST(:date_to AS date) + interval '1 day' "
            "ORDER BY n.inspected_at, n.notice_no, l.line_no"
        ),
        {
            "w": scoped.workspace_id,
            "g": scoped.generation_id,
            "date_from": date_from,
            "date_to": date_to,
        },
    ).mappings()
    notices: dict[str, dict[str, Any]] = {}
    for r in rows:
        notice = notices.setdefault(
            r["notice_no"],
            {
                "noticeNo": r["notice_no"],
                "noticeKind": r["notice_kind"],
                "partnerRef": r["partner_ref"],
                "inspectedAt": r["inspected_at"].isoformat(),
                "lines": [],
            },
        )
        notice["lines"].append(
            {
                "lineNo": r["line_no"],
                "itemCode": r["item_code"],
                "unit": r["base_unit"],
                "acceptedQty": f"{Decimal(str(r['accepted_qty'])):.3f}",
                "quarantinedQty": f"{Decimal(str(r['quarantined_qty'])):.3f}",
                "shortageQty": f"{Decimal(str(r['shortage_qty'])):.3f}",
            }
        )
    return list(notices.values())


def stock_moves(
    connection: Connection, scoped: AuthContext, month: str
) -> list[dict[str, Any]] | None:
    """그 달 품목별 수불 `[{itemCode, unit, openingQty, inQty, outQty, closingQty}]`. WMS 꺼짐이면 None.

    ERP 재고자산 평가(DSN-11 F35)가 월 이동평균 단가를 낼 때 **수량**을 여기서 읽는다.
    금액은 ERP의 매입 금액이라 여기서 주지 않는다. 확정(posted) 전표만 센다.
    움직임이 없어도 기초 수량이 있으면 준다 — 그 달 재고가 0이라는 뜻이 아니다.
    """
    if not enabled(connection, scoped):
        return None
    rows = connection.execute(
        text(
            "SELECT i.item_code, i.base_unit, "
            " COALESCE(sum(m.qty_delta) FILTER (WHERE d.document_month < :month), 0) opening, "
            " COALESCE(sum(m.qty_delta) FILTER (WHERE d.document_month = :month AND m.qty_delta > 0), 0) moved_in, "
            " COALESCE(-sum(m.qty_delta) FILTER (WHERE d.document_month = :month AND m.qty_delta < 0), 0) moved_out "
            "FROM wms.item i "
            "LEFT JOIN wms.stock_move m ON m.workspace_id=i.workspace_id "
            " AND m.generation_id=i.generation_id AND m.item_id=i.id "
            "LEFT JOIN wms.stock_document d ON d.workspace_id=m.workspace_id "
            " AND d.generation_id=m.generation_id AND d.id=m.document_id AND d.status='posted' "
            "WHERE i.workspace_id=:w AND i.generation_id=:g "
            "GROUP BY i.item_code, i.base_unit ORDER BY i.item_code"
        ),
        {"w": scoped.workspace_id, "g": scoped.generation_id, "month": month},
    ).mappings()
    out = []
    for r in rows:
        opening = Decimal(str(r["opening"]))
        moved_in = Decimal(str(r["moved_in"]))
        moved_out = Decimal(str(r["moved_out"]))
        out.append(
            {
                "itemCode": r["item_code"],
                "unit": r["base_unit"],
                "openingQty": f"{opening:.3f}",
                "inQty": f"{moved_in:.3f}",
                "outQty": f"{moved_out:.3f}",
                "closingQty": f"{opening + moved_in - moved_out:.3f}",
            }
        )
    return out


# ---- POP 현장 단말 (DSN-22 §6) ----
# 창고 스캔은 위치와 LOT 두 가지다. 품목 바코드도 받아 준다 — 현장에서 품목 라벨을 먼저
# 찍는 일이 흔하다. WMS는 여기서 읽기만 하고, 반영은 POP 확정 입력을 가져갈 때 따로 한다.
_POP_TARGETS = (
    ("LOCATION", "wms.storage_location", "code", "name", "is_active"),
    ("LOT", "wms.lot", "lot_no", "lot_no", "status"),
    ("ITEM", "wms.item", "item_code", "name", "is_active"),
)
# 상태 값의 대소문자는 표마다 다르다(wms.lot은 AVAILABLE, is_active는 참·거짓). 있는 그대로 적는다.
_POP_ALLOWED: dict[tuple[str, str], tuple[str, ...]] = {
    ("LOCATION", "true"): ("PUTAWAY", "PICK", "COUNT", "MOVE"),
    ("LOT", "AVAILABLE"): ("PUTAWAY", "PICK", "ISSUE", "COUNT", "MOVE"),
    # 보류·만료 LOT은 세는 것(실사)만 할 수 있다. 움직이려면 먼저 풀어야 한다.
    ("LOT", "HOLD"): ("COUNT",),
    ("LOT", "EXPIRED"): ("COUNT",),
    ("ITEM", "true"): ("RECEIVE", "COUNT"),
}


def pop_context(
    connection: Connection, scoped: AuthContext, barcode: str
) -> dict[str, Any] | None:
    """스캔한 바코드가 WMS의 무엇인지와 다음 허용 동작. WMS 꺼짐이면 None.

    **보류된 LOT은 경고를 함께 준다.** 보류는 상태가 아니라 따로 쌓이는 기록(`wms.lot_hold`)이라
    상태만 보면 놓친다. 경고가 있어도 `allowed`를 비우지는 않는다 — 막을지는 현장 규칙이고,
    여기서 할 일은 **아는 것을 다 말하는 것**이다.
    """
    if not enabled(connection, scoped):
        return None
    params = {"w": scoped.workspace_id, "g": scoped.generation_id, "code": barcode}
    for kind, table, column, label, state in _POP_TARGETS:
        row = (
            connection.execute(
                text(
                    f"SELECT id, {column} code, {label} label, {state} state FROM {table} "
                    f"WHERE workspace_id=:w AND generation_id=:g AND {column}=:code"
                ),
                params,
            )
            .mappings()
            .first()
        )
        if row is None:
            continue
        state_text = (
            str(row["state"]).lower()
            if isinstance(row["state"], bool)
            else str(row["state"])
        )
        warning = None
        if kind == "LOT":
            warning = connection.execute(
                text(
                    "SELECT reason FROM wms.lot_hold WHERE workspace_id=:w "
                    "AND generation_id=:g AND lot_id=:id AND released_at IS NULL "
                    "ORDER BY held_at DESC LIMIT 1"
                ),
                {**params, "id": row["id"]},
            ).scalar_one_or_none()
        return {
            "barcode": barcode,
            "found": True,
            "kind": kind,
            "code": row["code"],
            "label": row["label"],
            "state": state_text,
            "allowed": list(_POP_ALLOWED.get((kind, state_text), ())),
            "warning": warning,
        }
    return {
        "barcode": barcode,
        "found": False,
        "kind": None,
        "code": None,
        "label": None,
        "state": None,
        "allowed": [],
        "warning": None,
    }


def pop_results(
    connection: Connection, scoped: AuthContext, entry_nos: list[str]
) -> dict[str, dict[str, Any]] | None:
    """POP 확정 입력의 반영 결과 `{entryNo: {result, rejectReason, importedAt}}`. WMS 꺼짐이면 None.

    **목록에 없는 번호는 아직 가져가지 않은 것**(대기)이다. MES와 같은 규칙이다.
    """
    if not enabled(connection, scoped):
        return None
    if not entry_nos:
        return {}
    rows = connection.execute(
        text(
            "SELECT pop_entry_ref, entry_kind, result, reject_reason, imported_at "
            "FROM wms.pop_import WHERE workspace_id=:w AND generation_id=:g "
            "AND pop_entry_ref = ANY(:refs)"
        ),
        {"w": scoped.workspace_id, "g": scoped.generation_id, "refs": list(entry_nos)},
    ).mappings()
    return {
        r["pop_entry_ref"]: {
            "entryKind": r["entry_kind"],
            "result": r["result"],
            "rejectReason": r["reject_reason"],
            "importedAt": r["imported_at"].isoformat(),
        }
        for r in rows
    }


# 창고 스캔은 **지시를 따라간다**. 생산은 LOT 하나로 다음 공정이 정해지지만, 창고에서
# 할 일은 사무실이 미리 낸 지시(적치·피킹·불출·검수·실사)에 적혀 있다. 그래서 스캔한 것이
# 지금 **어느 지시의 어느 줄**인지를 함께 돌려준다 — 현장이 수량과 번호를 맞히지 않게.
_PUTAWAY_TASKS = """
SELECT 'PUTAWAY' entry_kind, t.task_no doc_no, NULL::int line_no,
       i.item_code, i.name item_name, i.base_unit, t.lot_no, t.qty,
       f.code from_code, s.code to_code
FROM wms.putaway_task t
JOIN wms.item i ON i.workspace_id=t.workspace_id AND i.generation_id=t.generation_id
 AND i.id=t.item_id
JOIN wms.storage_location f ON f.workspace_id=t.workspace_id
 AND f.generation_id=t.generation_id AND f.id=t.from_location_id
LEFT JOIN wms.storage_location s ON s.workspace_id=t.workspace_id
 AND s.generation_id=t.generation_id AND s.id=t.suggested_location_id
WHERE t.workspace_id=:w AND t.generation_id=:g AND t.status='OPEN' AND t.lot_no=:code
ORDER BY t.task_no
"""
_PICK_LINES = """
SELECT 'PICK' entry_kind, o.pick_no doc_no, l.line_no,
       i.item_code, i.name item_name, i.base_unit, l.lot_no, l.qty,
       f.code from_code, NULL::varchar to_code
FROM wms.pick_line l
JOIN wms.pick_order o ON o.workspace_id=l.workspace_id
 AND o.generation_id=l.generation_id AND o.id=l.pick_order_id
JOIN wms.item i ON i.workspace_id=l.workspace_id AND i.generation_id=l.generation_id
 AND i.id=l.item_id
JOIN wms.storage_location f ON f.workspace_id=l.workspace_id
 AND f.generation_id=l.generation_id AND f.id=l.location_id
WHERE l.workspace_id=:w AND l.generation_id=:g AND o.status='OPEN'
  AND l.lot_no=:code AND l.picked_qty IS NULL
ORDER BY l.sequence_no, l.line_no
"""
# 불출은 LOT을 현장이 고르지 않는다 — WMS가 선입선출로 고른다(F25). 찍은 LOT의 **품목**이
# 요청 줄과 맞는지만 본다. 찍은 것은 "이 자재를 지금 내보낸다"는 현장의 증거다.
_ISSUE_LINES = """
SELECT 'ISSUE' entry_kind, r.request_no doc_no, l.line_no,
       i.item_code, i.name item_name, i.base_unit, CAST(:code AS varchar) lot_no, l.qty,
       NULL::varchar from_code, f.code to_code
FROM wms.issue_request_line l
JOIN wms.issue_request r ON r.workspace_id=l.workspace_id
 AND r.generation_id=l.generation_id AND r.id=l.issue_request_id
JOIN wms.item i ON i.workspace_id=l.workspace_id AND i.generation_id=l.generation_id
 AND i.id=l.item_id
JOIN wms.storage_location f ON f.workspace_id=r.workspace_id
 AND f.generation_id=r.generation_id AND f.id=r.line_location_id
JOIN wms.lot t ON t.workspace_id=l.workspace_id AND t.generation_id=l.generation_id
 AND t.item_id=l.item_id AND t.lot_no=:code
WHERE l.workspace_id=:w AND l.generation_id=:g AND r.status='OPEN'
  AND l.issued_qty IS NULL
ORDER BY r.request_no, l.line_no
"""
_RECEIVE_LINES = """
SELECT 'RECEIVE' entry_kind, n.notice_no doc_no, l.line_no,
       i.item_code, i.name item_name, i.base_unit, l.lot_no, l.expected_qty qty,
       NULL::varchar from_code, p.code to_code
FROM wms.inbound_notice_line l
JOIN wms.inbound_notice n ON n.workspace_id=l.workspace_id
 AND n.generation_id=l.generation_id AND n.id=l.notice_id
JOIN wms.item i ON i.workspace_id=l.workspace_id AND i.generation_id=l.generation_id
 AND i.id=l.item_id
JOIN wms.storage_location p ON p.workspace_id=l.workspace_id
 AND p.generation_id=l.generation_id AND p.id=l.normal_location_id
WHERE l.workspace_id=:w AND l.generation_id=:g AND n.status='ARRIVED'
  AND i.item_code=:code AND l.accepted_qty IS NULL
ORDER BY n.notice_no, l.line_no
"""
# 실사는 **장부 수량을 주지 않는다**. 보여 주면 그대로 받아 적는다 — 그러면 실사가 아니다.
_COUNT_LINES = """
SELECT 'COUNT' entry_kind, o.count_no doc_no, NULL::int line_no,
       i.item_code, i.name item_name, i.base_unit, l.lot_no, NULL::numeric qty,
       f.code from_code, NULL::varchar to_code, l.id line_id
FROM wms.count_line l
JOIN wms.count_order o ON o.workspace_id=l.workspace_id
 AND o.generation_id=l.generation_id AND o.id=l.count_order_id
JOIN wms.item i ON i.workspace_id=l.workspace_id AND i.generation_id=l.generation_id
 AND i.id=l.item_id
JOIN wms.storage_location f ON f.workspace_id=l.workspace_id
 AND f.generation_id=l.generation_id AND f.id=l.location_id
WHERE l.workspace_id=:w AND l.generation_id=:g AND o.status IN ('OPEN', 'COUNTED')
  AND f.code=:code AND l.counted_qty IS NULL
ORDER BY i.item_code, l.lot_no NULLS FIRST
"""
_BY_KIND = {
    "LOT": (_PUTAWAY_TASKS, _PICK_LINES, _ISSUE_LINES),
    "ITEM": (_RECEIVE_LINES,),
    "LOCATION": (_COUNT_LINES,),
}


def pop_plan(
    connection: Connection, scoped: AuthContext, kind: str, code: str
) -> dict[str, Any] | None:
    """스캔한 것이 지금 **어느 지시의 어느 줄**인지 `{tasks:[…]}`. WMS 꺼짐이면 None.

    `tasks`가 비면 그 바코드로 할 열린 지시가 없다는 뜻이다. 막지는 않는다 —
    무엇이 없는지 말해 주는 것이 여기서 할 일이고, 거부는 가져오기가 한다.
    """
    if not enabled(connection, scoped):
        return None
    params = {"w": scoped.workspace_id, "g": scoped.generation_id, "code": code}
    tasks: list[dict[str, Any]] = []
    for sql in _BY_KIND.get(kind, ()):
        for r in connection.execute(text(sql), params).mappings():
            tasks.append(
                {
                    "entryKind": r["entry_kind"],
                    "docNo": r["doc_no"],
                    "lineNo": r["line_no"],
                    "lineId": r.get("line_id"),
                    "itemCode": r["item_code"],
                    "itemName": r["item_name"],
                    "lotNo": r["lot_no"],
                    "unit": r["base_unit"],
                    "qty": None
                    if r["qty"] is None
                    else f"{Decimal(str(r['qty'])):.3f}",
                    "fromLocation": r["from_code"],
                    "toLocation": r["to_code"],
                }
            )
    return {"found": True, "tasks": tasks}


# 창고 단말의 "내 작업 목록"(POP T-02). 스캔(`pop_plan`)은 바코드 하나로 묻지만 여기서는
# **구역 하나로** 묻는다 — 단말이 선 자리에서 지금 할 일이 무엇인지. 단말 위치가 구역이면
# 그 아래 랙·칸의 일까지 모은다.
_HERE = """
WITH RECURSIVE here AS (
  SELECT id FROM wms.storage_location
   WHERE workspace_id=:w AND generation_id=:g AND code=:code
  UNION ALL
  SELECT l.id FROM wms.storage_location l JOIN here h ON l.parent_location_id=h.id
   WHERE l.workspace_id=:w AND l.generation_id=:g
)
"""
_AREA_TASKS = (
    _HERE
    + """
SELECT 'PUTAWAY' entry_kind, t.task_no doc_no, NULL::int line_no, i.item_code,
       i.name item_name, i.base_unit, t.lot_no, t.qty, f.code from_code, s.code to_code
FROM wms.putaway_task t
JOIN wms.item i ON i.workspace_id=t.workspace_id AND i.generation_id=t.generation_id
 AND i.id=t.item_id
JOIN wms.storage_location f ON f.workspace_id=t.workspace_id
 AND f.generation_id=t.generation_id AND f.id=t.from_location_id
LEFT JOIN wms.storage_location s ON s.workspace_id=t.workspace_id
 AND s.generation_id=t.generation_id AND s.id=t.suggested_location_id
WHERE t.workspace_id=:w AND t.generation_id=:g AND t.status='OPEN'
  AND (t.from_location_id IN (SELECT id FROM here)
       OR t.suggested_location_id IN (SELECT id FROM here))
UNION ALL
SELECT 'PICK', o.pick_no, l.line_no, i.item_code, i.name, i.base_unit, l.lot_no, l.qty,
       f.code, NULL::varchar
FROM wms.pick_line l
JOIN wms.pick_order o ON o.workspace_id=l.workspace_id
 AND o.generation_id=l.generation_id AND o.id=l.pick_order_id
JOIN wms.item i ON i.workspace_id=l.workspace_id AND i.generation_id=l.generation_id
 AND i.id=l.item_id
JOIN wms.storage_location f ON f.workspace_id=l.workspace_id
 AND f.generation_id=l.generation_id AND f.id=l.location_id
WHERE l.workspace_id=:w AND l.generation_id=:g AND o.status='OPEN'
  AND l.picked_qty IS NULL AND l.location_id IN (SELECT id FROM here)
UNION ALL
SELECT 'ISSUE', r.request_no, l.line_no, i.item_code, i.name, i.base_unit, NULL::varchar,
       l.qty, NULL::varchar, f.code
FROM wms.issue_request_line l
JOIN wms.issue_request r ON r.workspace_id=l.workspace_id
 AND r.generation_id=l.generation_id AND r.id=l.issue_request_id
JOIN wms.item i ON i.workspace_id=l.workspace_id AND i.generation_id=l.generation_id
 AND i.id=l.item_id
JOIN wms.storage_location f ON f.workspace_id=r.workspace_id
 AND f.generation_id=r.generation_id AND f.id=r.line_location_id
WHERE l.workspace_id=:w AND l.generation_id=:g AND r.status='OPEN'
  AND l.issued_qty IS NULL
ORDER BY 1, 2, 3
"""
)


def pop_tasks(
    connection: Connection, scoped: AuthContext, location_code: str, limit: int = 50
) -> list[dict[str, Any]] | None:
    """그 구역에서 기다리는 적치·피킹·불출 `[{entryKind, docNo, …}]`. WMS 꺼짐이면 None.

    생산 불출은 **구역으로 거르지 않는다** — 불출 요청은 받을 자리(생산 라인)만 적고 어느
    LOT을 어디서 뺄지는 WMS가 선입선출로 고른다. 그래서 창고 전체의 일이다.
    """
    if not enabled(connection, scoped):
        return None
    rows = connection.execute(
        text(_AREA_TASKS + " LIMIT :limit"),
        {
            "w": scoped.workspace_id,
            "g": scoped.generation_id,
            "code": location_code,
            "limit": limit,
        },
    ).mappings()
    return [
        {
            "entryKind": r["entry_kind"],
            "docNo": r["doc_no"],
            "lineNo": r["line_no"],
            "lineId": None,
            "itemCode": r["item_code"],
            "itemName": r["item_name"],
            "lotNo": r["lot_no"],
            "unit": r["base_unit"],
            "qty": None if r["qty"] is None else f"{Decimal(str(r['qty'])):.3f}",
            "fromLocation": r["from_code"],
            "toLocation": r["to_code"],
        }
        for r in rows
    ]


# 피킹을 마친 출하지시. 예약에 ERP 출하지시 참고가 없으면 TMS가 쓸 수 없어 뺀다.
_PICKED_SHIPMENTS = """
SELECT r.shipment_order_ref, p.pick_no, p.picked_at
FROM wms.pick_order p
JOIN wms.stock_reservation r ON r.workspace_id=p.workspace_id
 AND r.generation_id=p.generation_id AND r.id=p.reservation_id
WHERE p.workspace_id=:w AND p.generation_id=:g AND p.status='PICKED'
  AND r.shipment_order_ref IS NOT NULL
ORDER BY p.picked_at, p.pick_no
"""


def picked_shipments(
    connection: Connection, scoped: AuthContext
) -> list[dict[str, Any]] | None:
    """피킹을 마친 출하지시 `[{shipmentOrderNo, pickNo, pickedAt}]`. WMS 꺼짐이면 None.

    TMS가 배차 대상에 '피킹 완료' 배지를 붙일 때 읽는다(DSN-23 Q1·D2). **수량은 주지 않는다** —
    배차 대상과 적재 중량은 ERP 출하지시 줄에서 온다. 여기 없는 출하지시는 아직 피킹 전이고,
    TMS는 경고만 하고 배차를 막지 않는다.
    """
    if not enabled(connection, scoped):
        return None
    rows = connection.execute(
        text(_PICKED_SHIPMENTS),
        {"w": scoped.workspace_id, "g": scoped.generation_id},
    ).mappings()
    return [
        {
            "shipmentOrderNo": r["shipment_order_ref"],
            "pickNo": r["pick_no"],
            "pickedAt": None if r["picked_at"] is None else r["picked_at"].isoformat(),
        }
        for r in rows
    ]


_INBOUND_NOTICES = """
SELECT n.notice_no, n.notice_kind, n.status, n.expected_on, n.partner_ref,
       n.vehicle_no, n.arrived_at,
       l.line_no, i.item_code, i.name item_name, l.expected_qty, i.base_unit
FROM wms.inbound_notice n
JOIN wms.inbound_notice_line l ON l.workspace_id=n.workspace_id
 AND l.generation_id=n.generation_id AND l.notice_id=n.id
JOIN wms.item i ON i.workspace_id=l.workspace_id AND i.generation_id=l.generation_id
 AND i.id=l.item_id
WHERE n.workspace_id=:w AND n.generation_id=:g
"""


def inbound_notices(
    connection: Connection, scoped: AuthContext, open_only: bool = True
) -> list[dict[str, Any]] | None:
    """입고 예정 `[{noticeNo, noticeKind, status, expectedOn, partnerRef, vehicleNo, arrivedAt, lines:[...]}]`.

    WMS가 꺼져 있으면 None. TMS가 조달 운행의 방문지를 고를 때 읽는다(DSN-23 Q6).
    `open_only`면 아직 도착하지 않은 것(PLANNED)만 — 도착·검수는 운송이 끝난 것이다.
    **차량·도착은 WMS가 그대로 쥔다**(TMS는 자기 쪽 도착을 `inbound_arrivals`로 내줄 뿐이다).
    """
    if not enabled(connection, scoped):
        return None
    where = " AND n.status='PLANNED'" if open_only else " AND n.status<>'CANCELLED'"
    rows = connection.execute(
        text(
            _INBOUND_NOTICES + where + " ORDER BY n.expected_on, n.notice_no, l.line_no"
        ),
        {"w": scoped.workspace_id, "g": scoped.generation_id},
    ).mappings()
    notices: dict[str, dict[str, Any]] = {}
    for r in rows:
        notice = notices.setdefault(
            r["notice_no"],
            {
                "noticeNo": r["notice_no"],
                "noticeKind": r["notice_kind"],
                "status": r["status"],
                "expectedOn": None
                if r["expected_on"] is None
                else r["expected_on"].isoformat(),
                "partnerRef": r["partner_ref"],
                "vehicleNo": r["vehicle_no"],
                "arrivedAt": None
                if r["arrived_at"] is None
                else r["arrived_at"].isoformat(),
                "lines": [],
            },
        )
        notice["lines"].append(
            {
                "lineNo": r["line_no"],
                "itemCode": r["item_code"],
                "itemName": r["item_name"],
                "expectedQty": f"{Decimal(str(r['expected_qty'])):.3f}",
                "unit": r["base_unit"],
            }
        )
    return list(notices.values())


def plm_imports(
    connection: Connection, scoped: AuthContext
) -> list[dict[str, Any]] | None:
    """PLM에서 가져온 것 `[{kind, ref, revision, localCode, localName}]`. WMS 꺼짐이면 None.

    PD-11 가져가기 현황이 읽는다(DSN-24 F42). WMS가 가져오는 것은 품목뿐이다.
    """
    if not enabled(connection, scoped):
        return None
    rows = connection.execute(
        text(
            "SELECT item_code, name, plm_part_no, plm_revision FROM wms.item "
            "WHERE workspace_id=:w AND generation_id=:g AND plm_part_no IS NOT NULL "
            "ORDER BY plm_part_no"
        ),
        {"w": scoped.workspace_id, "g": scoped.generation_id},
    )
    return [
        {
            "kind": "PART",
            "ref": r.plm_part_no,
            "revision": r.plm_revision,
            "localCode": r.item_code,
            "localName": r.name,
        }
        for r in rows
    ]
