"""SCM-1c: 계획 품목·공급처 품목 (DSN-26 F01~F03, 화면 SC-09·SC-10).

**SCM은 품목도 거래처도 만들지 않는다**(Q1). 코드는 MES 품목·ERP 거래처의 스냅샷이라
그쪽에 없는 코드는 받지 않고, 단위가 어긋나면 막는다 — 수요·능력·재고를 같은 잣대로 더하려면
단위가 하나여야 한다.
"""

from uuid import uuid4

import pytest

# 품목·거래처를 고르려면 MES·ERP 시드가 있어야 한다. SCM 시드는 1f에 생긴다.
SEEDS = ("mes", "erp")
EMPTY_MODULES = ("scm",)

BASE = "/api/v1/scm"
FROM = "2027-01-01"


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


def _patch(client, created, path, body):
    return client.patch(f"{BASE}{path}", json=body, headers=_headers(created))


def _rows(client, path):
    return client.get(f"{BASE}{path}").json()["data"]


def _first_item(client):
    found = _rows(client, "/item-candidates")
    assert found["sourceOff"] is False
    return found["rows"][0]


def _first_partner(client):
    found = _rows(client, "/partner-candidates")
    assert found["sourceOff"] is False
    return found["rows"][0]


def _plan(client, created, item, **extra):
    body = {
        "itemCode": item["itemCode"],
        "itemName": item["name"],
        "unit": item["baseUnit"],
        "leadTimeDays": 30,
        **extra,
    }
    return _post(client, created, "/plan-items", body)


def test_a_candidates_come_from_mes_and_erp(space):
    """고를 것은 남이 가진다 — SCM은 품목도 거래처도 만들지 않는다."""
    client, _ = space
    items = _rows(client, "/item-candidates")
    partners = _rows(client, "/partner-candidates")
    assert items["sourceOff"] is False and items["rows"]
    assert partners["sourceOff"] is False and partners["rows"]
    assert {"itemCode", "name", "baseUnit"} <= set(items["rows"][0])
    assert {"partnerCode", "partnerName"} <= set(partners["rows"][0])


def test_b_plan_item_needs_a_real_item_code(space):
    """MES에 없는 코드는 받지 않는다 — 나중에 실적과 영영 맞대지 못한다."""
    client, created = space
    answer = _plan(
        client, created, {"itemCode": "NO-SUCH", "name": "없는 품목", "baseUnit": "EA"}
    )
    assert answer.status_code == 400, answer.text
    assert "itemCode" in answer.json()["error"]["details"]["fields"]


def test_c_plan_item_keeps_the_mes_unit(space):
    """단위가 어긋나면 수요·능력·재고가 서로 다른 잣대로 더해진다."""
    client, created = space
    item = _first_item(client)
    answer = _plan(client, created, {**item, "baseUnit": "X"})
    assert answer.status_code == 400, answer.text
    assert item["baseUnit"] in answer.json()["error"]["details"]["fields"]["unit"]


def test_d_plan_item_is_one_per_item(space):
    """같은 품목을 두 번 계획하지 않는다."""
    client, created = space
    item = _first_item(client)
    assert _plan(client, created, item).status_code == 201
    again = _plan(client, created, item)
    assert again.status_code == 400
    assert "itemCode" in again.json()["error"]["details"]["fields"]


def test_e_planned_filter_hides_the_rest(space):
    """계획 대상만 보는 것이 기본 쓰임이다."""
    client, created = space
    item = _first_item(client)
    row = _made(
        client,
        created,
        "/plan-items",
        {
            "itemCode": item["itemCode"],
            "itemName": item["name"],
            "unit": item["baseUnit"],
            "leadTimeDays": 14,
            "isPlanned": False,
            "methodPref": "MA",
            "serviceLevel": "0.9",
        },
    )
    assert row["isPlanned"] is False and row["methodPref"] == "MA"
    assert _rows(client, "/plan-items?planned=true") == []
    assert len(_rows(client, "/plan-items?planned=false")) == 1


def test_f_supplier_shares_may_not_pass_100(space):
    """나눠 줄 물량보다 더 나눌 수는 없다. 모자란 것은 막지 않는다 — 더해 가는 중일 수 있다."""
    client, created = space
    item = _first_item(client)
    partners = _rows(client, "/partner-candidates")["rows"]
    assert len(partners) >= 2, "시드에 매입처가 둘 이상 있다"

    def share(partner, pct, priority=1):
        return _post(
            client,
            created,
            "/supplier-items",
            {
                "itemCode": item["itemCode"],
                "partnerCode": partner["partnerCode"],
                "priority": priority,
                "sharePct": pct,
                "contractLeadTimeDays": 20,
                "validFrom": FROM,
            },
        )

    assert share(partners[0], "60").status_code == 201
    # 60%만 채운 상태로 저장되어 있다 — 100에 모자란 것은 거절하지 않는다.
    assert len(_rows(client, "/supplier-items")) == 1
    over = share(partners[1], "50", priority=2)
    assert over.status_code == 400, over.text
    assert "60" in over.json()["error"]["details"]["fields"]["sharePct"]
    assert share(partners[1], "40", priority=2).status_code == 201


def test_g_supplier_must_be_an_erp_purchaser(space):
    """ERP 매입처가 아닌 코드는 받지 않는다."""
    client, created = space
    item = _first_item(client)
    answer = _post(
        client,
        created,
        "/supplier-items",
        {
            "itemCode": item["itemCode"],
            "partnerCode": "NO-SUCH",
            "sharePct": "100",
            "contractLeadTimeDays": 20,
            "validFrom": FROM,
        },
    )
    assert answer.status_code == 400, answer.text
    assert "partnerCode" in answer.json()["error"]["details"]["fields"]


def test_h_same_supplier_twice_on_one_day_is_refused(space):
    """같은 품목·적용일에 같은 공급처를 두 번 적지 않는다."""
    client, created = space
    item, partner = _first_item(client), _first_partner(client)
    body = {
        "itemCode": item["itemCode"],
        "partnerCode": partner["partnerCode"],
        "sharePct": "50",
        "contractLeadTimeDays": 20,
        "validFrom": FROM,
    }
    assert _post(client, created, "/supplier-items", body).status_code == 201
    again = _post(client, created, "/supplier-items", body)
    assert again.status_code == 400
    assert "partnerCode" in again.json()["error"]["details"]["fields"]
    # 적용일이 다르면 이력이라 받는다.
    later = {**body, "validFrom": "2027-07-01"}
    assert _post(client, created, "/supplier-items", later).status_code == 201


def test_i_updating_a_share_counts_the_others_not_itself(space):
    """고칠 때 자기 몫을 두 번 세면 멀쩡한 수정이 막힌다."""
    client, created = space
    item, partner = _first_item(client), _first_partner(client)
    made = _made(
        client,
        created,
        "/supplier-items",
        {
            "itemCode": item["itemCode"],
            "partnerCode": partner["partnerCode"],
            "sharePct": "60",
            "contractLeadTimeDays": 20,
            "validFrom": FROM,
        },
    )
    answer = _patch(
        client, created, f"/supplier-items/{made['id']}", {"sharePct": "100"}
    )
    assert answer.status_code == 200, answer.text
    assert answer.json()["data"]["sharePct"] == "100.00"
