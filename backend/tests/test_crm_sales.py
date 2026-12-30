"""CRM-1d: 영업 기회와 파이프라인 (DSN-25 F11~F16·Q2·Q3, 화면 CR-04·CR-05).

**단계를 옮기면 확률이 그 단계의 기본값으로 돌아간다.** 수주는 ERP 수주 번호가, 실주는 사유가
있어야 한다. 견적 요청은 견적 단계에서만, 기회당 열린 것 하나이고 품목은 그때의 스냅샷이다.
"""

from uuid import uuid4

import pytest

SEEDS = ()
# CRM 시드는 1f에 생긴다. 이 검사는 빈 대장에서 시작한다.
EMPTY_MODULES = ("crm",)

BASE = "/api/v1/crm"
CLOSE_ON = "2027-03-31"


@pytest.fixture
def space(guest_space):
    return guest_space[0], guest_space[1]


def _headers(created):
    return {"X-CSRF-Token": created["csrfToken"], "Idempotency-Key": uuid4().hex}


def _post(client, created, path, body=None):
    return client.post(f"{BASE}{path}", json=body, headers=_headers(created))


def _made(client, created, path, body=None):
    answer = _post(client, created, path, body)
    assert answer.status_code == 201, answer.text
    return answer.json()["data"]


def _rows(client, path):
    return client.get(f"{BASE}{path}").json()["data"]


def _move(client, created, no, to, **values):
    return _post(client, created, f"/opportunities/{no}/move", {"to": to, **values})


@pytest.fixture
def opportunity(space):
    """고객사·담당자와 발굴 단계 기회 하나."""
    client, created = space
    rep = _made(client, created, "/sales-reps", {"code": "R-001", "name": "영업 가"})
    account = _made(client, created, "/accounts", {"code": "A-001", "name": "합성전자"})
    opp = _made(
        client,
        created,
        "/opportunities",
        {
            "accountId": account["id"],
            "title": "커넥터 연간 계약",
            "repId": rep["id"],
            "amount": "12000000",
            "expectedCloseOn": CLOSE_ON,
        },
    )
    return client, created, opp["oppNo"]


def test_a_new_opportunity_starts_at_discovery_with_its_history(opportunity):
    """늘 발굴에서 시작하고 첫 단계 이력이 함께 남는다 — 정체 기간의 출발점이다."""
    client, _, no = opportunity
    found = _rows(client, f"/opportunities/{no}")
    assert found["stage"] == "DISCOVERY" and found["probability"] == 10
    assert found["oppNo"].startswith("OPP-")
    assert len(found["history"]) == 1
    assert found["history"][0]["fromStage"] is None
    assert found["history"][0]["toStage"] == "DISCOVERY"


def test_b_moving_a_stage_resets_the_probability(opportunity):
    """조정한 확률은 단계를 옮기면 그 단계의 기본값으로 돌아간다(Q3)."""
    client, created, no = opportunity
    tuned = client.patch(
        f"{BASE}/opportunities/{no}",
        json={"probability": 35},
        headers=_headers(created),
    )
    assert tuned.status_code == 200, tuned.text
    assert tuned.json()["data"]["probability"] == 35

    moved = _move(client, created, no, "QUALIFY")
    assert moved.status_code == 200, moved.text
    # 발굴에서 조정해 둔 35는 사라지고 자격 기본값 20이 된다.
    assert moved.json()["data"]["probability"] == 20

    found = _rows(client, f"/opportunities/{no}")
    assert [h["toStage"] for h in found["history"]] == ["DISCOVERY", "QUALIFY"]
    assert found["history"][1]["fromStage"] == "DISCOVERY"


def test_c_winning_needs_an_erp_order_number(opportunity):
    """수주는 ERP 수주 번호가 있어야 성립한다. 같은 번호를 두 기회에 붙이지 못한다."""
    client, created, no = opportunity
    blank = _move(client, created, no, "WON")
    assert blank.status_code == 400
    assert "erpOrderNo" in blank.json()["error"]["details"]["fields"]

    done = _move(client, created, no, "WON", erpOrderNo="SO-0001")
    assert done.status_code == 200, done.text
    body = done.json()["data"]
    assert body["stage"] == "WON" and body["probability"] == 100
    assert body["erpOrderNo"] == "SO-0001" and body["closedAt"]

    # 닫힌 기회는 더 움직이지 않는다.
    again = _move(client, created, no, "NEGOTIATION")
    assert again.status_code == 409
    assert again.json()["error"]["details"]["reason"] == "OPPORTUNITY_CLOSED"


def test_d_losing_needs_a_reason(opportunity):
    """실주는 사유를 고른다. 경쟁사는 선택이다."""
    client, created, no = opportunity
    blank = _move(client, created, no, "LOST")
    assert blank.status_code == 400
    assert "lostReason" in blank.json()["error"]["details"]["fields"]

    done = _move(client, created, no, "LOST", lostReason="PRICE", competitor="경쟁 가")
    assert done.status_code == 200, done.text
    body = done.json()["data"]
    assert body["stage"] == "LOST" and body["probability"] == 0
    assert body["lostReason"] == "PRICE" and body["competitor"] == "경쟁 가"


def test_e_quote_request_only_in_the_quote_stage(opportunity):
    """견적 요청은 견적 단계에서만, 품목이 있어야 하고, 기회당 열린 것 하나다."""
    client, created, no = opportunity
    early = _post(client, created, f"/opportunities/{no}/quote-requests", {})
    assert early.status_code == 409
    assert early.json()["error"]["details"]["reason"] == "NOT_QUOTE_STAGE"

    for to in ("QUALIFY", "PROPOSAL", "QUOTE"):
        assert _move(client, created, no, to).status_code == 200

    empty = _post(client, created, f"/opportunities/{no}/quote-requests", {})
    assert empty.status_code == 409
    assert empty.json()["error"]["details"]["reason"] == "NO_ITEMS"

    _made(
        client,
        created,
        f"/opportunities/{no}/items",
        {
            "itemCode": "FG-C100",
            "itemName": "커넥터 C100",
            "qty": "1000",
            "targetPrice": "800",
        },
    )
    made = _made(client, created, f"/opportunities/{no}/quote-requests", {})
    assert made[0]["status"] == "OPEN" and made[0]["lineCount"] == 1

    second = _post(client, created, f"/opportunities/{no}/quote-requests", {})
    assert second.status_code == 409
    assert second.json()["error"]["details"]["reason"] == "REQUEST_ALREADY_OPEN"


def test_f_the_request_keeps_its_own_item_snapshot(opportunity):
    """요청 뒤에 기회 품목을 고쳐도 이미 나간 요청은 움직이지 않는다."""
    client, created, no = opportunity
    for to in ("QUALIFY", "PROPOSAL", "QUOTE"):
        _move(client, created, no, to)
    items = _made(
        client,
        created,
        f"/opportunities/{no}/items",
        {"itemCode": "FG-C100", "itemName": "커넥터 C100", "qty": "1000"},
    )
    _made(client, created, f"/opportunities/{no}/quote-requests", {})

    changed = client.patch(
        f"{BASE}/opportunity-items/{items[0]['id']}",
        json={"qty": "2000"},
        headers=_headers(created),
    )
    assert changed.status_code == 200, changed.text

    # 요청은 그대로 1,000이다 — ERP가 가져갈 것이 흔들리지 않는다.
    taken = _rows(client, "/opportunities/" + no)["requests"]
    assert taken[0]["lineCount"] == 1
    cancelled = _post(client, created, f"/quote-requests/{taken[0]['id']}/cancel")
    assert cancelled.status_code == 200, cancelled.text
    assert cancelled.json()["data"][0]["status"] == "CANCELLED"
    # 취소하면 다시 요청할 수 있다.
    assert (
        _post(client, created, f"/opportunities/{no}/quote-requests", {}).status_code
        == 201
    )


def test_g_the_same_item_goes_in_once(opportunity):
    """같은 품목을 두 줄로 넣지 않는다 — 수량을 고친다."""
    client, created, no = opportunity
    _made(
        client,
        created,
        f"/opportunities/{no}/items",
        {"itemCode": "FG-C100", "itemName": "커넥터 C100", "qty": "10"},
    )
    answer = _post(
        client,
        created,
        f"/opportunities/{no}/items",
        {"itemCode": "FG-C100", "itemName": "커넥터 C100", "qty": "5"},
    )
    assert answer.status_code == 400
    assert "itemCode" in answer.json()["error"]["details"]["fields"]


def test_h_pipeline_holds_only_open_stages(opportunity):
    """칸반은 열린 다섯 단계만 세운다. 닫힌 기회는 빠진다."""
    client, created, no = opportunity
    found = _rows(client, "/pipeline")
    assert [s["stage"] for s in found["stages"]] == [
        "DISCOVERY",
        "QUALIFY",
        "PROPOSAL",
        "QUOTE",
        "NEGOTIATION",
    ]
    assert len(found["stages"][0]["rows"]) == 1
    # 방금 만든 기회는 아직 정체가 아니다.
    assert found["stages"][0]["rows"][0]["stale"] is False
    assert found["staleDays"] == 30

    _move(client, created, no, "LOST", lostReason="CANCELLED")
    after = _rows(client, "/pipeline")
    assert all(not stage["rows"] for stage in after["stages"])
