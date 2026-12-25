"""TMS-1c: 기준정보 여섯(R-10~R-13) — DSN-23 F01~F05.

공통 엔진이 목록·중복·참조·저장을 맡으므로 여기서 보는 것은 **TMS의 규칙**이다:
용차와 운송사의 짝, 0보다 큰 적재 한도, 권역이 있어야 하는 배송지·운임,
그리고 운임표가 적용일 이력이라는 것(권역·톤수·적용일은 등록 뒤 바꾸지 않는다).
"""

from uuid import uuid4

import pytest

# TMS 시드는 1g에 생긴다. 지연 복사가 끼어들지 않게 '복사 끝'으로 표시한다.
SEEDS = ()
EMPTY_MODULES = ("tms",)

BASE = "/api/v1/tms"
CARRIER = {"code": "CR-01", "name": "합성운수", "erpPartnerCode": "P-TRANS"}
VEHICLE = {
    "vehicleNo": "합성80가1234",
    "ownership": "OWN",
    "tonnage": "5",
    "maxWeightKg": "5000",
    "maxVolumeM3": "20",
}
ZONE = {"code": "Z-01", "name": "수도권"}
POINT = {
    "code": "DP-01",
    "partnerCode": "C-001",
    "name": "합성전자 1공장",
    "address": "합성시 1로 1",
}
RATE = {"tonnage": "5", "baseRate": "150000", "validFrom": "2026-12-01"}


def _headers(created):
    return {"X-CSRF-Token": created["csrfToken"], "Idempotency-Key": uuid4().hex}


def _post(client, created, path, body):
    return client.post(f"{BASE}{path}", json=body, headers=_headers(created))


def _made(client, created, path, body) -> int:
    answer = _post(client, created, path, body)
    assert answer.status_code == 201, answer.text
    return answer.json()["data"]["id"]


def _fields(response) -> dict:
    return response.json()["error"]["details"]["fields"]


@pytest.fixture
def tms(guest_space):
    return guest_space[0], guest_space[1]


def test_a_hired_vehicle_needs_a_carrier(tms):
    """용차면 운송사가 있어야 하고 자차면 없어야 한다(DB CHECK와 같은 규칙)."""
    client, created = tms
    carrier = _made(client, created, "/carriers", CARRIER)
    missing = _post(client, created, "/vehicles", {**VEHICLE, "ownership": "HIRED"})
    assert missing.status_code == 400
    assert "운송사" in _fields(missing)["carrierId"]
    extra = _post(client, created, "/vehicles", {**VEHICLE, "carrierId": carrier})
    assert extra.status_code == 400
    assert "자차" in _fields(extra)["carrierId"]
    unknown = _post(
        client,
        created,
        "/vehicles",
        {**VEHICLE, "ownership": "HIRED", "carrierId": carrier + 9000},
    )
    assert unknown.status_code == 400
    ok = _post(
        client,
        created,
        "/vehicles",
        {**VEHICLE, "ownership": "HIRED", "carrierId": carrier},
    )
    assert ok.status_code == 201, ok.text
    assert ok.json()["data"]["carrierId"] == carrier


def test_b_load_limits_must_be_positive(tms):
    """0은 글자 모양으로 못 거른다 — 규칙 검사가 막는다."""
    client, created = tms
    zero = _post(client, created, "/vehicles", {**VEHICLE, "tonnage": "0"})
    assert zero.status_code == 400 and "0보다" in _fields(zero)["tonnage"]
    empty = _post(client, created, "/vehicles", {**VEHICLE, "maxWeightKg": "0.0"})
    assert empty.status_code == 400 and "maxWeightKg" in _fields(empty)
    minus = _post(client, created, "/vehicles", {**VEHICLE, "tonnage": "-1"})
    assert minus.status_code == 400  # 모양부터 틀렸다(본문 검사)


def test_c_vehicle_no_is_unique_and_blocks_carrier_delete(tms):
    """차량 번호는 공간 안에서 유일하고, 차량이 걸린 운송사는 지울 수 없다."""
    client, created = tms
    carrier = _made(client, created, "/carriers", CARRIER)
    _made(
        client,
        created,
        "/vehicles",
        {**VEHICLE, "ownership": "HIRED", "carrierId": carrier},
    )
    again = _post(
        client,
        created,
        "/vehicles",
        {**VEHICLE, "ownership": "HIRED", "carrierId": carrier},
    )
    assert again.status_code == 400 and "vehicleNo" in _fields(again)
    blocked = client.delete(f"{BASE}/carriers/{carrier}", headers=_headers(created))
    assert blocked.status_code == 409
    assert blocked.json()["error"]["details"]["reason"] == "REFERENCED_BY_OTHERS"


def test_d_driver_without_a_carrier_is_ours(tms):
    """소속을 비우면 자사 기사다. 없는 운송사는 거부한다."""
    client, created = tms
    mine = _post(client, created, "/drivers", {"code": "DR-01", "name": "기사 가"})
    assert mine.status_code == 201, mine.text
    assert mine.json()["data"]["carrierId"] is None
    unknown = _post(
        client,
        created,
        "/drivers",
        {"code": "DR-02", "name": "기사 나", "carrierId": 9999},
    )
    assert unknown.status_code == 400 and "carrierId" in _fields(unknown)


def test_e_blank_optional_box_is_none(tms):
    """선택 입력을 비우면 화면이 빈 글자를 보낸다. 빈 칸은 빈 글자가 아니라 '없음'이다."""
    client, created = tms
    made = _post(
        client,
        created,
        "/carriers",
        {**CARRIER, "phone": "", "erpPartnerCode": ""},
    )
    assert made.status_code == 201, made.text
    assert made.json()["data"]["phone"] is None
    assert made.json()["data"]["erpPartnerCode"] is None
    cleared = client.patch(
        f"{BASE}/carriers/{made.json()['data']['id']}",
        json={"erpPartnerCode": ""},
        headers=_headers(created),
    )
    assert cleared.status_code == 200
    assert cleared.json()["data"]["erpPartnerCode"] is None


def test_f_delivery_point_needs_a_zone(tms):
    """배송지는 권역이 있어야 하고, 쓰이는 권역은 지울 수 없다."""
    client, created = tms
    zone = _made(client, created, "/zones", ZONE)
    unknown = _post(
        client, created, "/delivery-points", {**POINT, "zoneId": zone + 500}
    )
    assert unknown.status_code == 400 and "zoneId" in _fields(unknown)
    made = _post(client, created, "/delivery-points", {**POINT, "zoneId": zone})
    assert made.status_code == 201, made.text
    assert made.json()["data"]["unloadNote"] is None
    blocked = client.delete(f"{BASE}/zones/{zone}", headers=_headers(created))
    assert blocked.status_code == 409


def test_g_freight_rate_is_a_history(tms):
    """같은 권역·톤수·적용일은 한 줄뿐이고, 그 셋은 등록 뒤 바꾸지 않는다."""
    client, created = tms
    zone = _made(client, created, "/zones", ZONE)
    first = _made(client, created, "/freight-rates", {**RATE, "zoneId": zone})
    same = _post(client, created, "/freight-rates", {**RATE, "zoneId": zone})
    assert same.status_code == 400 and "validFrom" in _fields(same)
    later = _post(
        client,
        created,
        "/freight-rates",
        {**RATE, "zoneId": zone, "validFrom": "2027-01-01", "baseRate": "160000"},
    )
    assert later.status_code == 201, later.text
    # 키를 고치려 들면 본문 자체를 받지 않는다(extra="forbid").
    moved = client.patch(
        f"{BASE}/freight-rates/{first}",
        json={"validFrom": "2026-11-01"},
        headers=_headers(created),
    )
    assert moved.status_code == 400
    raised = client.patch(
        f"{BASE}/freight-rates/{first}",
        json={"baseRate": "155000"},
        headers=_headers(created),
    )
    assert (
        raised.status_code == 200 and raised.json()["data"]["baseRate"] == "155000.00"
    )
    listed = client.get(f"{BASE}/freight-rates").json()
    assert listed["page"]["total"] == 2
    # 최신 적용일이 먼저다.
    assert [r["validFrom"] for r in listed["data"]] == ["2027-01-01", "2026-12-01"]


def test_h_active_filter_and_module_off(tms):
    """'사용 중만' 조건이 걸리고, TMS를 끄면 조회부터 막힌다."""
    client, created = tms
    _made(client, created, "/carriers", CARRIER)
    retired = _made(
        client,
        created,
        "/carriers",
        {"code": "CR-02", "name": "옛 운수", "isActive": False},
    )
    assert client.get(f"{BASE}/carriers").json()["page"]["total"] == 2
    only = client.get(f"{BASE}/carriers?active=true").json()
    assert [row["id"] for row in only["data"]] != [retired]
    assert only["page"]["total"] == 1
    client.patch(
        "/api/v1/core/workspace/modules/tms",
        json={"enabled": False},
        headers=_headers(created),
    )
    off = client.get(f"{BASE}/carriers")
    assert off.status_code == 409
    assert off.json()["error"]["details"]["reason"] == "MODULE_DISABLED"
