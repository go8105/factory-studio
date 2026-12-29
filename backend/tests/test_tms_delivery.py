"""TMS-1e: 배송 실행과 ERP 고리 (DSN-23 F22~F25·Q1·Q4, 화면 R-06·R-07).

여기서 보는 것은 **순서와 짝**이다. 기사는 코드 하나로 자기 운행을 찾고, 방문은 도착한 뒤에
끝난다. 인수에는 받은 사람이, 실패에는 사유가 있어야 한다. 그리고 TMS가 상차했다는 사실을
**ERP가 읽기만** 한다 — 확정은 사람이 ERP에서 한다.
"""

from uuid import uuid4

import pytest

# TMS 시드(1g)는 이 검사들이 직접 깐 기준정보와 겹친다. 여기서는 빈 TMS로 시작한다.
SEEDS = ("erp", "wms", "mes")
EMPTY_MODULES = ("tms",)

BASE = "/api/v1/tms"
ERP = "/api/v1/erp"


def _headers(created):
    return {"X-CSRF-Token": created["csrfToken"], "Idempotency-Key": uuid4().hex}


def _post(client, created, path, body=None):
    return client.post(f"{BASE}{path}", json=body, headers=_headers(created))


def _made(client, created, path, body):
    answer = client.post(f"{BASE}{path}", json=body, headers=_headers(created))
    assert answer.status_code == 201, answer.text
    return answer.json()["data"]


@pytest.fixture
def run(guest_space):
    """출발한 배차 하나. 방문 둘(SH-O-0005 → DP-02, SH-O-0007 → DP-03)."""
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
    _made(client, created, "/drivers", {"code": "DR-02", "name": "기사 나"})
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
    _made(
        client,
        created,
        "/dispatches",
        {
            "dispatchOn": "2026-12-26",
            "vehicleId": vehicle,
            "driverId": driver,
            "stops": [
                {"shipmentOrderNo": "SH-O-0005", "deliveryPointCode": "DP-02"},
                {"shipmentOrderNo": "SH-O-0007", "deliveryPointCode": "DP-03"},
            ],
        },
    )
    return client, created, "DP-20261226-001"


def _mine(client, code="DR-01"):
    return client.get(f"{BASE}/my-dispatches?driver={code}").json()["data"]


def _load_and_depart(client, created, no):
    for seq in (1, 2):
        answer = _post(client, created, f"/dispatches/{no}/stops/{seq}/load")
        assert answer.status_code == 200, answer.text
    gone = _post(client, created, f"/dispatches/{no}/depart")
    assert gone.status_code == 200, gone.text


def test_a_driver_sees_only_loaded_runs(run):
    """계획 중인 배차는 아직 기사의 일이 아니다. 다른 기사 것도 보이지 않는다."""
    client, created, no = run
    assert _mine(client) == []
    _load_and_depart(client, created, no)
    mine = _mine(client)
    assert [d["dispatchNo"] for d in mine] == [no]
    assert mine[0]["status"] == "DEPARTED"
    assert [s["seq"] for s in mine[0]["stops"]] == [1, 2]
    assert _mine(client, "DR-02") == []


def test_b_arrival_needs_a_departed_run(run):
    """출발 전에는 도착도 끝내기도 없다 — 차가 아직 공장에 있다."""
    client, created, no = run
    early = _post(client, created, f"/dispatches/{no}/stops/1/arrive")
    assert early.status_code == 409
    assert early.json()["error"]["details"]["reason"] == "DISPATCH_NOT_DEPARTED"
    _load_and_depart(client, created, no)
    done = _post(client, created, f"/dispatches/{no}/stops/1/arrive")
    assert done.status_code == 200, done.text
    # 두 번 찍지 않는다.
    assert _post(client, created, f"/dispatches/{no}/stops/1/arrive").status_code == 409


def test_c_finishing_needs_arrival_first(run):
    """도착 시각은 빠뜨리면 안 되는 값이다(F22). 건너뛰고 끝낼 수 없다."""
    client, created, no = run
    _load_and_depart(client, created, no)
    skipped = _post(
        client,
        created,
        f"/dispatches/{no}/stops/1/finish",
        {"result": "DELIVERED", "receiverName": "받은 사람"},
    )
    assert skipped.status_code == 409
    assert skipped.json()["error"]["details"]["reason"] == "STOP_NOT_ARRIVED"


def test_d_delivery_needs_a_receiver_and_failure_a_reason(run):
    """인수에는 이름이, 실패에는 사유가 있어야 한다. 섞어 보낼 수 없다."""
    client, created, no = run
    _load_and_depart(client, created, no)
    _post(client, created, f"/dispatches/{no}/stops/1/arrive")
    path = f"/dispatches/{no}/stops/1/finish"

    nameless = _post(client, created, path, {"result": "DELIVERED"})
    assert nameless.status_code == 400
    assert "receiverName" in nameless.json()["error"]["details"]["fields"]

    reasonless = _post(client, created, path, {"result": "FAILED"})
    assert reasonless.status_code == 400
    assert "failReason" in reasonless.json()["error"]["details"]["fields"]

    both = _post(
        client,
        created,
        path,
        {"result": "FAILED", "failReason": "ABSENT", "receiverName": "받은 사람"},
    )
    assert both.status_code == 400

    # 부분 인수는 무엇이 덜 갔는지까지 — ERP 반품의 근거가 된다.
    noteless = _post(client, created, path, {"result": "PARTIAL", "receiverName": "가"})
    assert noteless.status_code == 400
    assert "note" in noteless.json()["error"]["details"]["fields"]

    ok = _post(
        client,
        created,
        path,
        {"result": "DELIVERED", "receiverName": "공장장 가"},
    )
    assert ok.status_code == 200, ok.text
    stop = _mine(client)[0]["stops"][0]
    assert stop["status"] == "DELIVERED" and stop["receiverName"] == "공장장 가"
    assert stop["arrivedAt"] and stop["finishedAt"]


def test_e_last_stop_completes_the_run(run):
    """갈 곳이 더 없으면 운행이 저절로 완료된다 — 기사에게 단추를 더 누르게 하지 않는다."""
    client, created, no = run
    _load_and_depart(client, created, no)
    for seq, body in (
        (1, {"result": "DELIVERED", "receiverName": "공장장 가"}),
        (2, {"result": "FAILED", "failReason": "ABSENT", "note": "문이 잠김"}),
    ):
        _post(client, created, f"/dispatches/{no}/stops/{seq}/arrive")
        answer = _post(client, created, f"/dispatches/{no}/stops/{seq}/finish", body)
        assert answer.status_code == 200, answer.text
    assert answer.json()["data"]["status"] == "COMPLETED"
    assert answer.json()["data"]["completedAt"]
    # 실패한 방문은 비켜 준다 — 그 출하지시를 다시 배차할 수 있다.
    rows = client.get(f"{BASE}/dispatch-candidates").json()["data"]["rows"]
    taken = {r["shipmentOrderNo"]: r["dispatchNo"] for r in rows}
    assert taken["SH-O-0007"] is None
    assert taken["SH-O-0005"] == no
    # 실패분은 ERP 출하 확정 대기에서도 빠진다 — 실렸다가 그대로 돌아왔다.
    loads = client.get(f"{ERP}/transport-loads").json()["data"]["rows"]
    assert [r["shipmentOrderNo"] for r in loads] == ["SH-O-0005"]


def test_f_erp_reads_loaded_shipments_but_tms_changes_nothing(run):
    """ERP 출하 확정 대기(Q1). 상차한 지시만 올라오고 ERP 상태는 그대로다."""
    client, created, no = run
    before = client.get(f"{ERP}/transport-loads").json()["data"]
    assert before == {"sourceOff": None, "rows": []}
    _post(client, created, f"/dispatches/{no}/stops/1/load")
    loads = client.get(f"{ERP}/transport-loads").json()["data"]
    assert [r["shipmentOrderNo"] for r in loads["rows"]] == ["SH-O-0005"]
    assert loads["rows"][0]["dispatchNo"] == no
    assert loads["rows"][0]["vehicleNo"] == "합성80가1234"
    # TMS는 ERP를 바꾸지 않는다 — 지시는 여전히 미출하다.
    orders = client.get(f"{ERP}/shipment-orders").json()["data"]
    assert {o["shipOrderNo"]: o["status"] for o in orders}["SH-O-0005"] == "open"


def test_g_without_tms_erp_says_unknown_not_empty(run):
    """TMS를 끄면 '아직 안 실었다'가 아니라 '모른다'다."""
    client, created, no = run
    _post(client, created, f"/dispatches/{no}/stops/1/load")
    client.patch(
        "/api/v1/core/workspace/modules/tms",
        json={"enabled": False},
        headers=_headers(created),
    )
    loads = client.get(f"{ERP}/transport-loads").json()["data"]
    assert loads == {"sourceOff": "tms", "rows": []}


def test_h_erp_reads_delivery_results_including_failures(run):
    """TMS-1h 납품 확인(Q1). 실패분은 '출하 확정 대기'에서 빠져도 배송 결과에는 남는다."""
    client, created, no = run
    before = client.get(f"{ERP}/transport-deliveries").json()["data"]
    assert before == {"sourceOff": None, "rows": []}
    _load_and_depart(client, created, no)
    for seq, body in (
        (1, {"result": "DELIVERED", "receiverName": "공장장 가"}),
        (2, {"result": "FAILED", "failReason": "REFUSED", "note": "인수 거부"}),
    ):
        _post(client, created, f"/dispatches/{no}/stops/{seq}/arrive")
        done = _post(client, created, f"/dispatches/{no}/stops/{seq}/finish", body)
        assert done.status_code == 200, done.text

    rows = client.get(f"{ERP}/transport-deliveries").json()["data"]["rows"]
    got = {r["shipmentOrderNo"]: r for r in rows}
    assert got["SH-O-0005"]["status"] == "DELIVERED"
    assert got["SH-O-0005"]["receiverName"] == "공장장 가"
    assert got["SH-O-0007"]["status"] == "FAILED"
    assert got["SH-O-0007"]["failReason"] == "REFUSED"
    assert got["SH-O-0007"]["vehicleNo"] == "합성80가1234"
    # 실패분은 상차 목록에 없다 — ERP는 두 조회를 함께 읽어야 전모를 안다.
    loads = client.get(f"{ERP}/transport-loads").json()["data"]["rows"]
    assert [r["shipmentOrderNo"] for r in loads] == ["SH-O-0005"]
    # TMS는 ERP를 바꾸지 않는다 — 실패한 지시도 여전히 미출하다.
    orders = client.get(f"{ERP}/shipment-orders").json()["data"]
    assert {o["shipOrderNo"]: o["status"] for o in orders}["SH-O-0007"] == "open"

    # 꺼진 TMS는 '아직 안 갔다'가 아니라 '모른다'다.
    client.patch(
        "/api/v1/core/workspace/modules/tms",
        json={"enabled": False},
        headers=_headers(created),
    )
    off = client.get(f"{ERP}/transport-deliveries").json()["data"]
    assert off == {"sourceOff": "tms", "rows": []}
