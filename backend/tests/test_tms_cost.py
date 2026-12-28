"""TMS-1f: 운임·운행 비용·운송사 정산 (DSN-23 F31~F33·Q5·Q7, 화면 R-08·R-09).

여기서 보는 것은 **값이 어디서 오는가**다. 운임은 사람이 적지 않고 운행 완료가 운임표로
만든다. 맞는 운임표가 없으면 **0원짜리 줄을 만들지 않는다**. 확정한 정산에 들어간 배차의
비용은 더 바뀌지 않는다.
"""

from uuid import uuid4

import pytest

# TMS 시드(1g)는 이 검사들이 직접 깐 기준정보와 겹친다. 여기서는 빈 TMS로 시작한다.
SEEDS = ("erp", "wms", "mes")
EMPTY_MODULES = ("tms",)

BASE = "/api/v1/tms"
MONTH = "2026-12"
ON = "2026-12-26"


def _headers(created):
    return {"X-CSRF-Token": created["csrfToken"], "Idempotency-Key": uuid4().hex}


def _post(client, created, path, body=None):
    return client.post(f"{BASE}{path}", json=body, headers=_headers(created))


def _made(client, created, path, body):
    answer = _post(client, created, path, body)
    assert answer.status_code == 201, answer.text
    return answer.json()["data"]


@pytest.fixture
def fleet(guest_space):
    """용차 한 대와 기사·권역·배송지 둘. 운임표는 검사마다 필요할 때 깐다."""
    client, created = guest_space[0], guest_space[1]
    zone = _made(client, created, "/zones", {"code": "Z-01", "name": "수도권"})["id"]
    carrier = _made(
        client,
        created,
        "/carriers",
        {"code": "CR-01", "name": "합성운송", "erpPartnerCode": "V-001"},
    )["id"]
    vehicle = _made(
        client,
        created,
        "/vehicles",
        {
            "vehicleNo": "합성80가1234",
            "ownership": "HIRED",
            "carrierId": carrier,
            "tonnage": "5",
            "maxWeightKg": "5000",
            "maxVolumeM3": "20",
        },
    )["id"]
    driver = _made(client, created, "/drivers", {"code": "DR-01", "name": "기사 가"})[
        "id"
    ]
    for code, partner in (("DP-02", "C-002"), ("DP-03", "C-003")):
        _made(
            client,
            created,
            "/delivery-points",
            {
                "code": code,
                "partnerCode": partner,
                "name": f"{partner} 공장",
                "address": f"합성시 {code} 1로",
                "zoneId": zone,
            },
        )
    return (
        client,
        created,
        {"zone": zone, "carrier": carrier, "vehicle": vehicle, "driver": driver},
    )


def _rate(fleet, base="120000", extra="30000"):
    client, created, ids = fleet
    return _made(
        client,
        created,
        "/freight-rates",
        {
            "zoneId": ids["zone"],
            "tonnage": "5",
            "baseRate": base,
            "extraStopRate": extra,
            "waitingRatePerHour": "20000",
            "validFrom": "2026-12-01",
        },
    )


def _run(fleet, *orders):
    """출하 배차 하나를 만들어 끝까지 돌린다. 운행 완료가 운임을 만드는 자리다."""
    client, created, ids = fleet
    _made(
        client,
        created,
        "/dispatches",
        {
            "dispatchOn": ON,
            "vehicleId": ids["vehicle"],
            "driverId": ids["driver"],
            "stops": [
                {
                    "shipmentOrderNo": no,
                    "deliveryPointCode": "DP-02" if no < "SH-O-0007" else "DP-03",
                }
                for no in orders
            ],
        },
    )
    no = "DP-20261226-001"
    for seq in range(1, len(orders) + 1):
        answer = _post(client, created, f"/dispatches/{no}/stops/{seq}/load")
        assert answer.status_code == 200, answer.text
    gone = _post(client, created, f"/dispatches/{no}/depart")
    assert gone.status_code == 200, gone.text
    for seq in range(1, len(orders) + 1):
        _post(client, created, f"/dispatches/{no}/stops/{seq}/arrive")
        _post(
            client,
            created,
            f"/dispatches/{no}/stops/{seq}/finish",
            {"result": "DELIVERED", "receiverName": "공장장 가"},
        )
    return no


def _charges(client, no):
    return client.get(f"{BASE}/dispatches/{no}/charges").json()["data"]


def test_a_freight_comes_from_the_rate_table(fleet):
    """운행 완료가 기본 운임 한 줄과 경유지 줄을 만든다. 사람이 적지 않는다."""
    client, _created, _ids = fleet
    _rate(fleet)
    no = _run(fleet, "SH-O-0005", "SH-O-0007")
    data = _charges(client, no)
    assert [(r["kind"], r["amount"]) for r in data["rows"]] == [
        ("BASE", "120000.00"),
        ("EXTRA_STOP", "30000.00"),  # 방문 둘 → 경유지 하나
    ]
    assert data["totalAmount"] == "150000.00"


def test_b_no_rate_means_no_row_not_zero(fleet):
    """맞는 운임표가 없으면 0원짜리 줄을 만들지 않는다. 0원은 '공짜로 갔다'는 거짓말이다."""
    client, _created, _ids = fleet
    no = _run(fleet, "SH-O-0005")
    data = _charges(client, no)
    assert data["rows"] == [] and data["totalAmount"] == "0"


def test_c_people_add_running_costs_only(fleet):
    """대기·유류·통행료는 사람이 적고, 운임은 손으로 넣지 못한다."""
    client, created, _ids = fleet
    _rate(fleet)
    no = _run(fleet, "SH-O-0005")
    path = f"/dispatches/{no}/charges"
    forged = _post(client, created, path, {"kind": "BASE", "amount": "1"})
    assert forged.status_code == 400
    added = _post(
        client, created, path, {"kind": "TOLL", "amount": "8500", "note": "고속도로"}
    )
    assert added.status_code == 201, added.text
    data = _charges(client, no)
    assert data["totalAmount"] == "128500.00"
    toll = next(r for r in data["rows"] if r["kind"] == "TOLL")
    gone = client.delete(f"{BASE}{path}/{toll['id']}", headers=_headers(created))
    assert gone.status_code == 204
    assert _charges(client, no)["totalAmount"] == "120000.00"
    # 운임표가 만든 줄은 지우지 않는다.
    base = next(r for r in _charges(client, no)["rows"] if r["kind"] == "BASE")
    kept = client.delete(f"{BASE}{path}/{base['id']}", headers=_headers(created))
    assert kept.status_code == 409


def test_d_costs_before_the_run_ends(fleet):
    """운행이 끝나기 전에는 비용을 적지 않는다."""
    client, created, ids = fleet
    _made(
        client,
        created,
        "/dispatches",
        {
            "dispatchOn": ON,
            "vehicleId": ids["vehicle"],
            "driverId": ids["driver"],
            "stops": [{"shipmentOrderNo": "SH-O-0005", "deliveryPointCode": "DP-02"}],
        },
    )
    early = _post(
        client,
        created,
        "/dispatches/DP-20261226-001/charges",
        {"kind": "FUEL", "amount": "50000"},
    )
    assert early.status_code == 409
    assert early.json()["error"]["details"]["reason"] == "DISPATCH_NOT_COMPLETED"


def test_e_settlement_gathers_the_month_and_locks_on_confirm(fleet):
    """정산은 그 달 완료 배차의 비용 합이고, 확정하면 그 비용이 잠긴다."""
    client, created, ids = fleet
    _rate(fleet)
    no = _run(fleet, "SH-O-0005", "SH-O-0007")
    preview = client.get(
        f"{BASE}/settlement-targets?carrier={ids['carrier']}&month={MONTH}"
    ).json()["data"]
    assert [r["dispatchNo"] for r in preview["rows"]] == [no]
    assert preview["totalAmount"] == "150000.00"

    made = _made(
        client,
        created,
        "/settlements",
        {"carrierId": ids["carrier"], "settleMonth": MONTH},
    )
    assert made["settlementNo"] == "ST-202612-001"
    assert made["status"] == "draft" and made["totalAmount"] == "150000.00"
    assert made["erpPartnerCode"] == "V-001"

    # 살아 있는 정산이 있으면 또 만들지 않는다.
    again = _post(
        client,
        created,
        "/settlements",
        {"carrierId": ids["carrier"], "settleMonth": MONTH},
    )
    assert again.status_code == 409
    assert again.json()["error"]["details"]["reason"] == "SETTLEMENT_EXISTS"

    done = _post(client, created, "/settlements/ST-202612-001/confirm")
    assert done.status_code == 200, done.text
    assert done.json()["data"]["status"] == "confirmed"
    locked = _post(
        client, created, f"/dispatches/{no}/charges", {"kind": "FUEL", "amount": "1"}
    )
    assert locked.status_code == 409
    assert locked.json()["error"]["details"]["reason"] == "SETTLEMENT_CONFIRMED"
    assert _charges(client, no)["locked"] is True


def test_f_cancelling_a_settlement_frees_the_dispatches(fleet):
    """취소하면 배차가 풀려 비용을 고치고 다시 만들 수 있다. 확정 금액은 덮어쓰지 않는다."""
    client, created, ids = fleet
    _rate(fleet)
    no = _run(fleet, "SH-O-0005")
    _made(
        client,
        created,
        "/settlements",
        {"carrierId": ids["carrier"], "settleMonth": MONTH},
    )
    _post(client, created, "/settlements/ST-202612-001/confirm")
    bare = _post(client, created, "/settlements/ST-202612-001/cancel", {})
    assert bare.status_code == 400  # 사유 없이는 취소하지 않는다
    gone = _post(
        client, created, "/settlements/ST-202612-001/cancel", {"reason": "금액 정정"}
    )
    assert gone.status_code == 200
    assert gone.json()["data"]["status"] == "cancelled"
    assert _charges(client, no)["settlementNo"] is None
    _post(
        client,
        created,
        f"/dispatches/{no}/charges",
        {"kind": "WAITING", "amount": "20000"},
    )
    remade = _made(
        client,
        created,
        "/settlements",
        {"carrierId": ids["carrier"], "settleMonth": MONTH},
    )
    assert remade["settlementNo"] == "ST-202612-002"
    assert remade["totalAmount"] == "140000.00"
    # 취소한 정산서는 그대로 남는다 — 기록을 지우지 않는다.
    rows = client.get(f"{BASE}/settlements").json()["data"]
    assert sorted(r["settlementNo"] for r in rows) == [
        "ST-202612-001",
        "ST-202612-002",
    ]


def test_g_nothing_to_settle_says_so(fleet):
    """그 달에 완료된 배차가 없으면 빈 정산서를 만들지 않는다."""
    client, created, ids = fleet
    empty = _post(
        client,
        created,
        "/settlements",
        {"carrierId": ids["carrier"], "settleMonth": "2026-11"},
    )
    assert empty.status_code == 409
    assert empty.json()["error"]["details"]["reason"] == "NOTHING_TO_SETTLE"
