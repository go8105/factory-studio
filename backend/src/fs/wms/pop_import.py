"""POP 확정 입력 가져오기 (DSN-22 Q1 · WMS Q1, 화면 W-16).

MES 쪽(`fs.mes.pop_import`)과 규칙은 같다 — 자기 API가 불릴 때 미반영 입력을 읽어 **자기
규칙으로 다시 검증**하고, 통과하면 WMS 행을 만들고 아니면 사유와 함께 거부한다. 화면이 쓰는
`apply_*`를 그대로 불러 규칙을 두 번 적지 않는다.

**창고는 생산과 다른 점이 하나 있다.** 생산은 LOT 하나가 곧 한 동작이지만, 창고에서 할 일은
사무실이 미리 낸 지시(검수·피킹·불출)에 **여러 줄**로 적혀 있고 WMS는 그 지시를 통째로
확정한다. 그래서 스캔 한 번은 **지시의 한 줄을 채우고**, 그 지시의 줄이 다 차면 그때 확정
함수를 부른다. 현장에는 줄을 채운 것도 '반영됨'이다 — 찍은 것이 WMS에 남았기 때문이다.
적치·실사·이동은 줄이 하나라 바로 확정한다.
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
from fs.pop import interface as pop
from fs.wms import counts, issues, picks, receiving
from fs.wms import service as base
from fs.wms.service import MODULE, _read

_S = base._S


def _of(alias: str) -> str:
    """조인 질의의 범위 조건. `{_S}`를 그대로 쓰면 generation_id가 모호해진다."""
    return f"{alias}.workspace_id=:w AND {alias}.generation_id=:g"


def _s(scoped: AuthContext) -> dict[str, int]:
    return {"w": scoped.workspace_id, "g": scoped.generation_id}


def _reject(message: str) -> ApiError:
    return ApiError(409, "PRECONDITION_NOT_MET", message)


def _reason(error: ApiError) -> str:
    """거부 사유는 **현장이 읽을 한 줄**이다. 칸별 오류면 그 문장을 그대로 쓴다."""
    fields = error.details.get("fields") or {}
    return ("; ".join(str(v) for v in fields.values()) or error.message)[:300]


def _one(connection: Connection, scoped: AuthContext, sql: str, **params):
    return connection.execute(text(sql), {**_s(scoped), **params}).mappings().first()


def _qty(entry, name: str = "qty") -> Decimal:
    value = entry.get(name)
    if value is None:
        raise _reject("수량이 없습니다.")
    return Decimal(str(value))


def _location_id(connection: Connection, scoped: AuthContext, code, what: str) -> int:
    found = connection.execute(
        text(f"SELECT id FROM wms.storage_location WHERE {_S} AND code=:code"),
        {**_s(scoped), "code": code},
    ).scalar_one_or_none()
    if found is None:
        raise _reject(f"{what} {code}을(를) 찾을 수 없습니다.")
    return found


def _lot(connection: Connection, scoped: AuthContext, lot_no):
    found = _one(
        connection,
        scoped,
        f"SELECT id, item_id FROM wms.lot WHERE {_S} AND lot_no=:code",
        code=lot_no,
    )
    if found is None:
        raise _reject(f"LOT {lot_no}을(를) 찾을 수 없습니다.")
    return found


def _doc(connection: Connection, scoped: AuthContext, sql: str, entry, what: str):
    found = _one(connection, scoped, sql, no=entry["docNo"])
    if found is None:
        raise _reject(f"{what} {entry['docNo']}을(를) 찾을 수 없거나 이미 끝났습니다.")
    return found


def _remaining(
    connection: Connection, scoped: AuthContext, table: str, column: str, key: str, id
) -> int:
    return connection.execute(
        text(
            f"SELECT count(*) FROM {table} WHERE {_S} AND {key}=:id AND {column} IS NULL"
        ),
        {**_s(scoped), "id": id},
    ).scalar_one()


# ---- 입고 검수 (T-10 → W-08) ----


def _receive(connection: Connection, scoped: AuthContext, entry) -> int:
    notice = _doc(
        connection,
        scoped,
        f"SELECT id, version FROM wms.inbound_notice WHERE {_S} "
        "AND notice_no=:no AND status='ARRIVED'",
        entry,
        "입고 예정",
    )
    # 품목만으로 줄을 고른다 — 현장은 품목 바코드를 찍지 예정 줄 번호를 찍지 않는다.
    # 같은 품목이 LOT만 달리해 두 줄이면 **앞 줄부터** 채운다. 줄별로 가리려면 LOT 라벨이
    # 있어야 하는데, 입고 검수 시점에는 아직 LOT이 붙기 전이다.
    line = _one(
        connection,
        scoped,
        "SELECT l.id, l.expected_qty, l.quarantine_location_id "
        "FROM wms.inbound_notice_line l "
        f"JOIN wms.item i ON {_of('i')} AND i.id=l.item_id "
        f"WHERE {_of('l')} AND l.notice_id=:notice AND i.item_code=:code "
        "AND l.accepted_qty IS NULL ORDER BY l.line_no LIMIT 1",
        notice=notice["id"],
        code=entry["itemCode"],
    )
    if line is None:
        raise _reject(
            f"{entry['docNo']}에 아직 검수하지 않은 {entry['itemCode']} 줄이 없습니다."
        )
    accepted = _qty(entry)
    expected = Decimal(str(line["expected_qty"]))
    if accepted > expected:
        raise _reject(f"예정 수량({expected:.3f})보다 많이 받을 수 없습니다.")
    # 부족분에는 사유가 있어야 한다(DB CHECK). 제약이 터지기 전에 **현장 말로** 막는다.
    if accepted < expected and not (entry.get("note") or "").strip():
        raise _reject("예정보다 적게 받았습니다. 부족 사유를 함께 고르세요.")
    connection.execute(
        text(
            "UPDATE wms.inbound_notice_line SET accepted_qty=:a, quarantined_qty=0, "
            f"shortage_qty=:s, reason=:reason WHERE {_S} AND id=:id"
        ),
        {
            **_s(scoped),
            "a": accepted,
            "s": expected - accepted,
            "reason": entry.get("note"),
            "id": line["id"],
        },
    )
    if _remaining(
        connection,
        scoped,
        "wms.inbound_notice_line",
        "accepted_qty",
        "notice_id",
        notice["id"],
    ):
        return notice["id"]
    lines = connection.execute(
        text(
            "SELECT id, accepted_qty, quarantined_qty, shortage_qty, reason "
            f"FROM wms.inbound_notice_line WHERE {_S} AND notice_id=:id"
        ),
        {**_s(scoped), "id": notice["id"]},
    ).mappings()
    receiving.apply_inspect(
        connection,
        scoped,
        notice["id"],
        {
            "expected_version": notice["version"],
            "lines": [
                {
                    "line_id": r["id"],
                    "accepted_qty": str(r["accepted_qty"]),
                    "quarantined_qty": str(r["quarantined_qty"]),
                    "shortage_qty": str(r["shortage_qty"]),
                    "reason": r["reason"],
                }
                for r in lines
            ],
        },
    )
    return notice["id"]


# ---- 적치 (T-11 → W-11) ----


def _putaway(connection: Connection, scoped: AuthContext, entry) -> int:
    task = _one(
        connection,
        scoped,
        f"SELECT id FROM wms.putaway_task WHERE {_S} AND status='OPEN' AND lot_no=:lot "
        "AND (CAST(:no AS text) IS NULL OR task_no=:no) ORDER BY id LIMIT 1",
        lot=entry["lotNo"],
        no=entry.get("docNo"),
    )
    if task is None:
        raise _reject(f"LOT {entry['lotNo']}의 열린 적치 작업이 없습니다.")
    receiving.apply_putaway(
        connection,
        scoped,
        task["id"],
        _location_id(connection, scoped, entry["toLocationCode"], "보관 위치"),
    )
    return task["id"]


# ---- 피킹 (T-12 → W-12) ----


def _pick(connection: Connection, scoped: AuthContext, entry) -> int:
    order = _doc(
        connection,
        scoped,
        f"SELECT id FROM wms.pick_order WHERE {_S} AND pick_no=:no AND status='OPEN'",
        entry,
        "피킹 지시",
    )
    line = _one(
        connection,
        scoped,
        f"SELECT id, qty FROM wms.pick_line WHERE {_S} AND pick_order_id=:o "
        "AND lot_no=:lot AND picked_qty IS NULL ORDER BY sequence_no, line_no LIMIT 1",
        o=order["id"],
        lot=entry["lotNo"],
    )
    if line is None:
        raise _reject(
            f"{entry['docNo']}에 아직 피킹하지 않은 LOT {entry['lotNo']} 줄이 없습니다."
        )
    picked = _qty(entry)
    ordered = Decimal(str(line["qty"]))
    if picked > ordered:
        raise _reject(f"지시 수량({ordered:.3f})보다 많이 피킹할 수 없습니다.")
    connection.execute(
        text(f"UPDATE wms.pick_line SET picked_qty=:q WHERE {_S} AND id=:id"),
        {**_s(scoped), "q": picked, "id": line["id"]},
    )
    if _remaining(
        connection, scoped, "wms.pick_line", "picked_qty", "pick_order_id", order["id"]
    ):
        return order["id"]
    rows = connection.execute(
        text(
            f"SELECT id, picked_qty FROM wms.pick_line WHERE {_S} AND pick_order_id=:o"
        ),
        {**_s(scoped), "o": order["id"]},
    ).mappings()
    picks.apply_pick(
        connection,
        scoped,
        order["id"],
        {
            "to_location_id": _location_id(
                connection, scoped, entry["toLocationCode"], "출고 위치"
            ),
            "lines": [
                {"line_id": r["id"], "picked_qty": str(r["picked_qty"])} for r in rows
            ],
        },
    )
    return order["id"]


# ---- 생산 불출 (T-13 → W-13) ----


def _issue(connection: Connection, scoped: AuthContext, entry) -> int:
    request = _doc(
        connection,
        scoped,
        f"SELECT id FROM wms.issue_request WHERE {_S} AND request_no=:no AND status='OPEN'",
        entry,
        "생산 불출 요청",
    )
    lot = _lot(connection, scoped, entry["lotNo"])
    line = _one(
        connection,
        scoped,
        f"SELECT id, qty FROM wms.issue_request_line WHERE {_S} "
        "AND issue_request_id=:r AND item_id=:item AND issued_qty IS NULL "
        "ORDER BY line_no LIMIT 1",
        r=request["id"],
        item=lot["item_id"],
    )
    if line is None:
        raise _reject(f"{entry['docNo']}에 아직 불출하지 않은 이 자재의 줄이 없습니다.")
    issued = _qty(entry)
    ordered = Decimal(str(line["qty"]))
    if issued > ordered:
        raise _reject(f"요청 수량({ordered:.3f})보다 많이 불출할 수 없습니다.")
    connection.execute(
        text(f"UPDATE wms.issue_request_line SET issued_qty=:q WHERE {_S} AND id=:id"),
        {**_s(scoped), "q": issued, "id": line["id"]},
    )
    if _remaining(
        connection,
        scoped,
        "wms.issue_request_line",
        "issued_qty",
        "issue_request_id",
        request["id"],
    ):
        return request["id"]
    rows = connection.execute(
        text(
            f"SELECT id, issued_qty FROM wms.issue_request_line WHERE {_S} "
            "AND issue_request_id=:r"
        ),
        {**_s(scoped), "r": request["id"]},
    ).mappings()
    issues.apply_issue(
        connection,
        scoped,
        request["id"],
        {
            "lines": [
                {"line_id": r["id"], "issued_qty": str(r["issued_qty"])} for r in rows
            ]
        },
    )
    return request["id"]


# ---- 실사 (T-14 → W-14) ----


def _count(connection: Connection, scoped: AuthContext, entry) -> int:
    order = _doc(
        connection,
        scoped,
        f"SELECT id FROM wms.count_order WHERE {_S} AND count_no=:no "
        "AND status IN ('OPEN', 'COUNTED')",
        entry,
        "재고 실사",
    )
    if not entry["lines"]:
        raise _reject("센 수량이 없습니다.")
    lines = []
    for line in entry["lines"]:
        # 명세의 code는 실사 줄 번호다. 글자가 섞이면 **그 입력만** 거부한다 —
        # 여기서 ValueError가 나면 가져오기 전체가 500으로 멈춘다.
        if not line["code"].isdigit():
            raise _reject("실사 명세가 올바르지 않습니다.")
        lines.append(
            {"line_id": int(line["code"]), "counted_qty": line["value"] or "0"}
        )
    counts.apply_count(connection, scoped, order["id"], {"lines": lines})
    return order["id"]


# ---- 위치 이동 (T-15 → W-04) ----


def _move(connection: Connection, scoped: AuthContext, entry) -> int:
    lot = _lot(connection, scoped, entry["lotNo"])
    moves = base._manual_moves(
        connection,
        scoped,
        "TRANSFER",
        [
            {
                "item_id": lot["item_id"],
                "lot_no": entry["lotNo"],
                "qty": str(_qty(entry)),
                "from_location_id": _location_id(
                    connection, scoped, entry["locationCode"], "출발 위치"
                ),
                "to_location_id": _location_id(
                    connection, scoped, entry["toLocationCode"], "도착 위치"
                ),
            }
        ],
    )
    now = receiving._now(connection)
    return base._insert_document(
        connection,
        scoped,
        {
            "document_type": "TRANSFER",
            "status": "posted",
            "source_key": None,
            "source_ref": entry["entryNo"],
            "document_on": now.astimezone(base.SEOUL).date(),
            "posted_at": now,
        },
        moves,
        now.isoformat(),
    )


APPLY = {
    "RECEIVE": _receive,
    "PUTAWAY": _putaway,
    "PICK": _pick,
    "ISSUE": _issue,
    "COUNT": _count,
    "MOVE": _move,
}


def _record(connection: Connection, scoped: AuthContext, entry, result, reason, target):
    connection.execute(
        text(
            "INSERT INTO wms.pop_import (workspace_id, generation_id, pop_entry_ref, "
            "entry_kind, barcode_value, imported_at, result, reject_reason, target_id) "
            "VALUES (:w, :g, :ref, :kind, :barcode, clock_timestamp(), :result, "
            ":reason, :target)"
        ),
        {
            **_s(scoped),
            "ref": entry["entryNo"],
            "kind": entry["entryKind"],
            "barcode": entry["lotNo"]
            or entry["itemCode"]
            or entry["locationCode"]
            or entry["barcodeValue"]
            or "",
            "result": result,
            "reason": reason,
            "target": target,
        },
    )


def _import(connection: Connection, scoped: AuthContext) -> dict[str, int]:
    entries = pop.confirmed_entries(connection, scoped, "WMS")
    counted = {"applied": 0, "rejected": 0, "skipped": 0}
    if not entries:
        return counted
    done = set(
        connection.execute(
            text(f"SELECT pop_entry_ref FROM wms.pop_import WHERE {_S}"), _s(scoped)
        ).scalars()
    )
    # 취소를 거부하는 기준은 "가져갔는가"가 아니라 **"반영됐는가"**다. 거부된 입력은 되돌릴
    # 것이 없으므로 그 취소는 받아 준다 — 아니면 현장이 고칠 길이 막힌다.
    applied = set(
        connection.execute(
            text(
                f"SELECT pop_entry_ref FROM wms.pop_import WHERE {_S} "
                "AND result='APPLIED'"
            ),
            _s(scoped),
        ).scalars()
    )
    cancelled = {
        entry["cancelsEntryNo"]
        for entry in entries
        if entry["entryKind"] == "CANCEL" and entry["cancelsEntryNo"]
    }
    for entry in entries:
        if entry["entryNo"] in done:
            counted["skipped"] += 1
            continue
        result, reason, target = "APPLIED", None, None
        try:
            if entry["entryKind"] == "CANCEL":
                origin = entry["cancelsEntryNo"]
                raise _reject(
                    "이미 반영된 입력입니다 — WMS에서 정정하세요."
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
                    "WMS 규칙에 맞지 않아 저장하지 못했습니다"
                    "(이미 있는 기록이거나 값이 범위를 벗어났습니다)."
                ),
                None,
            )
        _record(connection, scoped, entry, result, reason, target)
        done.add(entry["entryNo"])
        if result == "APPLIED":
            applied.add(entry["entryNo"])
        counted["applied" if result == "APPLIED" else "rejected"] += 1
    return counted


def run_import(context: AuthContext, key: str) -> dict[str, int]:
    """POP 미반영 입력을 한 번 가져온다(W-16 '가져오기'). 몇 건을 어떻게 했는지 돌려준다."""

    def run(connection: Connection, scoped: AuthContext):
        return _import(connection, scoped), "pop_import", 0

    return action(MODULE, context, "wms.pop_import.run", key, {"at": key}, run)


def list_imports(context: AuthContext) -> list[dict[str, Any]]:
    """W-16 가져오기 현황. 거부 사유가 이 화면의 본문이다."""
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
                    f"result, reject_reason, target_id FROM wms.pop_import WHERE {_S} "
                    "ORDER BY imported_at DESC, id DESC LIMIT 200"
                ),
                _s(scoped),
            ).mappings()
        ]
