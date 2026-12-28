"""TMS-1f: 조달 운송과 WMS 고리 (DSN-23 F41·Q6, 화면 R-05).

보는 것은 **방향과 경계**다. 조달은 공급처에서 싣고 공장으로 들어오는 운행이라
**게이트 도착이 곧 운행 완료**다. 그 시각을 WMS가 읽기만 한다 — TMS는 WMS를 바꾸지 않는다.
"""

from uuid import uuid4

import pytest

# TMS 시드(1g)는 이 검사들이 직접 깐 기준정보와 겹친다. 여기서는 빈 TMS로 시작한다.
SEEDS = ("erp", "wms", "mes")
EMPTY_MODULES = ("tms",)

BASE = "/api/v1/tms"
WMS = "/api/v1/wms"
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
    """차량·기사와 공급처 상차지 하나. TMS 시드는 1g에 생긴다 — 검사가 직접 깐다."""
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
    _made(
        client,
        created,
        "/delivery-points",
        {
            "code": "SP-01",
            "partnerCode": "V-001",
            "name": "공급사 라 공장",
            "address": "합성시 라로 1",
            "zoneId": zone,
        },
    )
    return client, created, vehicle, driver


def _candidates(client):
    return client.get(f"{BASE}/inbound-candidates").json()["data"]


def _plan(fleet, stops):
    client, created, vehicle, driver = fleet
    return _post(
        client,
        created,
        "/inbound-dispatches",
        {
            "dispatchOn": ON,
            "vehicleId": vehicle,
            "driverId": driver,
            "stops": stops,
        },
    )


def test_a_candidates_are_open_orders_and_notices(fleet):
    """대상은 확정 발주와 아직 도착하지 않은 입고 예정이다. 상차지는 거래처로 이어 준다."""
    client, _created, _v, _d = fleet
    data = _candidates(client)
    assert data["sourceOff"] is None and data["noticesKnown"] is True
    orders = {o["poNo"]: o for o in data["orders"]}
    assert orders, "시드에 확정 발주가 있어야 한다"
    supplier = next(o for o in orders.values() if o["partnerCode"] == "V-001")
    assert supplier["pickupPointCode"] == "SP-01"
    # 아직 도착하지 않은 입고 예정만 — 도착·검수는 운송이 끝난 것이다.
    assert [n["noticeNo"] for n in data["notices"]]


def test_b_a_stop_needs_a_source_number(fleet):
    """발주도 입고 예정도 없는 방문은 저장되지 않는다(CHECK c2254)."""
    bare = _plan(fleet, [{"pickupPointCode": "SP-01"}])
    assert bare.status_code == 400
    assert "발주" in bare.json()["error"]["details"]["fields"]["stops"]


def test_c_plan_takes_the_order_and_the_notice(fleet):
    """저장하면 조달 배차가 생기고, 그 발주·입고 예정은 대상에서 빠진다."""
    client, _created, _v, _d = fleet
    data = _candidates(client)
    po = next(o["poNo"] for o in data["orders"] if o["partnerCode"] == "V-001")
    notice = data["notices"][0]["noticeNo"]
    made = _plan(
        fleet,
        [{"pickupPointCode": "SP-01", "poNo": po, "inboundNoticeNo": notice}],
    )
    assert made.status_code == 201, made.text
    body = made.json()["data"]
    assert body["dispatchNo"] == "DP-20261226-001"
    assert body["direction"] == "INBOUND" and body["status"] == "PLANNED"
    after = _candidates(client)
    assert {o["poNo"]: o["dispatchNo"] for o in after["orders"]}[po] == body[
        "dispatchNo"
    ]
    assert {n["noticeNo"]: n["dispatchNo"] for n in after["notices"]}[notice] == body[
        "dispatchNo"
    ]
    # 같은 발주를 두 번 싣지 않는다.
    twice = _plan(fleet, [{"pickupPointCode": "SP-01", "poNo": po}])
    assert twice.status_code == 400
    # 조달 목록에는 조달만 나온다.
    rows = client.get(f"{BASE}/inbound-dispatches").json()["data"]
    assert [r["direction"] for r in rows] == ["INBOUND"]


def test_d_gate_arrival_completes_the_run_and_reaches_wms(fleet):
    """공장 게이트 도착 = 운행 완료. WMS가 그 시각을 읽기만 한다(Q6)."""
    client, created, _v, _d = fleet
    data = _candidates(client)
    po = next(o["poNo"] for o in data["orders"] if o["partnerCode"] == "V-001")
    notice = data["notices"][0]["noticeNo"]
    _plan(fleet, [{"pickupPointCode": "SP-01", "poNo": po, "inboundNoticeNo": notice}])
    no = "DP-20261226-001"

    before = client.get(f"{WMS}/transport-arrivals").json()["data"]
    assert before == {"sourceOff": None, "rows": []}
    early = _post(client, created, f"/dispatches/{no}/arrive-at-plant")
    assert early.status_code == 409
    assert early.json()["error"]["details"]["reason"] == "DISPATCH_NOT_DEPARTED"

    assert _post(client, created, f"/dispatches/{no}/stops/1/load").status_code == 200
    assert _post(client, created, f"/dispatches/{no}/depart").status_code == 200
    done = _post(client, created, f"/dispatches/{no}/arrive-at-plant")
    assert done.status_code == 200, done.text
    assert done.json()["data"]["status"] == "COMPLETED"

    arrivals = client.get(f"{WMS}/transport-arrivals").json()["data"]
    assert [r["inboundNoticeNo"] for r in arrivals["rows"]] == [notice]
    assert arrivals["rows"][0]["vehicleNo"] == "합성80가1234"
    assert arrivals["rows"][0]["arrivedAt"]
    # TMS는 WMS를 바꾸지 않는다 — 입고 예정은 여전히 도착 전이다.
    notices = client.get(f"{WMS}/inbound-notices?status=PLANNED").json()["data"]
    assert notice in [n["noticeNo"] for n in notices["rows"]]


def test_e_outbound_runs_do_not_arrive_at_the_plant(fleet):
    """출하 운행은 마지막 배송을 끝내면 저절로 완료된다 — 게이트 단추가 없다."""
    client, created, vehicle, driver = fleet
    _made(
        client,
        created,
        "/delivery-points",
        {
            "code": "DP-02",
            "partnerCode": "C-002",
            "name": "고객 나 공장",
            "address": "합성시 나로 1",
            "zoneId": _made(
                client, created, "/zones", {"code": "Z-02", "name": "충청"}
            )["id"],
        },
    )
    _made(
        client,
        created,
        "/dispatches",
        {
            "dispatchOn": ON,
            "vehicleId": vehicle,
            "driverId": driver,
            "stops": [{"shipmentOrderNo": "SH-O-0005", "deliveryPointCode": "DP-02"}],
        },
    )
    no = "DP-20261226-001"
    _post(client, created, f"/dispatches/{no}/stops/1/load")
    _post(client, created, f"/dispatches/{no}/depart")
    wrong = _post(client, created, f"/dispatches/{no}/arrive-at-plant")
    assert wrong.status_code == 409
    assert wrong.json()["error"]["details"]["reason"] == "DISPATCH_NOT_INBOUND"


def test_f_without_wms_notices_are_unknown_not_empty(fleet):
    """WMS를 끄면 입고 예정이 '없다'가 아니라 '모른다'다. 발주만으로도 배차한다."""
    client, created, _v, _d = fleet
    po = next(
        o["poNo"] for o in _candidates(client)["orders"] if o["partnerCode"] == "V-001"
    )
    client.patch(
        "/api/v1/core/workspace/modules/wms",
        json={"enabled": False},
        headers=_headers(created),
    )
    data = _candidates(client)
    assert data["noticesKnown"] is False and data["notices"] == []
    assert data["sourceOff"] is None and data["orders"]
    assert _plan(fleet, [{"pickupPointCode": "SP-01", "poNo": po}]).status_code == 201
