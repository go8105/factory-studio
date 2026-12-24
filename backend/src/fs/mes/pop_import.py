"""POP 확정 입력 가져오기 (DSN-22 Q1 · MES F36, 화면 M-23).

POP는 현장이 찍은 것을 자기 원장에 쌓기만 한다. **실적이 되는 것은 여기서다.** MES는 자기
API가 불릴 때 미반영 입력을 읽어 **자기 규칙으로 다시 검증**하고, 통과하면 MES 행을 만들고
아니면 사유와 함께 거부한다. 배경 작업은 없다.

세 가지를 지킨다.

- **규칙을 두 번 적지 않는다.** 화면이 쓰는 함수(`execution.apply_*`·`packing.apply_*`)를 그대로
  부른다. 현장 입력이라고 느슨하게 받으면 화면으로 넣은 실적과 뜻이 달라진다.
- **입력 번호가 멱등 키다.** `mes.pop_import`의 UK가 같은 번호를 두 번 반영하지 못하게 막고,
  이미 있는 번호는 건너뛴다.
- **거부도 기록이다.** 거부한 입력은 거부 사유와 함께 남아 현장 화면(T-17)에 그대로 보인다.
  POP 행은 건드리지 않는다 — 교차 쓰기 금지(FS-013 §6).
"""

from __future__ import annotations

from decimal import Decimal
from typing import Any

from sqlalchemy import Connection, text
from sqlalchemy.exc import DBAPIError

from fs.common.auth import AuthContext
from fs.common.engine import action
from fs.common.errors import ApiError
from fs.common.scope import read_scope
from fs.mes import execution, packing
from fs.mes import repository as repo
from fs.mes.service import MODULE, _read
from fs.pop import interface as pop

_S = "workspace_id=:w AND generation_id=:g"


def _of(alias: str) -> str:
    """조인 질의의 범위 조건. `{_S}`를 그대로 쓰면 generation_id가 모호해진다(두 번 당했다)."""
    return f"{alias}.workspace_id=:w AND {alias}.generation_id=:g"


def _s(scoped: AuthContext) -> dict[str, int]:
    return {"w": scoped.workspace_id, "g": scoped.generation_id}


def _reject(message: str) -> ApiError:
    return ApiError(409, "PRECONDITION_NOT_MET", message)


def _reason(error: ApiError) -> str:
    """거부 사유는 **현장이 읽을 한 줄**이다. 칸별 오류면 그 문장을 그대로 쓴다."""
    fields = error.details.get("fields") or {}
    return ("; ".join(str(v) for v in fields.values()) or error.message)[:300]


def _scalar(connection: Connection, scoped: AuthContext, sql: str, **params):
    return connection.execute(text(sql), {**_s(scoped), **params}).scalar_one_or_none()


def _lot_id(connection: Connection, scoped: AuthContext, lot_no: str | None) -> int:
    found = _scalar(
        connection,
        scoped,
        f"SELECT id FROM mes.lot WHERE {_S} AND lot_no=:code",
        code=lot_no,
    )
    if found is None:
        raise _reject(f"LOT {lot_no}을(를) 찾을 수 없습니다.")
    return found


def _running(connection: Connection, scoped: AuthContext, lot_id: int) -> int:
    found = _scalar(
        connection,
        scoped,
        f"SELECT id FROM mes.operation_execution WHERE {_S} AND lot_id=:lot "
        "AND status='running' ORDER BY id DESC LIMIT 1",
        lot=lot_id,
    )
    if found is None:
        raise _reject("진행 중인 공정이 없습니다. 작업을 먼저 시작하세요.")
    return found


def _code_id(
    connection: Connection,
    scoped: AuthContext,
    table: str,
    column: str,
    code,
    what: str,
) -> int:
    found = _scalar(
        connection,
        scoped,
        f"SELECT id FROM {table} WHERE {_S} AND {column}=:code",
        code=code,
    )
    if found is None:
        raise _reject(f"{what} {code}을(를) 찾을 수 없습니다.")
    return found


def _next_step(connection: Connection, scoped: AuthContext, lot_id: int):
    row = (
        connection.execute(
            text(execution.LOT_SQL + " AND t.id=:id"), {**_s(scoped), "id": lot_id}
        )
        .mappings()
        .one()
    )
    lot = repo.row_dict(row)
    step = execution._next_step(lot, execution._steps(connection, scoped, lot))
    if step is None:
        raise _reject("다음에 시작할 공정이 없습니다.")
    return step


def _arrive(connection: Connection, scoped: AuthContext, entry) -> int:
    lot_id = _lot_id(connection, scoped, entry["lotNo"])
    step = _next_step(connection, scoped, lot_id)
    # UK가 막아 주기는 하지만, 그 전에 현장이 읽을 말로 거부한다.
    if _scalar(
        connection,
        scoped,
        f"SELECT id FROM mes.process_arrival WHERE {_S} AND lot_id=:lot AND route_step_id=:step",
        lot=lot_id,
        step=step["routeStepId"],
    ):
        raise _reject("이미 이 공정에 입고한 LOT입니다.")
    return connection.execute(
        text(
            "INSERT INTO mes.process_arrival (workspace_id, generation_id, lot_id, "
            "route_step_id, arrived_at, source, pop_entry_ref) "
            "VALUES (:w, :g, :lot, :step, :at, 'POP', :ref) RETURNING id"
        ),
        {
            **_s(scoped),
            "lot": lot_id,
            "step": step["routeStepId"],
            "at": entry["confirmedAt"],
            "ref": entry["entryNo"],
        },
    ).scalar_one()


def _start(connection: Connection, scoped: AuthContext, entry) -> int:
    lot_id = _lot_id(connection, scoped, entry["lotNo"])
    step = _next_step(connection, scoped, lot_id)
    equipment = _code_id(
        connection,
        scoped,
        "mes.equipment",
        "equipment_code",
        entry["equipmentCode"],
        "설비",
    )
    values = {"route_step_id": step["routeStepId"], "equipment_id": equipment}
    return execution.apply_start(
        connection, scoped, lot_id, values, pop_ref=entry["entryNo"]
    )[2]


def _defects(
    connection: Connection, scoped: AuthContext, entry, result_id: int
) -> None:
    """불량 코드별 명세. 합계가 불량 수량과 다르면 받지 않는다(코드 없는 불량은 실적이 아니다)."""
    lines = [line for line in entry["lines"] if line["lineKind"] == "DEFECT"]
    if not lines:
        return
    total = sum(Decimal(line["value"] or "0") for line in lines)
    if total != Decimal(entry["defectQty"] or "0"):
        raise _reject(f"불량 코드 합계({total.normalize():f})가 불량 수량과 다릅니다.")
    for line in lines:
        code_id = _code_id(
            connection, scoped, "mes.defect_code", "code", line["code"], "불량 코드"
        )
        connection.execute(
            text(
                "INSERT INTO mes.operation_defect (workspace_id, generation_id, "
                "operation_result_id, defect_code_id, qty, disposition) "
                "VALUES (:w, :g, :r, :c, :qty, 'PENDING')"
            ),
            {**_s(scoped), "r": result_id, "c": code_id, "qty": line["value"]},
        )


def _complete(connection: Connection, scoped: AuthContext, entry) -> int:
    lot_id = _lot_id(connection, scoped, entry["lotNo"])
    execution_id = _running(connection, scoped, lot_id)
    codes = ", ".join(line["code"] for line in entry["lines"])
    execution.apply_result(
        connection,
        scoped,
        execution_id,
        {
            "good_qty": entry["goodQty"],
            "defect_qty": entry["defectQty"] or "0",
            "defect_reason": codes or entry["note"],
        },
    )
    result_id = _scalar(
        connection,
        scoped,
        f"SELECT id FROM mes.operation_result WHERE {_S} AND execution_id=:e",
        e=execution_id,
    )
    _defects(connection, scoped, entry, result_id)
    return result_id


def _issue(connection: Connection, scoped: AuthContext, entry) -> int:
    lot_id = _lot_id(connection, scoped, entry["lotNo"])
    execution_id = _running(connection, scoped, lot_id)
    # 자재 LOT 바코드로 자재 품목을 찾는다 — 현장은 품목 코드를 치지 않는다.
    material = (
        connection.execute(
            text(
                "SELECT t.id lot_id, o.item_id, i.base_unit FROM mes.lot t "
                "JOIN mes.work_order o ON o.workspace_id=t.workspace_id "
                "AND o.generation_id=t.generation_id AND o.id=t.work_order_id "
                "JOIN mes.item i ON i.workspace_id=t.workspace_id "
                "AND i.generation_id=t.generation_id AND i.id=o.item_id "
                f"WHERE {_of('t')} AND t.lot_no=:code"
            ),
            {**_s(scoped), "code": entry["barcodeValue"]},
        )
        .mappings()
        .first()
    )
    if material is None:
        raise _reject(f"자재 LOT {entry['barcodeValue']}을(를) 찾을 수 없습니다.")
    values = {
        "material_item_id": material["item_id"],
        "material_lot_id": material["lot_id"],
        "issued_qty": entry["qty"],
        "unit": entry["unit"] or material["base_unit"],
    }
    return execution.apply_issue(
        connection, scoped, execution_id, values, pop_ref=entry["entryNo"]
    )[2]


def _pack(connection: Connection, scoped: AuthContext, entry) -> int:
    lot_id = _lot_id(connection, scoped, entry["lotNo"])
    box = _code_id(
        connection, scoped, "mes.packing_unit", "packing_no", entry["packingNo"], "박스"
    )
    return packing.apply_member(connection, scoped, box, lot_id, entry["qty"])[2]


def _receive(connection: Connection, scoped: AuthContext, entry) -> int:
    pallet = _code_id(
        connection,
        scoped,
        "mes.packing_unit",
        "packing_no",
        entry["packingNo"],
        "팔레트",
    )
    return packing.apply_receive(connection, scoped, pallet, pop_ref=entry["entryNo"])[
        2
    ]


def _downtime(connection: Connection, scoped: AuthContext, entry) -> int:
    """같은 설비에 열린 비가동이 있으면 **그것을 끝낸다.** 없으면 새로 시작한다."""
    equipment = _code_id(
        connection,
        scoped,
        "mes.equipment",
        "equipment_code",
        entry["equipmentCode"],
        "설비",
    )
    open_id = _scalar(
        connection,
        scoped,
        f"SELECT id FROM mes.downtime WHERE {_S} AND equipment_id=:e AND ended_at IS NULL",
        e=equipment,
    )
    if open_id is not None:
        connection.execute(
            text(f"UPDATE mes.downtime SET ended_at=:at WHERE {_S} AND id=:id"),
            {**_s(scoped), "at": entry["confirmedAt"], "id": open_id},
        )
        return open_id
    reason = _code_id(
        connection,
        scoped,
        "mes.reason_code",
        "code",
        entry["reasonCode"],
        "비가동 사유",
    )
    return connection.execute(
        text(
            "INSERT INTO mes.downtime (workspace_id, generation_id, equipment_id, "
            "reason_code_id, started_at, source, note) "
            "VALUES (:w, :g, :e, :r, :at, 'POP', :note) RETURNING id"
        ),
        {
            **_s(scoped),
            "e": equipment,
            "r": reason,
            "at": entry["confirmedAt"],
            "note": entry["note"],
        },
    ).scalar_one()


def _inspect(connection: Connection, scoped: AuthContext, entry) -> int:
    """공정 검사. 판정은 **MES의 기준값**으로 다시 계산한다 — 현장이 보내는 것은 측정값이다."""
    lot_id = _lot_id(connection, scoped, entry["lotNo"])
    execution_id = _running(connection, scoped, lot_id)
    timing = entry["reasonCode"]
    if timing not in ("FIRST", "MIDDLE", "LAST"):
        raise _reject("검사 시점은 초물·중물·종물 중 하나입니다.")
    items = {
        str(r["seq"]): r
        for r in connection.execute(
            text(
                "SELECT i.id, i.seq, i.method, i.lower_limit, i.upper_limit "
                "FROM mes.inspection_item i "
                "JOIN mes.operation_execution e ON e.workspace_id=i.workspace_id "
                "AND e.generation_id=i.generation_id "
                "JOIN mes.route_step s ON s.workspace_id=e.workspace_id "
                "AND s.generation_id=e.generation_id AND s.id=e.route_step_id "
                f"WHERE {_of('i')} AND e.id=:e AND i.process_id=s.process_id "
                "AND i.is_active"
            ),
            {**_s(scoped), "e": execution_id},
        ).mappings()
    }
    lines = [line for line in entry["lines"] if line["lineKind"] == "INSPECT"]
    if not lines:
        raise _reject("검사 값이 없습니다.")
    judgements = []
    for line in lines:
        item = items.get(line["code"])
        if item is None:
            raise _reject(f"{line['code']}번 검사 항목이 이 공정에 없습니다.")
        if item["method"] == "PASS_FAIL":
            ok = bool(line["passValue"])
        else:
            if line["value"] is None:
                raise _reject(f"{line['code']}번 항목은 측정값이 필요합니다.")
            value = Decimal(line["value"])
            low, high = item["lower_limit"], item["upper_limit"]
            ok = (low is None or value >= low) and (high is None or value <= high)
        judgements.append((item, line, ok))
    inspection_id = connection.execute(
        text(
            "INSERT INTO mes.process_inspection (workspace_id, generation_id, "
            "execution_id, timing, inspected_at, result, status) "
            "VALUES (:w, :g, :e, :timing, :at, :result, 'confirmed') RETURNING id"
        ),
        {
            **_s(scoped),
            "e": execution_id,
            "timing": timing,
            "at": entry["confirmedAt"],
            "result": "PASS" if all(ok for _, _, ok in judgements) else "FAIL",
        },
    ).scalar_one()
    for item, line, ok in judgements:
        connection.execute(
            text(
                "INSERT INTO mes.process_inspection_value (workspace_id, generation_id, "
                "process_inspection_id, inspection_item_id, measured_value, pass_value, "
                "judgement) VALUES (:w, :g, :i, :item, :value, :pass, :judgement)"
            ),
            {
                **_s(scoped),
                "i": inspection_id,
                "item": item["id"],
                "value": line["value"],
                "pass": line["passValue"],
                "judgement": "PASS" if ok else "FAIL",
            },
        )
    return inspection_id


APPLY = {
    "ARRIVE": _arrive,
    "START": _start,
    "COMPLETE": _complete,
    "ISSUE": _issue,
    "PACK": _pack,
    "RECEIVE": _receive,
    "DOWNTIME": _downtime,
    "INSPECT": _inspect,
}


def _record(connection: Connection, scoped: AuthContext, entry, result, reason, target):
    connection.execute(
        text(
            "INSERT INTO mes.pop_import (workspace_id, generation_id, pop_entry_ref, "
            "entry_kind, barcode_value, imported_at, result, reject_reason, target_id) "
            "VALUES (:w, :g, :ref, :kind, :barcode, clock_timestamp(), :result, "
            ":reason, :target)"
        ),
        {
            **_s(scoped),
            "ref": entry["entryNo"],
            "kind": entry["entryKind"],
            "barcode": entry["barcodeValue"] or entry["lotNo"] or "",
            "result": result,
            "reason": reason,
            "target": target,
        },
    )


def _import(connection: Connection, scoped: AuthContext) -> dict[str, int]:
    entries = pop.confirmed_entries(connection, scoped, "MES")
    counts = {"applied": 0, "rejected": 0, "skipped": 0}
    if not entries:
        return counts
    done = set(
        connection.execute(
            text(f"SELECT pop_entry_ref FROM mes.pop_import WHERE {_S}"), _s(scoped)
        ).scalars()
    )
    # 취소를 거부하는 기준은 "가져갔는가"가 아니라 **"반영됐는가"**다. 거부된 입력은 되돌릴
    # 것이 없으므로 그 취소는 받아 준다 — 아니면 현장이 고칠 길이 막힌다.
    applied = set(
        connection.execute(
            text(
                f"SELECT pop_entry_ref FROM mes.pop_import WHERE {_S} "
                "AND result='APPLIED'"
            ),
            _s(scoped),
        ).scalars()
    )
    # 취소된 입력은 **반영하지 않고 건너뛴다**(아직 안 가져갔을 때). 취소 자체도 반영이 아니다.
    cancelled = {
        entry["cancelsEntryNo"]
        for entry in entries
        if entry["entryKind"] == "CANCEL" and entry["cancelsEntryNo"]
    }
    for entry in entries:
        if entry["entryNo"] in done:
            counts["skipped"] += 1
            continue
        result, reason, target = "APPLIED", None, None
        try:
            if entry["entryKind"] == "CANCEL":
                origin = entry["cancelsEntryNo"]
                raise _reject(
                    "이미 반영된 입력입니다 — MES에서 정정하세요."
                    if origin in applied
                    else "취소 처리했습니다. 원 입력은 반영하지 않습니다."
                )
            if entry["entryNo"] in cancelled:
                raise _reject("현장에서 취소한 입력입니다.")
            with connection.begin_nested():
                target = APPLY[entry["entryKind"]](connection, scoped, entry)
        except ApiError as error:
            result, reason, target = "REJECTED", _reason(error), None
        except DBAPIError:
            # 제약에 걸린 것도 거부다. 현장에 SQL을 보여 주지 않는다.
            result, reason, target = (
                "REJECTED",
                (
                    "MES 규칙에 맞지 않아 저장하지 못했습니다"
                    "(이미 있는 기록이거나 값이 범위를 벗어났습니다)."
                ),
                None,
            )
        _record(connection, scoped, entry, result, reason, target)
        done.add(entry["entryNo"])
        if result == "APPLIED":
            applied.add(entry["entryNo"])
        counts["applied" if result == "APPLIED" else "rejected"] += 1
    return counts


def run_import(context: AuthContext, key: str) -> dict[str, int]:
    """POP 미반영 입력을 한 번 가져온다(M-23 '가져오기'). 몇 건을 어떻게 했는지 돌려준다."""

    def run(connection: Connection, scoped: AuthContext):
        counts = _import(connection, scoped)
        return counts, "pop_import", 0

    return action(MODULE, context, "mes.pop_import.run", key, {"at": key}, run)


def list_imports(context: AuthContext) -> list[dict[str, Any]]:
    """M-23 가져오기 현황. 거부 사유가 이 화면의 본문이다."""
    with _read() as connection:
        scoped = read_scope(connection, context, MODULE)
        return [
            {
                "id": r["id"],
                "popEntryRef": r["pop_entry_ref"],
                "entryKind": r["entry_kind"],
                "barcodeValue": r["barcode_value"],
                "importedAt": r["imported_at"].isoformat(),
                "result": r["result"],
                "rejectReason": r["reject_reason"],
                "targetId": r["target_id"],
            }
            for r in connection.execute(
                text(
                    "SELECT id, pop_entry_ref, entry_kind, barcode_value, imported_at, "
                    f"result, reject_reason, target_id FROM mes.pop_import WHERE {_S} "
                    "ORDER BY imported_at DESC, id DESC LIMIT 200"
                ),
                _s(scoped),
            ).mappings()
        ]
