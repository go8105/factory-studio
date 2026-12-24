"""POP-1d: MES가 POP 확정 입력을 가져온다 — DSN-22 Q1 (화면 M-23).

여기서 보는 것은 **들어오는 길이 하나**라는 것이다. 현장 단말로 넣든 MES 화면으로 넣든 같은
규칙을 지나고, 맞지 않으면 사유와 함께 거부되며, 같은 입력 번호는 두 번 반영되지 않는다.
"""

from uuid import uuid4

import pytest

# POP 시드(단말·작업자·호출)는 쓰지 않는다 — 이 검사가 같은 코드를 직접 깐다.
EMPTY_MODULES = ("pop",)

POP = "/api/v1/pop"
MES = "/api/v1/mes"


def _headers(data):
    return {"X-CSRF-Token": data["csrfToken"], "Idempotency-Key": uuid4().hex}


def _post(client, data, path, body=None):
    return client.post(path, json=body, headers=_headers(data))


@pytest.fixture
def standing(guest_space):
    client, created = guest_space[0], guest_space[1]
    _post(
        client,
        created,
        f"{POP}/terminals",
        {
            "code": "T-INJ1",
            "name": "사출 키오스크",
            "kind": "KIOSK",
            "mode": "PRODUCTION",
            "locationCode": "INJ",
        },
    )
    _post(
        client,
        created,
        f"{POP}/operators",
        {"code": "OP-1001", "name": "현장 가", "role": "PRODUCTION"},
    )
    _post(
        client,
        created,
        f"{POP}/sessions",
        {"terminalCode": "T-INJ1", "operatorCode": "OP-1001"},
    )
    return client, created


def _lot(client, status):
    lots = client.get(f"{MES}/lots").json()["data"]
    return next(lot["lotNo"] for lot in lots if lot["status"] == status)


def _confirm(client, created, body):
    answer = _post(
        client, created, f"{POP}/entries", {"terminalCode": "T-INJ1", **body}
    )
    assert answer.status_code == 201, answer.text
    return answer.json()["data"]["entryNo"]


def _import(client, created):
    answer = _post(client, created, f"{MES}/pop-imports")
    assert answer.status_code == 200, answer.text
    return answer.json()["data"]


def _rows(client):
    return {
        row["popEntryRef"]: row
        for row in client.get(f"{MES}/pop-imports").json()["data"]
    }


def test_a_arrival_becomes_a_mes_row(standing):
    client, created = standing
    entry = _confirm(
        client, created, {"entryKind": "ARRIVE", "lotNo": _lot(client, "ready")}
    )
    assert _import(client, created)["applied"] == 1
    row = _rows(client)[entry]
    assert row["result"] == "APPLIED"
    assert row["targetId"] is not None


def test_b_the_same_entry_is_never_imported_twice(standing):
    client, created = standing
    _confirm(client, created, {"entryKind": "ARRIVE", "lotNo": _lot(client, "ready")})
    _import(client, created)
    again = _import(client, created)
    assert (again["applied"], again["skipped"]) == (0, 1)


def test_c_mes_rules_still_decide(standing):
    """현장이 보낸 수량이라고 느슨하게 받지 않는다 — 양품 + 불량 = 투입 수량이어야 한다."""
    client, created = standing
    entry = _confirm(
        client,
        created,
        {
            "entryKind": "COMPLETE",
            "lotNo": _lot(client, "in_progress"),
            "goodQty": "1",
            "defectQty": "0",
        },
    )
    assert _import(client, created)["rejected"] == 1
    row = _rows(client)[entry]
    assert row["result"] == "REJECTED"
    assert "투입 수량" in row["rejectReason"]


def test_d_the_floor_sees_the_result(standing):
    """반영 결과는 현장 화면으로 되돌아온다(F43). POP 기록 자체는 바뀌지 않는다."""
    client, created = standing
    entry = _confirm(
        client, created, {"entryKind": "ARRIVE", "lotNo": _lot(client, "ready")}
    )
    _import(client, created)
    rows = client.get(f"{POP}/entries?terminal=T-INJ1").json()["data"]
    mine = next(row for row in rows if row["entryNo"] == entry)
    assert mine["importResult"]["result"] == "APPLIED"


def test_e_downtime_starts_then_ends_on_the_same_row(standing):
    """같은 설비를 두 번 찍으면 시작하고 끝낸다 — 단추를 둘로 나누지 않는다."""
    client, created = standing
    codes = client.get(f"{POP}/lookups?terminal=T-INJ1").json()["data"]
    equipment = codes["equipments"][0]["code"]
    # 시드에 비가동 사유가 없다 — M-16에서 등록하는 것과 같은 길로 하나 만든다.
    made = _post(
        client,
        created,
        f"{MES}/reason-codes",
        {"category": "DOWNTIME", "code": "DT-JAM", "name": "자재 걸림"},
    )
    assert made.status_code == 201, made.text
    reason = "DT-JAM"
    first = _confirm(
        client,
        created,
        {"entryKind": "DOWNTIME", "equipmentCode": equipment, "reasonCode": reason},
    )
    second = _confirm(
        client,
        created,
        {"entryKind": "DOWNTIME", "equipmentCode": equipment, "reasonCode": reason},
    )
    assert _import(client, created)["applied"] == 2
    rows = _rows(client)
    assert rows[first]["targetId"] == rows[second]["targetId"]


def test_f_inspection_values_are_judged_by_mes_limits(standing):
    """현장은 측정값만 보낸다 — 합격·불합격은 MES 기준값으로 다시 계산한다."""
    client, created = standing
    lot = next(
        row for row in client.get(f"{MES}/lots").json()["data"] if row.get("running")
    )
    made = _post(
        client,
        created,
        f"{MES}/inspection-items",
        {
            "processId": lot["running"]["processId"],
            # 순번 1·2는 시드가 쓴다(POP-1g). 비어 있는 번호로 본다.
            "seq": 9,
            "name": "외경",
            "method": "RANGE",
            "lowerLimit": "9.9",
            "upperLimit": "10.1",
            "unit": "mm",
        },
    )
    assert made.status_code == 201, made.text
    entry = _confirm(
        client,
        created,
        {
            "entryKind": "INSPECT",
            "lotNo": lot["lotNo"],
            "reasonCode": "FIRST",
            "lines": [{"code": "9", "value": "10.4"}],
        },
    )
    assert _import(client, created)["applied"] == 1
    row = _rows(client)[entry]
    assert (row["result"], row["targetId"] is not None) == ("APPLIED", True)


def test_g_an_unknown_material_lot_is_named_in_the_reason(standing):
    """거부 사유는 현장이 읽을 한 줄이어야 한다 — DB 예외 이름을 흘리지 않는다."""
    client, created = standing
    lot = next(
        row for row in client.get(f"{MES}/lots").json()["data"] if row.get("running")
    )
    entry = _confirm(
        client,
        created,
        {
            "entryKind": "ISSUE",
            "lotNo": lot["lotNo"],
            "barcodeValue": "NO-SUCH-LOT",
            "qty": "1",
        },
    )
    _import(client, created)
    assert "NO-SUCH-LOT" in _rows(client)[entry]["rejectReason"]


def _cancel(client, created, entry_no):
    answer = _post(
        client,
        created,
        f"{POP}/entries/cancel",
        {"terminalCode": "T-INJ1", "entryNo": entry_no},
    )
    assert answer.status_code == 201, answer.text
    return answer.json()["data"]["entryNo"]


def test_h_cancelling_before_the_import_skips_both(standing):
    """아직 가져가지 않은 입력의 취소는 받아 준다 — 둘 다 반영하지 않고 끝낸다(F44)."""
    client, created = standing
    entry = _confirm(
        client, created, {"entryKind": "ARRIVE", "lotNo": _lot(client, "ready")}
    )
    cancel = _cancel(client, created, entry)
    counts = _import(client, created)
    assert (counts["applied"], counts["rejected"]) == (0, 2)
    rows = _rows(client)
    assert rows[entry]["rejectReason"] == "현장에서 취소한 입력입니다."
    assert "취소 처리했습니다" in rows[cancel]["rejectReason"]


def test_i_cancelling_what_already_landed_is_refused(standing):
    """이미 반영된 것은 POP가 되돌리지 못한다 — MES 화면에서 정정하라고 말한다."""
    client, created = standing
    entry = _confirm(
        client, created, {"entryKind": "ARRIVE", "lotNo": _lot(client, "ready")}
    )
    assert _import(client, created)["applied"] == 1
    cancel = _cancel(client, created, entry)
    _import(client, created)
    assert "이미 반영된 입력입니다" in _rows(client)[cancel]["rejectReason"]


def test_j_cancelling_a_rejected_entry_is_not_called_applied(standing):
    """거부된 입력에는 되돌릴 것이 없다. 그 취소까지 '이미 반영됨'으로 막으면 길이 끊긴다."""
    client, created = standing
    entry = _confirm(
        client,
        created,
        {
            "entryKind": "COMPLETE",
            "lotNo": _lot(client, "in_progress"),
            "goodQty": "1",
            "defectQty": "0",
        },
    )
    assert _import(client, created)["rejected"] == 1
    cancel = _cancel(client, created, entry)
    _import(client, created)
    assert "취소 처리했습니다" in _rows(client)[cancel]["rejectReason"]
