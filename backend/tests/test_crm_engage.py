"""CRM-1e: 영업 활동·할 일·고객 문의·캠페인 (DSN-25 F21·F22·F31·F32·F41·F42·Q4·Q5).

**활동은 어딘가에 걸려야 한다**(고객사·기회·리드 중 하나 이상). 문의는 접수 → 답변 → 종결이고,
**품질 문의만 접수 상태에서** QMS로 넘긴다 — 답변이 달린 채로는 전환 상태가 성립하지 않는다.
"""

from uuid import uuid4

import pytest

SEEDS = ()
# CRM 시드는 1f에 생긴다. 이 검사는 빈 대장에서 시작한다.
EMPTY_MODULES = ("crm",)

BASE = "/api/v1/crm"
WHEN = "2026-12-30T01:00:00Z"
DUE = "2027-01-15"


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


@pytest.fixture
def basics(space):
    """담당자·고객사 하나씩."""
    client, created = space
    rep = _made(client, created, "/sales-reps", {"code": "R-001", "name": "영업 가"})
    account = _made(client, created, "/accounts", {"code": "A-001", "name": "합성전자"})
    return client, created, rep["id"], account["id"]


def test_a_activity_must_hang_on_something(basics):
    """아무 데도 안 걸린 활동은 나중에 찾을 수 없다 — 그래서 막는다."""
    client, created, rep_id, account_id = basics
    loose = _post(
        client,
        created,
        "/activities",
        {
            "kind": "CALL",
            "subject": "첫 통화",
            "repId": rep_id,
            "occurredAt": WHEN,
        },
    )
    assert loose.status_code == 400
    assert "accountId" in loose.json()["error"]["details"]["fields"]

    made = _made(
        client,
        created,
        "/activities",
        {
            "kind": "VISIT",
            "subject": "본사 방문",
            "note": "라인 견학",
            "repId": rep_id,
            "accountId": account_id,
            "occurredAt": WHEN,
        },
    )
    assert made["accountCode"] == "A-001" and made["repName"] == "영업 가"

    # 잘못 적은 활동은 지운다 — 기록이지 전표가 아니다.
    answer = client.delete(f"{BASE}/activities/{made['id']}", headers=_headers(created))
    assert answer.status_code == 204
    assert _rows(client, "/activities") == []


def test_b_tasks_finish_and_can_be_undone(basics):
    """끝낸 할 일은 되돌릴 수 있지만 **취소는 되돌리지 않는다.**"""
    client, created, rep_id, account_id = basics
    rows = _made(
        client,
        created,
        "/tasks",
        {"title": "견적 회신", "dueOn": DUE, "repId": rep_id, "accountId": account_id},
    )
    task = rows[0]
    assert task["status"] == "OPEN" and task["doneAt"] is None

    done = _post(client, created, f"/tasks/{task['id']}/move", {"to": "DONE"})
    assert done.status_code == 200, done.text
    assert done.json()["data"][0]["doneAt"]

    back = _post(client, created, f"/tasks/{task['id']}/move", {"to": "OPEN"})
    assert back.status_code == 200, back.text
    assert back.json()["data"][0]["doneAt"] is None

    cancelled = _post(client, created, f"/tasks/{task['id']}/move", {"to": "CANCELLED"})
    assert cancelled.status_code == 200, cancelled.text
    again = _post(client, created, f"/tasks/{task['id']}/move", {"to": "OPEN"})
    assert again.status_code == 409
    assert again.json()["error"]["details"]["reason"] == "TASK_MOVE_NOT_ALLOWED"


def test_c_inquiry_goes_open_answered_closed(basics):
    """접수 → 답변 → 종결. 답변 전에는 종결하지 못한다."""
    client, created, _, account_id = basics
    inquiry = _made(
        client,
        created,
        "/inquiries",
        {
            "accountId": account_id,
            "kind": "DELIVERY",
            "subject": "납기 문의",
            "content": "언제 나가나요?",
        },
    )
    assert inquiry["inquiryNo"].startswith("INQ-") and inquiry["status"] == "OPEN"

    early = _post(client, created, f"/inquiries/{inquiry['id']}/close")
    assert early.status_code == 409
    assert early.json()["error"]["details"]["reason"] == "NOT_ANSWERED"

    answered = _post(
        client,
        created,
        f"/inquiries/{inquiry['id']}/answer",
        {"answer": "다음 주 화요일 출하 예정입니다."},
    )
    assert answered.status_code == 200, answered.text
    assert answered.json()["data"]["status"] == "ANSWERED"

    closed = _post(client, created, f"/inquiries/{inquiry['id']}/close")
    assert closed.status_code == 200, closed.text
    assert closed.json()["data"]["status"] == "CLOSED"
    assert closed.json()["data"]["closedAt"]


def test_d_only_open_quality_inquiries_go_to_qms(basics):
    """품질 문의만, 그리고 **접수 상태에서만** 넘긴다(Q4)."""
    client, created, _, account_id = basics
    plain = _made(
        client,
        created,
        "/inquiries",
        {
            "accountId": account_id,
            "kind": "QUOTE",
            "subject": "견적 문의",
            "content": "단가를 알고 싶습니다.",
        },
    )
    answer = _post(client, created, f"/inquiries/{plain['id']}/transfer")
    assert answer.status_code == 409
    assert answer.json()["error"]["details"]["reason"] == "NOT_QUALITY"

    quality = _made(
        client,
        created,
        "/inquiries",
        {
            "accountId": account_id,
            "kind": "QUALITY",
            "subject": "치수 불량",
            "content": "핀 간격이 규격을 벗어납니다.",
            "itemCode": "FG-C100",
            "lotNo": "LT-0001",
        },
    )
    _post(
        client,
        created,
        f"/inquiries/{quality['id']}/answer",
        {"answer": "확인 중입니다."},
    )
    # 답변한 문의는 CRM이 이미 처리한 것이다 — DB도 그렇게 막는다.
    late = _post(client, created, f"/inquiries/{quality['id']}/transfer")
    assert late.status_code == 409
    assert late.json()["error"]["details"]["reason"] == "NOT_OPEN"

    fresh = _made(
        client,
        created,
        "/inquiries",
        {
            "accountId": account_id,
            "kind": "QUALITY",
            "subject": "표면 긁힘",
            "content": "도금 면에 흠이 있습니다.",
            "lotNo": "LT-0002",
        },
    )
    done = _post(client, created, f"/inquiries/{fresh['id']}/transfer")
    assert done.status_code == 200, done.text
    body = done.json()["data"]
    assert body["status"] == "TRANSFERRED" and body["closedAt"]
    assert body["answer"] is None


def test_e_campaign_performance_is_counted_not_stored(basics):
    """성과는 볼 때마다 센다. **리드가 없으면 전환율은 0%가 아니라 '없음'이다.**"""
    client, created, rep_id, account_id = basics
    campaign = _made(
        client,
        created,
        "/campaigns",
        {
            "code": "CP-2027",
            "name": "2027 전시회",
            "kind": "EXHIBITION",
            "startOn": "2027-01-10",
            "budget": "5000000",
        },
    )
    empty = _rows(client, f"/campaigns/{campaign['id']}/performance")
    assert empty["leadCount"] == 0 and empty["conversionRate"] is None
    assert empty["wonAmount"] == "0"

    for index in range(2):
        _made(
            client,
            created,
            "/leads",
            {
                "companyName": f"방문사 {index}",
                "contactName": "담당",
                "source": "EXHIBITION",
                "campaignId": campaign["id"],
                "repId": rep_id,
            },
        )
    leads = _rows(client, "/leads")
    for to in ("CONTACTED", "QUALIFIED"):
        _post(client, created, f"/leads/{leads[0]['id']}/move", {"to": to})
    _made(client, created, f"/leads/{leads[0]['id']}/convert", {"code": "A-900"})

    found = _rows(client, f"/campaigns/{campaign['id']}/performance")
    assert found["leadCount"] == 2 and found["convertedCount"] == 1
    assert found["conversionRate"] == 50.0
    assert found["opportunityCount"] == 0

    opp = _made(
        client,
        created,
        "/opportunities",
        {
            "accountId": account_id,
            "title": "전시회 기회",
            "repId": rep_id,
            "amount": "3000000",
            "expectedCloseOn": "2027-06-30",
            "campaignId": campaign["id"],
        },
    )
    _post(
        client,
        created,
        f"/opportunities/{opp['oppNo']}/move",
        {"to": "WON", "erpOrderNo": "SO-9001"},
    )
    won = _rows(client, f"/campaigns/{campaign['id']}/performance")
    assert won["opportunityCount"] == 1 and won["wonAmount"] == "3000000.00"


def test_f_campaigns_in_use_are_not_deleted(basics):
    """리드가 걸린 캠페인은 지우지 못한다."""
    client, created, rep_id, _ = basics
    campaign = _made(
        client,
        created,
        "/campaigns",
        {"code": "CP-WEB", "name": "웹 유입", "kind": "WEB", "startOn": "2027-01-01"},
    )
    _made(
        client,
        created,
        "/leads",
        {
            "companyName": "웹 방문사",
            "contactName": "담당",
            "source": "WEB",
            "campaignId": campaign["id"],
            "repId": rep_id,
        },
    )
    answer = client.delete(
        f"{BASE}/campaigns/{campaign['id']}", headers=_headers(created)
    )
    assert answer.status_code == 409
