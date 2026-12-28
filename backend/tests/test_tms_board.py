"""TMS-1g: 배송 현황판·운송 지표 (DSN-23 F51·F52, 화면 R-01·R-14).

보는 것은 **세는 규칙과 '모른다'**다. 취소는 세지 않고, 원천이 꺼지면 0이 아니라 null이다.
시드가 깔아 둔 운행 셋(어제 출하 완료·어제 조달 완료·오늘 출하 중)을 그대로 읽는다.
"""

from datetime import date, timedelta
from uuid import uuid4

import pytest

BASE = "/api/v1/tms"


def _headers(created):
    return {"X-CSRF-Token": created["csrfToken"], "Idempotency-Key": uuid4().hex}


@pytest.fixture
def space(guest_space):
    return guest_space[0], guest_space[1]


def _seed_day(client) -> date:
    """시드가 '오늘'로 깔아 둔 날. 운행 중인 배차의 운행일이다."""
    rows = client.get(f"{BASE}/dispatches?status=DEPARTED").json()["data"]
    assert rows, "시드에 운행 중인 배차가 있어야 한다"
    return date.fromisoformat(rows[0]["dispatchOn"])


def test_a_seed_gives_every_screen_something_to_show(space):
    """시드만으로 기준정보 여섯과 운행 셋이 차 있다 — 첫 방문에 빈 화면이 없다."""
    client, _created = space
    for path, least in (
        ("/carriers", 2),
        ("/vehicles", 3),
        ("/drivers", 3),
        ("/zones", 3),
        ("/delivery-points", 4),
        ("/freight-rates", 6),
    ):
        rows = client.get(f"{BASE}{path}?limit=50").json()["data"]
        assert len(rows) == least, path
    runs = client.get(f"{BASE}/dispatches").json()["data"]
    assert sorted(r["status"] for r in runs) == ["COMPLETED", "COMPLETED", "DEPARTED"]
    assert sorted(r["direction"] for r in runs) == [
        "INBOUND",
        "OUTBOUND",
        "OUTBOUND",
    ]
    # 출하지시 넷 중 둘만 묶여 있다 — 나머지 둘은 방문자가 직접 배차한다.
    rows = client.get(f"{BASE}/dispatch-candidates").json()["data"]["rows"]
    taken = [r["shipmentOrderNo"] for r in rows if r["dispatchNo"]]
    assert sorted(taken) == ["SH-O-0005", "SH-O-0006"]


def test_b_board_counts_one_day_and_skips_cancelled(space):
    """현황판은 고른 날 하루다. 취소한 배차는 세지 않는다."""
    client, created = space
    day = _seed_day(client)
    board = client.get(f"{BASE}/board?on={day}").json()["data"]
    assert board["on"] == day.isoformat()
    assert board["dispatches"]["DEPARTED"] == 1
    assert board["dispatches"]["COMPLETED"] == 0  # 완료 둘은 어제다
    assert board["stops"]["LOADED"] == 1
    assert [r["dispatchNo"] for r in board["running"]] == [
        r["dispatchNo"]
        for r in client.get(f"{BASE}/dispatches?status=DEPARTED").json()["data"]
    ]

    yesterday = day - timedelta(days=1)
    before = client.get(f"{BASE}/board?on={yesterday}").json()["data"]
    assert before["dispatches"]["COMPLETED"] == 2
    assert before["running"] == []
    assert before["stops"]["DELIVERED"] == 1

    # 어제 운행은 취소할 수 없다(이미 떠났다). 오늘 계획을 하나 만들어 취소한다.
    rows = client.get(f"{BASE}/dispatch-candidates").json()["data"]["rows"]
    free = next(r for r in rows if r["dispatchNo"] is None)
    made = client.post(
        f"{BASE}/dispatches",
        json={
            "dispatchOn": day.isoformat(),
            "vehicleId": client.get(f"{BASE}/vehicles?limit=50").json()["data"][0][
                "id"
            ],
            "driverId": client.get(f"{BASE}/drivers?limit=50").json()["data"][0]["id"],
            "stops": [
                {
                    "shipmentOrderNo": free["shipmentOrderNo"],
                    "deliveryPointCode": free["deliveryPointCode"],
                }
            ],
        },
        headers=_headers(created),
    )
    assert made.status_code == 201, made.text
    no = made.json()["data"]["dispatchNo"]
    assert (
        client.get(f"{BASE}/board?on={day}").json()["data"]["dispatches"]["PLANNED"]
        == 1
    )
    client.post(
        f"{BASE}/dispatches/{no}/cancel",
        json={"reason": "차량 고장"},
        headers=_headers(created),
    )
    after = client.get(f"{BASE}/board?on={day}").json()["data"]
    assert after["dispatches"]["PLANNED"] == 0 and after["dispatches"]["CANCELLED"] == 1
    # 취소한 방문은 방문 수에도 들어가지 않는다.
    assert after["stops"]["PENDING"] == 0


def test_c_metrics_read_the_same_month_as_the_summary(space):
    """지표는 운행일 기준 한 달이다. 평균 적재율은 완료한 출하 운행만 본다."""
    client, _created = space
    day = _seed_day(client)
    month = day.strftime("%Y-%m")
    data = client.get(f"{BASE}/metrics?month={month}").json()["data"]
    assert data["month"] == month
    # 어제 완료한 출하 한 건: 174.6kg / 5000kg = 3.5%
    assert data["averageLoadRate"] == "3.5"
    assert data["onTimeRate"] == "100.0"  # 운행일 안에 인수했다
    assert data["salesKnown"] is True
    assert data["freightAmount"] != "0"


def test_d_unknown_is_not_zero(space):
    """WMS·ERP를 끄면 리드타임과 매출 대비 운송비가 0이 아니라 '모른다'가 된다."""
    client, created = space
    month = _seed_day(client).strftime("%Y-%m")
    known = client.get(f"{BASE}/metrics?month={month}").json()["data"]
    assert known["leadTime"]["known"] is True
    # 시드에 피킹 지시가 없다 — WMS는 켜져 있지만 잴 것이 없다.
    assert known["leadTime"]["hours"] is None and known["leadTime"]["count"] == 0

    for module in ("wms", "erp"):
        client.patch(
            f"/api/v1/core/workspace/modules/{module}",
            json={"enabled": False},
            headers=_headers(created),
        )
    off = client.get(f"{BASE}/metrics?month={month}").json()["data"]
    assert off["leadTime"]["known"] is False and off["leadTime"]["hours"] is None
    assert off["salesKnown"] is False and off["salesAmount"] is None
    assert off["freightToSales"] is None
    # TMS 자기 숫자는 그대로다 — 남의 솔루션이 꺼져도 자기 기록은 안다.
    assert off["averageLoadRate"] == "3.5"


def test_e_empty_month_says_so(space):
    """운행이 없는 달은 0%가 아니라 '계산 불가'(null)다."""
    client, _created = space
    data = client.get(f"{BASE}/metrics?month=2020-01").json()["data"]
    assert data["dispatchCount"] == 0
    assert data["onTimeRate"] is None and data["averageLoadRate"] is None
    assert data["freightAmount"] == "0"
    assert data["freightToSales"] is None
