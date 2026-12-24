"""POP-1d: 스캔 원장과 확정 입력 — DSN-22 F31·F41·F42 (화면 T-03~T-09).

현장의 한 동작은 스캔 → 확인 → 확정이다. 여기서 보는 것은 그 경계다: 아무도 서 있지 않으면
받지 않고, 모르는 바코드도 **원장에는 남고**, 상태가 맞지 않으면 확정하지 못한다.
"""

from uuid import uuid4

import pytest

# POP 시드(단말·작업자·호출)는 쓰지 않는다 — 이 검사가 같은 코드를 직접 깐다.
# SEEDS에서 빼야 복사되지 않고, EMPTY_MODULES로 표시해야 지연 복사도 막는다.
SEEDS = ("mes", "wms")
EMPTY_MODULES = ("pop",)

BASE = "/api/v1/pop"


def _headers(data):
    return {"X-CSRF-Token": data["csrfToken"], "Idempotency-Key": uuid4().hex}


def _call(client, data, method, path, body=None, base=BASE):
    return client.request(method, f"{base}{path}", json=body, headers=_headers(data))


@pytest.fixture
def station(guest_space):
    """단말 하나와 작업자 하나를 세운 상태. 스캔 화면은 여기서 시작한다."""
    client, created = guest_space[0], guest_space[1]
    assert (
        _call(
            client,
            created,
            "POST",
            "/terminals",
            {
                "code": "T-INJ1",
                "name": "사출 키오스크",
                "kind": "KIOSK",
                "mode": "PRODUCTION",
                "locationCode": "INJ",
            },
        ).status_code
        == 201
    )
    assert (
        _call(
            client,
            created,
            "POST",
            "/operators",
            {"code": "OP-1001", "name": "현장 가", "role": "PRODUCTION"},
        ).status_code
        == 201
    )
    return client, created


@pytest.fixture
def standing(station):
    client, created = station
    answer = _call(
        client,
        created,
        "POST",
        "/sessions",
        {"terminalCode": "T-INJ1", "operatorCode": "OP-1001"},
    )
    assert answer.status_code == 201, answer.text
    return client, created


def _lot(client, status):
    lots = client.get("/api/v1/mes/lots").json()["data"]
    return next(lot["lotNo"] for lot in lots if lot["status"] == status)


def _scan(client, created, barcode, kinds, primary=True):
    return _call(
        client,
        created,
        "POST",
        "/scans",
        {
            "terminalCode": "T-INJ1",
            "barcode": barcode,
            "entryKinds": kinds,
            "primary": primary,
        },
    )


def test_a_scan_needs_someone_standing(station):
    """누가 넣었는지 모르는 기록은 쓸모가 없다 — 세션 없이는 받지 않는다."""
    client, created = station
    answer = _scan(client, created, "LT-0001", ["ARRIVE"])
    assert answer.status_code == 409
    assert answer.json()["error"]["details"]["reason"] == "NO_SESSION"


def test_b_unknown_barcode_is_rejected_but_recorded(standing):
    """거부도 기록이다(F41). 왜 못 했는지가 현장의 질문이다."""
    client, created = standing
    answer = _scan(client, created, "NOPE-1", ["ARRIVE"])
    assert answer.status_code == 201, answer.text
    body = answer.json()["data"]
    assert (body["result"], body["targetKind"]) == ("REJECT", "UNKNOWN")
    assert body["message"] == "등록되지 않은 바코드입니다."


def test_c_scan_tells_what_can_be_done_now(standing):
    """상태가 허락하지 않는 동작은 거부하고, 무엇을 할 수 있는지 함께 말한다."""
    client, created = standing
    ready = _lot(client, "ready")
    body = _scan(client, created, ready, ["COMPLETE"]).json()["data"]
    assert body["result"] == "REJECT"
    assert "작업 완료할 수 없습니다" in body["message"]
    assert "START" in body["allowed"]


def test_d_scan_brings_the_plan_for_a_lot(standing):
    """LOT이면 다음 공정과 투입 수량까지 준다 — 현장이 수량을 맞히지 않게."""
    client, created = standing
    ready = _lot(client, "ready")
    body = _scan(client, created, ready, ["ARRIVE", "START"]).json()["data"]
    assert body["result"] == "OK"
    assert body["plan"]["next"]["inputQty"] is not None


def test_e_confirm_makes_an_entry_number(standing):
    client, created = standing
    ready = _lot(client, "ready")
    answer = _call(
        client,
        created,
        "POST",
        "/entries",
        {"terminalCode": "T-INJ1", "entryKind": "ARRIVE", "lotNo": ready},
    )
    assert answer.status_code == 201, answer.text
    body = answer.json()["data"]
    assert body["entryNo"].startswith("PE-")
    assert body["entryKind"] == "ARRIVE"


def test_f_confirm_rechecks_the_state(standing):
    """확정 때 한 번 더 확인한다 — 스캔과 확정 사이에 상태가 바뀔 수 있다."""
    client, created = standing
    ready = _lot(client, "ready")
    answer = _call(
        client,
        created,
        "POST",
        "/entries",
        {
            "terminalCode": "T-INJ1",
            "entryKind": "COMPLETE",
            "lotNo": ready,
            "goodQty": "10",
            "defectQty": "0",
        },
    )
    assert answer.status_code == 409
    assert answer.json()["error"]["details"]["reason"] == "SCAN_REJECTED"


def test_g_required_values_are_refused_when_missing(standing):
    client, created = standing
    answer = _call(
        client,
        created,
        "POST",
        "/entries",
        {"terminalCode": "T-INJ1", "entryKind": "DOWNTIME", "equipmentCode": "EQ-X"},
    )
    assert answer.status_code == 400
    assert "reason_code" in answer.json()["error"]["details"]["fields"]


def test_h_recent_entries_start_as_waiting(standing):
    """가져가기 전에는 '대기'다 — 반영됨도 거부됨도 아니다."""
    client, created = standing
    ready = _lot(client, "ready")
    _call(
        client,
        created,
        "POST",
        "/entries",
        {"terminalCode": "T-INJ1", "entryKind": "ARRIVE", "lotNo": ready},
    )
    rows = client.get(f"{BASE}/entries?terminal=T-INJ1").json()["data"]
    assert rows[0]["importResult"] is None


def test_i_lookups_bring_codes_without_barcodes(standing):
    """불량 코드와 비가동 사유에는 바코드가 없다 — 큰 단추로 고른다.

    시드에 불량·사유 코드가 없어 지금은 설비만 찬다(M-16에서 등록하면 함께 온다).
    """
    client, _ = standing
    codes = client.get(f"{BASE}/lookups?terminal=T-INJ1").json()["data"]
    assert codes["equipments"]
    assert set(codes) == {"equipments", "defectCodes", "reasonCodes"}
