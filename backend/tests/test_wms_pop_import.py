"""POP-1e: 창고 스캔과 WMS 가져오기 — DSN-22 F21~F26·Q1 (화면 T-10~T-15·W-16).

현장이 찍은 것은 POP 원장에 쌓이고, **재고가 움직이는 것은 WMS가 가져갈 때**다. 여기서 보는
것은 그 고리다: 지시의 줄을 채우고 다 차면 확정되는지, WMS 규칙(예정 수량·실사 잠금)이
현장 입력에도 그대로 걸리는지, 같은 입력을 두 번 반영하지 않는지.
"""

from decimal import Decimal
from uuid import uuid4

import pytest
from test_wms import W, _call, _ok
from test_wms_issues import _line_location, _lot_item
from test_wms_picks import _create_lot
from test_wms_reservations import post, receiving_env, reserve

__all__ = ["receiving_env"]

# POP 시드(단말·작업자·호출)는 쓰지 않는다 — 이 검사가 같은 코드를 직접 깐다.
EMPTY_MODULES = ("pop",)

POP = "/api/v1/pop"


def _pop(env, method, path, body=None):
    return env[0].request(
        method,
        f"{POP}{path}",
        json=body,
        headers={"X-CSRF-Token": env[1]["csrfToken"], "Idempotency-Key": uuid4().hex},
    )


@pytest.fixture
def floor(receiving_env):
    """창고 단말 하나에 작업자가 서 있는 상태. 창고 스캔은 여기서 시작한다."""
    env = receiving_env
    assert (
        _pop(
            env,
            "POST",
            "/terminals",
            {
                "code": "T-WH1",
                "name": "창고 핸디",
                "kind": "HANDY",
                "mode": "WAREHOUSE",
                "locationCode": "R-A01",
            },
        ).status_code
        == 201
    )
    assert (
        _pop(
            env,
            "POST",
            "/operators",
            {"code": "OP-2001", "name": "창고 가", "role": "WAREHOUSE"},
        ).status_code
        == 201
    )
    assert (
        _pop(
            env,
            "POST",
            "/sessions",
            {"terminalCode": "T-WH1", "operatorCode": "OP-2001"},
        ).status_code
        == 201
    )
    return env


def _scan(env, barcode, kinds):
    answer = _pop(
        env,
        "POST",
        "/scans",
        {"terminalCode": "T-WH1", "barcode": barcode, "entryKinds": kinds},
    )
    assert answer.status_code == 201, answer.text
    return answer.json()["data"]


def _confirm(env, kind, **values):
    answer = _pop(
        env, "POST", "/entries", {"terminalCode": "T-WH1", "entryKind": kind, **values}
    )
    assert answer.status_code == 201, answer.text
    return answer.json()["data"]


def _import(env):
    return _ok(_call(env[0], env[1], "POST", "/pop-imports", {}))


def _results(env) -> dict[str, dict]:
    return {r["popEntryRef"]: r for r in _ok(env[0].get(W + "/pop-imports"))}


def _notice(env, lines, **overrides):
    body = {
        "businessKey": uuid4().hex,
        "warehouseId": env[3]["warehouse"],
        "expectedOn": "2026-09-24",
        "lines": lines,
    }
    body.update(overrides)
    notice = _ok(_call(env[0], env[1], "POST", "/inbound-notices", body), 201)
    _ok(
        _call(
            env[0],
            env[1],
            "POST",
            f"/inbound-notices/{notice['id']}/arrive",
            {"expectedVersion": notice["version"]},
        )
    )
    return notice


def _line(env, item="RM-PBT", qty="100", lot=None):
    line = {
        "itemId": env[3][item],
        "expectedQty": qty,
        "normalLocationId": env[3]["R-A01"],
    }
    if lot:
        line["lotNo"] = lot
    return line


def _on_hand(env, location_id, item_code) -> Decimal:
    rows = _ok(env[0].get(W + "/stock"))
    rows = rows["rows"] if isinstance(rows, dict) else rows
    return sum(
        (
            Decimal(r["onHand"])
            for r in rows
            if r["locationId"] == location_id and r["itemCode"] == item_code
        ),
        Decimal(0),
    )


def test_a_scan_says_which_notice_the_item_belongs_to(floor):
    """현장이 예정 번호를 외우지 않는다 — 찍으면 열린 지시가 따라온다."""
    env = floor
    notice = _notice(env, [_line(env)])
    found = _scan(env, "RM-PBT", ["RECEIVE"])
    assert found["result"] == "OK" and found["targetKind"] == "ITEM"
    tasks = found["plan"]["tasks"]
    assert [(t["entryKind"], t["docNo"], t["qty"]) for t in tasks] == [
        ("RECEIVE", notice["noticeNo"], "100.000")
    ]


def test_b_receive_fills_a_line_and_the_last_one_confirms(floor):
    """WMS는 예정 한 건을 통째로 확정한다. 줄을 하나씩 채우고 다 차면 검수가 끝난다."""
    env = floor
    notice = _notice(env, [_line(env), _line(env, item="RM-PIN", qty="40")])
    _scan(env, "RM-PBT", ["RECEIVE"])
    first = _confirm(
        env, "RECEIVE", itemCode="RM-PBT", docNo=notice["noticeNo"], qty="100"
    )
    assert _import(env)["applied"] == 1
    assert _ok(env[0].get(f"{W}/inbound-notices/{notice['id']}"))["status"] == "ARRIVED"

    _scan(env, "RM-PIN", ["RECEIVE"])
    second = _confirm(
        env, "RECEIVE", itemCode="RM-PIN", docNo=notice["noticeNo"], qty="40"
    )
    assert _import(env)["applied"] == 1
    done = _ok(env[0].get(f"{W}/inbound-notices/{notice['id']}"))
    assert done["status"] == "INSPECTED"
    assert _on_hand(env, env[3]["R-A01"], "RM-PBT") == Decimal(100)
    results = _results(env)
    assert {
        results[first["entryNo"]]["result"],
        results[second["entryNo"]]["result"],
    } == {"APPLIED"}


def test_c_more_than_expected_is_rejected_in_wms_words(floor):
    """현장 입력이라고 느슨하게 받지 않는다. 거부 사유는 현장이 읽을 한 줄이다."""
    env = floor
    notice = _notice(env, [_line(env, qty="10")])
    _scan(env, "RM-PBT", ["RECEIVE"])
    entry = _confirm(
        env, "RECEIVE", itemCode="RM-PBT", docNo=notice["noticeNo"], qty="11"
    )
    assert _import(env)["rejected"] == 1
    done = _results(env)[entry["entryNo"]]
    assert done["result"] == "REJECTED"
    assert "예정 수량" in done["rejectReason"]
    assert "Violation" not in done["rejectReason"]


def test_c2_short_receipt_needs_a_reason(floor):
    """적게 받으면 WMS가 사유를 요구한다. 현장은 고른 사유 하나를 메모로 보낸다."""
    env = floor
    first = _notice(env, [_line(env, qty="10")])
    _scan(env, "RM-PBT", ["RECEIVE"])
    bare = _confirm(env, "RECEIVE", itemCode="RM-PBT", docNo=first["noticeNo"], qty="7")
    assert _import(env)["rejected"] == 1
    assert "사유" in _results(env)[bare["entryNo"]]["rejectReason"]

    second = _notice(env, [_line(env, qty="10")])
    _scan(env, "RM-PBT", ["RECEIVE"])
    told = _confirm(
        env,
        "RECEIVE",
        itemCode="RM-PBT",
        docNo=second["noticeNo"],
        qty="7",
        note="미입고",
    )
    assert _import(env)["applied"] == 1
    assert _results(env)[told["entryNo"]]["result"] == "APPLIED"
    done = _ok(env[0].get(f"{W}/inbound-notices/{second['id']}"))
    assert done["status"] == "INSPECTED"
    assert [
        (line["acceptedQty"], line["shortageQty"], line["reason"])
        for line in done["lines"]
    ] == [("7.000", "3.000", "미입고")]


def test_d_putaway_moves_the_stock_to_where_it_was_scanned(floor):
    """검수가 낸 적치 작업을 현장이 끝낸다. 재고는 찍은 위치로 간다."""
    env = floor
    _lot_item(env, "RAW-PUT")
    notice = _notice(env, [_line(env, item="RAW-PUT", qty="20", lot="LOT-PUT")])
    _scan(env, "RAW-PUT", ["RECEIVE"])
    _confirm(env, "RECEIVE", itemCode="RAW-PUT", docNo=notice["noticeNo"], qty="20")
    assert _import(env)["applied"] == 1
    tasks = _ok(env[0].get(W + "/putaway-tasks"))
    tasks = tasks["rows"] if isinstance(tasks, dict) else tasks
    assert [(t["status"], t["lotNo"]) for t in tasks] == [("OPEN", "LOT-PUT")]

    _scan(env, "LOT-PUT", ["PUTAWAY"])
    entry = _confirm(env, "PUTAWAY", lotNo="LOT-PUT", toLocationCode="R-A02")
    assert _import(env)["applied"] == 1
    assert _results(env)[entry["entryNo"]]["result"] == "APPLIED"
    assert _on_hand(env, env[3]["R-A02"], "RAW-PUT") == Decimal(20)


def test_e_move_posts_a_transfer(floor):
    """지시 없이 하는 이동. 출발·도착을 찍으면 전표 한 장이 생긴다."""
    env = floor
    _lot_item(env, "RAW-MOVE")
    _create_lot(env, "LOT-MOVE", item="RAW-MOVE")
    post(env, "30", item="RAW-MOVE", lot="LOT-MOVE", loc=env[3]["R-A01"])
    _scan(env, "LOT-MOVE", ["MOVE"])
    entry = _confirm(
        env,
        "MOVE",
        lotNo="LOT-MOVE",
        locationCode="R-A01",
        toLocationCode="R-A02",
        qty="12",
    )
    assert _import(env)["applied"] == 1
    assert _results(env)[entry["entryNo"]]["result"] == "APPLIED"
    assert _on_hand(env, env[3]["R-A01"], "RAW-MOVE") == Decimal(18)
    assert _on_hand(env, env[3]["R-A02"], "RAW-MOVE") == Decimal(12)


def test_f_count_takes_what_the_floor_counted_without_showing_the_book(floor):
    """장부 수량을 보여 주면 베끼기가 된다. 스캔은 셀 줄만 주고 수량은 현장이 넣는다."""
    env = floor
    post(env, "25", item="RM-PBT", loc=env[3]["R-A01"])
    order = _ok(
        _call(
            env[0],
            env[1],
            "POST",
            "/count-orders",
            {"warehouseId": env[3]["warehouse"], "kind": "FULL"},
        ),
        201,
    )
    found = _scan(env, "R-A01", ["COUNT"])
    tasks = found["plan"]["tasks"]
    assert tasks and all(t["qty"] is None for t in tasks)
    entry = _confirm(
        env,
        "COUNT",
        locationCode="R-A01",
        docNo=order["countNo"],
        lines=[{"code": str(t["lineId"]), "value": "24"} for t in tasks],
    )
    assert _import(env)["applied"] == 1
    assert _results(env)[entry["entryNo"]]["result"] == "APPLIED"
    counted = _ok(env[0].get(f"{W}/count-orders/{order['id']}"))
    assert {line["countedQty"] for line in counted["lines"]} == {"24.000"}


def test_g_a_locked_location_rejects_a_move(floor):
    """실사 중인 위치는 움직일 수 없다 — WMS 규칙이 현장 입력에도 그대로 걸린다."""
    env = floor
    _lot_item(env, "RAW-LOCK")
    _create_lot(env, "LOT-LOCK", item="RAW-LOCK")
    post(env, "10", item="RAW-LOCK", lot="LOT-LOCK", loc=env[3]["R-A01"])
    _ok(
        _call(
            env[0],
            env[1],
            "POST",
            "/count-orders",
            {"warehouseId": env[3]["warehouse"], "kind": "FULL"},
        ),
        201,
    )
    _scan(env, "LOT-LOCK", ["MOVE"])
    entry = _confirm(
        env,
        "MOVE",
        lotNo="LOT-LOCK",
        locationCode="R-A01",
        toLocationCode="R-A02",
        qty="3",
    )
    assert _import(env)["rejected"] == 1
    assert "실사" in _results(env)[entry["entryNo"]]["rejectReason"]


def test_h_issue_fills_the_request_line_then_confirms(floor):
    """불출 LOT은 WMS가 선입선출로 고른다. 찍은 LOT은 그 자재가 맞는지 보는 데 쓴다."""
    env = floor
    line_location = _line_location(env)
    _lot_item(env, "RAW-ISSUE")
    _create_lot(env, "LOT-ISSUE", item="RAW-ISSUE", expiry_date="2099-01-01")
    post(env, "50", item="RAW-ISSUE", lot="LOT-ISSUE", loc=env[3]["R-A01"])
    request = _ok(
        _call(
            env[0],
            env[1],
            "POST",
            "/issue-requests",
            {
                "lineLocationId": line_location,
                "lines": [{"itemId": env[3]["RAW-ISSUE"], "qty": "20"}],
            },
        ),
        201,
    )
    found = _scan(env, "LOT-ISSUE", ["ISSUE"])
    assert [t["docNo"] for t in found["plan"]["tasks"]] == [request["requestNo"]]
    entry = _confirm(
        env, "ISSUE", lotNo="LOT-ISSUE", docNo=request["requestNo"], qty="20"
    )
    assert _import(env)["applied"] == 1
    assert _results(env)[entry["entryNo"]]["result"] == "APPLIED"
    assert _on_hand(env, line_location, "RAW-ISSUE") == Decimal(20)


def test_i_pick_fills_the_order_line_then_confirms(floor):
    """피킹도 지시 한 건을 통째로 확정한다. 줄이 다 차면 재고가 출고 위치로 간다."""
    env = floor
    loc = env[3]["F-A01"]
    _create_lot(env, "LOT-PICK", received_on="2026-09-01", expiry_date="2099-12-01")
    post(env, "50", item="FG-C100", lot="LOT-PICK", loc=loc)
    reservation = _ok(
        reserve(env, qty="15", item="FG-C100", location=loc, lot="LOT-PICK"), 201
    )
    order = _ok(
        _call(
            env[0],
            env[1],
            "POST",
            "/pick-orders",
            {"reservationId": reservation["id"]},
        ),
        201,
    )
    fg = next(x for x in _ok(env[0].get(W + "/warehouses")) if x["code"] == "WH-FG")
    shipping = _ok(
        _call(
            env[0],
            env[1],
            "POST",
            f"/warehouses/{fg['id']}/locations",
            {"code": "F-SHIP", "name": "출고", "locationType": "SHIPPING"},
        ),
        201,
    )["id"]
    found = _scan(env, "LOT-PICK", ["PICK"])
    assert [t["docNo"] for t in found["plan"]["tasks"]] == [order["pickNo"]]
    entry = _confirm(
        env,
        "PICK",
        lotNo="LOT-PICK",
        docNo=order["pickNo"],
        qty="15",
        toLocationCode="F-SHIP",
    )
    assert _import(env)["applied"] == 1
    assert _results(env)[entry["entryNo"]]["result"] == "APPLIED"
    assert _on_hand(env, shipping, "FG-C100") == Decimal(15)


def test_j_the_same_entry_is_never_imported_twice(floor):
    """입력 번호가 멱등 키다. 두 번째 가져오기는 건너뛴다."""
    env = floor
    notice = _notice(env, [_line(env, qty="5")])
    _scan(env, "RM-PBT", ["RECEIVE"])
    _confirm(env, "RECEIVE", itemCode="RM-PBT", docNo=notice["noticeNo"], qty="5")
    assert _import(env) == {"applied": 1, "rejected": 0, "skipped": 0}
    assert _import(env) == {"applied": 0, "rejected": 0, "skipped": 1}
