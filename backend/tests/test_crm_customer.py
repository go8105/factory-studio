"""CRM-1c: 영업 담당자·잠재 고객·고객사 (DSN-25 F01~F06, 화면 CR-10·CR-02·CR-03).

**전환이 곧 고객사 생성이다** — 자격을 확인한 리드를 전환하면 고객사와 주 담당자가 함께
생기고 리드가 닫힌다. 닫힌 리드는 고치지 않는다.
"""

from uuid import uuid4

import pytest

SEEDS = ()
# CRM 시드는 1f에 생긴다. 이 검사는 빈 대장에서 시작한다.
EMPTY_MODULES = ("crm",)

BASE = "/api/v1/crm"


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


@pytest.fixture
def rep(space):
    client, created = space
    made = _made(
        client,
        created,
        "/sales-reps",
        {"code": "R-001", "name": "영업 가", "hrEmployeeCode": "E-001"},
    )
    return client, created, made["id"]


@pytest.fixture
def qualified(rep):
    """자격 확인까지 온 리드. 전환 직전 상태다."""
    client, created, rep_id = rep
    lead = _made(
        client,
        created,
        "/leads",
        {
            "companyName": "합성전자",
            "contactName": "김담당",
            "phone": "02-000-0001",
            "email": "sales@example.test",
            "source": "EXHIBITION",
            "interest": "커넥터 C100",
            "repId": rep_id,
        },
    )
    for to in ("CONTACTED", "QUALIFIED"):
        answer = _post(client, created, f"/leads/{lead['id']}/move", {"to": to})
        assert answer.status_code == 200, answer.text
    return client, created, rep_id, lead["id"]


def test_a_lead_number_comes_from_the_server(rep):
    """리드 번호는 서버가 센다. 같은 날 둘을 만들면 이어서 매긴다."""
    client, created, _rep_id = rep
    first = _made(
        client,
        created,
        "/leads",
        {"companyName": "가나전자", "contactName": "이담당", "source": "WEB"},
    )
    second = _made(
        client,
        created,
        "/leads",
        {"companyName": "다라산업", "contactName": "박담당", "source": "COLD"},
    )
    assert first["leadNo"].startswith("LD-")
    assert second["leadNo"][-3:] == "002"
    assert first["status"] == "NEW" and first["closedAt"] is None


def test_b_disqualifying_needs_a_reason_and_closes_the_lead(rep):
    """실격은 사유가 필요하고, 닫힌 리드는 고치지 않는다."""
    client, created, _ = rep
    lead = _made(
        client,
        created,
        "/leads",
        {"companyName": "마바상사", "contactName": "최담당", "source": "COLD"},
    )
    blank = _post(client, created, f"/leads/{lead['id']}/move", {"to": "DISQUALIFIED"})
    assert blank.status_code == 400
    assert "reason" in blank.json()["error"]["details"]["fields"]

    done = _post(
        client,
        created,
        f"/leads/{lead['id']}/move",
        {"to": "DISQUALIFIED", "reason": "예산 없음"},
    )
    assert done.status_code == 200, done.text
    assert done.json()["data"]["status"] == "DISQUALIFIED"
    assert done.json()["data"]["closedAt"]

    answer = _patch(client, created, f"/leads/{lead['id']}", {"interest": "다시"})
    assert answer.status_code == 409
    assert answer.json()["error"]["details"]["reason"] == "LEAD_CLOSED"


def test_c_only_qualified_leads_convert(rep):
    """자격을 확인하기 전에는 전환하지 못한다."""
    client, created, _ = rep
    lead = _made(
        client,
        created,
        "/leads",
        {"companyName": "사아전자", "contactName": "정담당", "source": "WEB"},
    )
    answer = _post(client, created, f"/leads/{lead['id']}/convert", {"code": "A-001"})
    assert answer.status_code == 409
    assert answer.json()["error"]["details"]["reason"] == "LEAD_NOT_QUALIFIED"


def test_d_converting_creates_the_account_and_its_primary_contact(qualified):
    """전환 한 번에 고객사·주 담당자가 생기고 리드가 닫힌다 — 연락처를 다시 적지 않는다."""
    client, created, rep_id, lead_id = qualified
    done = _made(
        client,
        created,
        f"/leads/{lead_id}/convert",
        {"code": "A-001", "industry": "전자부품"},
    )
    assert done["status"] == "CONVERTED" and done["accountCode"] == "A-001"

    accounts = _rows(client, "/accounts?limit=50")
    account = next(a for a in accounts if a["code"] == "A-001")
    # 이름·담당은 리드에서 그대로 이어진다.
    assert account["name"] == "합성전자" and account["repId"] == rep_id
    assert account["industry"] == "전자부품"
    # ERP 거래처는 아직 없다 — ERP가 가져가야 붙는다(Q1).
    assert account["erpPartnerCode"] is None

    contacts = _rows(client, f"/accounts/{account['id']}/contacts")
    assert len(contacts) == 1
    assert contacts[0]["name"] == "김담당" and contacts[0]["isPrimary"] is True
    assert contacts[0]["phone"] == "02-000-0001"

    # 같은 리드를 또 전환하지 못한다.
    again = _post(client, created, f"/leads/{lead_id}/convert", {"code": "A-002"})
    assert again.status_code == 409


def test_e_account_code_must_be_free(qualified):
    """이미 쓰는 고객사 코드로는 전환하지 못한다."""
    client, created, _, lead_id = qualified
    _made(client, created, "/accounts", {"code": "A-001", "name": "먼저 만든 곳"})
    answer = _post(client, created, f"/leads/{lead_id}/convert", {"code": "A-001"})
    assert answer.status_code == 400
    assert "code" in answer.json()["error"]["details"]["fields"]


def test_f_primary_contact_is_one_per_account(rep):
    """주 담당자는 하나다. 새로 세우면 기존 주 담당이 일반으로 내려온다."""
    client, created, _ = rep
    account = _made(
        client, created, "/accounts", {"code": "A-010", "name": "고객사 가"}
    )
    first = _made(
        client,
        created,
        f"/accounts/{account['id']}/contacts",
        {"name": "첫 담당", "isPrimary": True},
    )
    assert first[0]["isPrimary"] is True

    after = _made(
        client,
        created,
        f"/accounts/{account['id']}/contacts",
        {"name": "둘째 담당", "title": "구매팀장", "isPrimary": True},
    )
    primary = [c for c in after if c["isPrimary"]]
    assert len(primary) == 1 and primary[0]["name"] == "둘째 담당"

    # 다시 첫 담당을 올려도 하나로 유지된다.
    back = _patch(client, created, f"/contacts/{after[-1]['id']}", {"isPrimary": True})
    assert back.status_code == 200, back.text
    assert len([c for c in back.json()["data"] if c["isPrimary"]]) == 1


def test_g_reps_in_use_are_not_deleted(rep):
    """고객사가 걸린 담당자는 지우지 못한다 — 사용 안 함으로 바꾼다."""
    client, created, rep_id = rep
    _made(
        client,
        created,
        "/accounts",
        {"code": "A-020", "name": "고객사 나", "repId": rep_id},
    )
    answer = client.delete(f"{BASE}/sales-reps/{rep_id}", headers=_headers(created))
    assert answer.status_code == 409

    off = _patch(client, created, f"/sales-reps/{rep_id}", {"isActive": False})
    assert off.status_code == 200, off.text
    assert off.json()["data"]["isActive"] is False
