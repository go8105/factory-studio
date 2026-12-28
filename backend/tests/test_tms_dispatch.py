"""TMS-1d: 배차 대상·계획·상차 (DSN-23 F11~F14·F21·F22, 화면 R-02~R-04).

여기서 보는 것은 **경계와 순서**다. TMS는 ERP 출하지시를 읽기만 하고(Q1), 피킹은 막지 않으며(D2),
적재 중량은 품목 단위 중량 × 수량이다(D1). 상차는 방문 하나씩, 다 실어야 떠난다.
"""

from uuid import uuid4

import pytest
from sqlalchemy import text

# TMS 시드(1g)는 이 검사들이 직접 깐 기준정보와 겹친다. 여기서는 빈 TMS로 시작한다.
SEEDS = ("erp", "wms", "mes")
EMPTY_MODULES = ("tms",)

BASE = "/api/v1/tms"
# 시드의 미출하 출하지시 넷. 앞 둘은 거래처 C-002, 뒤 둘은 C-003이다.
OPEN_ORDERS = ("SH-O-0005", "SH-O-0006", "SH-O-0007", "SH-O-0008")


def _headers(created):
    return {"X-CSRF-Token": created["csrfToken"], "Idempotency-Key": uuid4().hex}


def _post(client, created, path, body=None):
    return client.post(f"{BASE}{path}", json=body, headers=_headers(created))


def _made(client, created, path, body):
    answer = _post(client, created, path, body)
    assert answer.status_code == 201, answer.text
    return answer.json()["data"]


def _rows(client):
    return client.get(f"{BASE}/dispatch-candidates").json()["data"]


def _by_no(client):
    return {r["shipmentOrderNo"]: r for r in _rows(client)["rows"]}


@pytest.fixture
def fleet(guest_space):
    """차량·기사·권역과 거래처 둘의 배송지. TMS 시드는 1g에 생긴다 — 검사가 직접 깐다."""
    client, created = guest_space[0], guest_space[1]
    zone = _made(client, created, "/zones", {"code": "Z-01", "name": "수도권"})["id"]
    vehicle = _made(
        client,
        created,
        "/vehicles",
        {
            "vehicleNo": "합성80가1234",
            "ownership": "OWN",
            "tonnage": "5",
            "maxWeightKg": "5000",
            "maxVolumeM3": "20",
        },
    )["id"]
    driver = _made(client, created, "/drivers", {"code": "DR-01", "name": "기사 가"})[
        "id"
    ]
    for code, partner, name in (
        ("DP-02", "C-002", "고객 나 공장"),
        ("DP-03", "C-003", "고객 다 공장"),
    ):
        _made(
            client,
            created,
            "/delivery-points",
            {
                "code": code,
                "partnerCode": partner,
                "name": name,
                "address": f"합성시 {code} 1로",
                "zoneId": zone,
            },
        )
    return client, created, vehicle, driver


def _plan(fleet, *orders, on="2026-12-26"):
    client, created, vehicle, driver = fleet
    points = _by_no(client)
    return _post(
        client,
        created,
        "/dispatches",
        {
            "dispatchOn": on,
            "vehicleId": vehicle,
            "driverId": driver,
            "stops": [
                {
                    "shipmentOrderNo": no,
                    "deliveryPointCode": points[no]["deliveryPointCode"],
                }
                for no in orders
            ],
        },
    )


def test_a_candidates_are_unshipped_orders_with_weight(fleet):
    """대상은 미출하 출하지시뿐이고, 적재 중량은 단위 중량 × 수량이다."""
    client, _created, _v, _d = fleet
    rows = _by_no(client)
    assert sorted(rows) == list(OPEN_ORDERS)
    first = rows["SH-O-0005"]
    assert first["partnerCode"] == "C-002"
    assert first["weightKg"] == "174.6" and first["weightUnknown"] is False
    # 배송지는 ERP 거래처 코드로 이어 준다(스냅샷이다).
    assert first["deliveryPointCode"] == "DP-02"
    assert rows["SH-O-0007"]["deliveryPointCode"] == "DP-03"
    # 피킹 지시가 없는 시드라 '피킹 전'이다 — WMS가 켜져 있으니 '모름'은 아니다.
    assert first["pickingKnown"] is True and first["pickedAt"] is None
    assert first["dispatchNo"] is None


def test_b_plan_makes_a_dispatch_and_takes_the_orders(fleet):
    """저장하면 배차 1건과 방문 N건이 생기고, 그 출하지시는 대상에서 빠진다."""
    client, _created, _v, _d = fleet
    made = _plan(fleet, "SH-O-0006", "SH-O-0005")
    assert made.status_code == 201, made.text
    data = made.json()["data"]
    assert data["dispatchNo"] == "DP-20261226-001"
    assert data["status"] == "PLANNED" and data["stopCount"] == 2
    assert data["weightKg"] == "537.9"  # 363.3 + 174.6
    assert data["loadRate"] == "10.8"  # 537.9 / 5000
    detail = client.get(f"{BASE}/dispatches/DP-20261226-001").json()["data"]
    # 고른 순서가 곧 방문 순서다.
    assert [(s["seq"], s["shipmentOrderNo"]) for s in detail["stops"]] == [
        (1, "SH-O-0006"),
        (2, "SH-O-0005"),
    ]
    assert detail["stops"][0]["pointCode"] == "DP-02"
    rows = _by_no(client)
    assert rows["SH-O-0005"]["dispatchNo"] == "DP-20261226-001"
    assert rows["SH-O-0007"]["dispatchNo"] is None


def test_c_an_order_rides_one_truck(fleet):
    """같은 출하지시를 두 번 싣거나 이미 실은 것을 다시 싣지 못한다."""
    client, created, _v, _d = fleet
    twice = _plan(fleet, "SH-O-0005", "SH-O-0005")
    assert twice.status_code == 400
    assert "두 번" in twice.json()["error"]["details"]["fields"]["stops"]
    assert _plan(fleet, "SH-O-0005").status_code == 201
    again = _plan(fleet, "SH-O-0005")
    assert again.status_code == 400
    assert "DP-20261226-001" in again.json()["error"]["details"]["fields"]["stops"]
    # 이미 출하 확정된(shipped) 지시는 대상이 아니다.
    shipped = _post(
        client,
        created,
        "/dispatches",
        {
            "dispatchOn": "2026-12-26",
            "vehicleId": _v,
            "driverId": _d,
            "stops": [{"shipmentOrderNo": "SH-O-0001", "deliveryPointCode": "DP-02"}],
        },
    )
    assert shipped.status_code == 400


def test_d_all_stops_must_be_loaded_before_departure(fleet):
    """방문 하나씩 싣고, 다 실어야 배차가 상차 완료가 되어 떠난다."""
    client, created, _v, _d = fleet
    _plan(fleet, "SH-O-0005", "SH-O-0007")
    no = "DP-20261226-001"
    early = _post(client, created, f"/dispatches/{no}/depart")
    assert early.status_code == 409
    assert early.json()["error"]["details"]["reason"] == "DISPATCH_NOT_LOADED"
    first = _post(client, created, f"/dispatches/{no}/stops/1/load")
    assert first.status_code == 200, first.text
    assert first.json()["data"]["status"] == "PLANNED"
    assert first.json()["data"]["pendingCount"] == 1
    assert _post(client, created, f"/dispatches/{no}/stops/1/load").status_code == 409
    second = _post(client, created, f"/dispatches/{no}/stops/2/load")
    assert second.json()["data"]["status"] == "LOADED"
    assert second.json()["data"]["totalWeightKg"] == "412.8"  # 174.6 + 238.2
    gone = _post(client, created, f"/dispatches/{no}/depart")
    assert gone.status_code == 200 and gone.json()["data"]["status"] == "DEPARTED"
    # 떠난 뒤에는 상차도 취소도 없다.
    assert _post(client, created, f"/dispatches/{no}/stops/1/load").status_code == 409
    late = _post(client, created, f"/dispatches/{no}/cancel", {"reason": "되돌리기"})
    assert late.status_code == 409
    assert late.json()["error"]["details"]["reason"] == "DISPATCH_ALREADY_DEPARTED"


def test_e_cancel_frees_the_order(fleet):
    """취소하면 방문도 취소되어 그 출하지시를 다시 배차할 수 있다."""
    client, created, _v, _d = fleet
    _plan(fleet, "SH-O-0005")
    no = "DP-20261226-001"
    bare = _post(client, created, f"/dispatches/{no}/cancel", {})
    assert bare.status_code == 400  # 사유 없이는 취소하지 않는다
    done = _post(client, created, f"/dispatches/{no}/cancel", {"reason": "차량 고장"})
    assert done.status_code == 200
    assert done.json()["data"]["status"] == "CANCELLED"
    assert done.json()["data"]["stopCount"] == 0
    detail = client.get(f"{BASE}/dispatches/{no}").json()["data"]
    assert [s["status"] for s in detail["stops"]] == ["CANCELLED"]
    assert _by_no(client)["SH-O-0005"]["dispatchNo"] is None
    assert _plan(fleet, "SH-O-0005").status_code == 201


def test_f_unknown_unit_weight_is_not_zero(fleet, guest_space):
    """단위 중량을 모르면 0이 아니라 '모름'이고, 다 모르면 적재율을 계산하지 않는다."""
    client, created, _v, _d = fleet
    engine = guest_space[2]
    with engine.begin() as connection:
        connection.execute(
            text(
                "UPDATE mes.item SET unit_weight_kg=NULL WHERE workspace_id=:w "
                "AND generation_id=:g AND item_code='FG-C100'"
            ),
            {"w": created["workspaceId"], "g": created["generationId"]},
        )
    row = _by_no(client)["SH-O-0005"]
    assert row["weightUnknown"] is True and row["weightKg"] == "0.0"
    _plan(fleet, "SH-O-0005")
    data = client.get(f"{BASE}/dispatches/DP-20261226-001").json()["data"]
    assert data["weightKg"] == "0.0"
    # 0%가 아니라 '계산하지 않는다'. 0%는 "텅 빈 차"라는 거짓말이 된다.
    assert data["loadRate"] is None


def test_g_without_erp_there_is_nothing_to_dispatch(fleet):
    """ERP를 끄면 대상이 빈 목록이 아니라 '원천 꺼짐'이고, 배차도 막힌다."""
    client, created, _v, _d = fleet
    client.patch(
        "/api/v1/core/workspace/modules/erp",
        json={"enabled": False},
        headers=_headers(created),
    )
    assert _rows(client)["sourceOff"] == "erp"
    blocked = _post(
        client,
        created,
        "/dispatches",
        {
            "dispatchOn": "2026-12-26",
            "vehicleId": _v,
            "driverId": _d,
            "stops": [{"shipmentOrderNo": "SH-O-0005", "deliveryPointCode": "DP-02"}],
        },
    )
    assert blocked.status_code == 409
    assert blocked.json()["error"]["details"]["reason"] == "SOURCE_MODULE_DISABLED"
