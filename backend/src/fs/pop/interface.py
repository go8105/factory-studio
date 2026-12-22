"""POP 읽기 전용 조회 인터페이스 (DSN-22 §6).

MES·WMS가 **자기 API가 불릴 때** 여기서 미반영 확정 입력을 가져가 자기 규칙으로 다시 검증해
반영한다(Q1 지연 가져오기). POP는 다른 스키마에 쓰지 않고, 반영 결과는 MES·WMS의
`pop_results(entry_nos)`로 되읽어 화면에 보여 준다.

- **입력 번호(`entry_no`)가 멱등 키다.** 가져가는 쪽은 `<스키마>.pop_import.pop_entry_ref`에
  그 번호로 한 줄을 남기고, 같은 번호를 두 번 반영하지 않는다(UK가 받친다).
- **취소는 지우는 것이 아니라 CANCEL 입력이다.** 가져가는 쪽이 원 입력의 반영을 되돌린다.
  그래서 `confirmed_entries`는 CANCEL도 함께 준다.
- POP가 꺼져 있으면 None이다. 빈 목록(가져갈 것이 없다)과 구분하라고 그렇게 한다.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import Connection, text

from fs.common.auth import AuthContext
from fs.common.scope import module_available

# 가져가는 쪽이 다루는 입력 종류. `pop.entry.target_solution`으로 갈린다.
SOLUTIONS = ("MES", "WMS")

_ENTRIES = """
SELECT e.id, e.entry_no, e.target_solution, e.entry_kind, e.confirmed_at,
       e.operator_code, e.terminal_code, e.barcode_value, e.lot_no, e.work_order_no,
       e.equipment_code, e.item_code, e.location_code, e.to_location_code,
       e.packing_no, e.doc_no, e.qty, e.good_qty, e.defect_qty, e.unit,
       e.reason_code, e.note,
       c.entry_no cancels_entry_no, r.entry_no resubmit_of_entry_no
FROM pop.entry e
LEFT JOIN pop.entry c ON c.workspace_id=e.workspace_id
 AND c.generation_id=e.generation_id AND c.id=e.cancels_entry_id
LEFT JOIN pop.entry r ON r.workspace_id=e.workspace_id
 AND r.generation_id=e.generation_id AND r.id=e.resubmit_of_id
WHERE e.workspace_id=:w AND e.generation_id=:g AND e.target_solution=:solution
"""
_LINES = """
SELECT l.entry_id, l.line_no, l.line_kind, l.code, l.value, l.pass_value
FROM pop.entry_line l
JOIN pop.entry e ON e.workspace_id=l.workspace_id AND e.generation_id=l.generation_id
 AND e.id=l.entry_id
WHERE l.workspace_id=:w AND l.generation_id=:g AND e.target_solution=:solution
ORDER BY l.entry_id, l.line_no
"""
_CALLS = """
SELECT c.call_no, c.call_kind, c.status, c.raised_at, c.acked_at, c.responder_name,
       c.note, t.code terminal_code, t.name terminal_name, t.location_code,
       o.code operator_code, o.name operator_name
FROM pop.call c
JOIN pop.terminal t ON t.workspace_id=c.workspace_id
 AND t.generation_id=c.generation_id AND t.id=c.terminal_id
JOIN pop.operator o ON o.workspace_id=c.workspace_id
 AND o.generation_id=c.generation_id AND o.id=c.operator_id
WHERE c.workspace_id=:w AND c.generation_id=:g AND c.status <> 'DONE'
ORDER BY c.raised_at
"""


def _s(scoped: AuthContext) -> dict[str, int]:
    return {"w": scoped.workspace_id, "g": scoped.generation_id}


def enabled(connection: Connection, scoped: AuthContext) -> bool:
    """POP 사용 여부. None 반환이 '꺼짐'인지 '대상 없음'인지 구분할 때 쓴다."""
    return module_available(connection, scoped.workspace_id, "pop")


def _number(value: Any) -> str | None:
    return None if value is None else str(value)


def confirmed_entries(
    connection: Connection,
    scoped: AuthContext,
    target_solution: str,
    since: datetime | None = None,
) -> list[dict[str, Any]] | None:
    """가져갈 확정 입력 `[{entryNo, entryKind, …, lines:[…]}]`. POP 꺼짐이면 None.

    `since`를 주면 그 시각 **뒤에** 확정한 것만 준다. 안 주면 전부다 — 가져가는 쪽은
    `pop_import`에 이미 있는 번호를 건너뛰므로 전부 받아도 두 번 반영되지 않는다.
    확정 시각 순서로 준다: 취소는 원 입력보다 늦으므로 순서대로 처리하면 맞다.
    """
    if not enabled(connection, scoped):
        return None
    if target_solution not in SOLUTIONS:
        return []
    params = {**_s(scoped), "solution": target_solution, "since": since}
    where = " AND (CAST(:since AS timestamptz) IS NULL OR e.confirmed_at > :since)"
    rows = connection.execute(
        text(_ENTRIES + where + " ORDER BY e.confirmed_at, e.id"), params
    ).mappings()
    entries: dict[int, dict[str, Any]] = {}
    for row in rows:
        entries[row["id"]] = {
            "entryNo": row["entry_no"],
            "entryKind": row["entry_kind"],
            "confirmedAt": row["confirmed_at"].isoformat(),
            "operatorCode": row["operator_code"],
            "terminalCode": row["terminal_code"],
            "barcodeValue": row["barcode_value"],
            "lotNo": row["lot_no"],
            "workOrderNo": row["work_order_no"],
            "equipmentCode": row["equipment_code"],
            "itemCode": row["item_code"],
            "locationCode": row["location_code"],
            "toLocationCode": row["to_location_code"],
            "packingNo": row["packing_no"],
            "docNo": row["doc_no"],
            "qty": _number(row["qty"]),
            "goodQty": _number(row["good_qty"]),
            "defectQty": _number(row["defect_qty"]),
            "unit": row["unit"],
            "reasonCode": row["reason_code"],
            "note": row["note"],
            # 취소는 **원 입력 번호**로 가리킨다. 가져가는 쪽은 그 번호의 반영을 되돌린다.
            "cancelsEntryNo": row["cancels_entry_no"],
            "resubmitOfEntryNo": row["resubmit_of_entry_no"],
            "lines": [],
        }
    if entries:
        for line in connection.execute(text(_LINES), params).mappings():
            entry = entries.get(line["entry_id"])
            if entry is not None:
                entry["lines"].append(
                    {
                        "lineNo": line["line_no"],
                        "lineKind": line["line_kind"],
                        "code": line["code"],
                        "value": _number(line["value"]),
                        "passValue": line["pass_value"],
                    }
                )
    return list(entries.values())


def open_calls(
    connection: Connection, scoped: AuthContext
) -> list[dict[str, Any]] | None:
    """끝나지 않은 호출(안돈) `[{callNo, callKind, status, …}]`. POP 꺼짐이면 None.

    호출은 **POP 안에서만** 관리한다(Q4) — CMMS 신호로 넘기지 않는다. EIP 요약이 읽는다.
    """
    if not enabled(connection, scoped):
        return None
    return [
        {
            "callNo": r["call_no"],
            "callKind": r["call_kind"],
            "status": r["status"],
            "raisedAt": r["raised_at"].isoformat(),
            "ackedAt": None if r["acked_at"] is None else r["acked_at"].isoformat(),
            "responderName": r["responder_name"],
            "note": r["note"],
            "terminalCode": r["terminal_code"],
            "terminalName": r["terminal_name"],
            "locationCode": r["location_code"],
            "operatorCode": r["operator_code"],
            "operatorName": r["operator_name"],
        }
        for r in connection.execute(text(_CALLS), _s(scoped)).mappings()
    ]
