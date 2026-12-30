"""CRM-1f: ERP·QMS 연계와 분석 (DSN-25 Q1·Q2·F04·F14·F32·F51~F53).

이 검사는 **솔루션 셋을 한 공간에서** 돌린다 — CRM이 고객사를 내주고, ERP가 거래처와 견적
초안을 만들고, 그 결과를 CRM이 되읽어 잇는다. 자동 동기화가 없다는 것이 요점이라, 사람이
누르기 전에는 아무것도 이어지지 않아야 한다.
"""

from uuid import uuid4

import pytest

SEEDS = ()
EMPTY_MODULES = ("crm",)

CRM = "/api/v1/crm"
ERP = "/api/v1/erp"
QMS = "/api/v1/qms"


@pytest.fixture
def space(guest_space):
    return guest_space[0], guest_space[1]


def _headers(created):
    return {"X-CSRF-Token": created["csrfToken"], "Idempotency-Key": uuid4().hex}


def _post(client, created, path, body=None):
    return client.post(path, json=body, headers=_headers(created))


def _made(client, created, path, body=None):
    answer = _post(client, created, path, body)
    assert answer.status_code in (200, 201), answer.text
    return answer.json()["data"]


def _rows(client, path):
    """목록은 `data` 하나로 통일한다 — 쪽 나눔이 있는 화면도 `data`에 행이 온다."""
    answer = client.get(path)
    assert answer.status_code == 200, answer.text
    return answer.json()["data"]


@pytest.fixture
def pipeline(space):
    """담당자 · 고객사 · 자격 확인한 기회 · 견적 단계의 견적 요청까지."""
    client, created = space
    rep = _made(
        client, created, f"{CRM}/sales-reps", {"code": "R-001", "name": "영업 가"}
    )
    account = _made(
        client,
        created,
        f"{CRM}/accounts",
        {
            "code": "A-001",
            "name": "합성전자",
            "industry": "전자부품",
            "businessNo": "111-22-33333",
            "address": "경기도 화성시 합성로 1",
            "repId": rep["id"],
        },
    )
    _made(
        client,
        created,
        f"{CRM}/accounts/{account['id']}/contacts",
        {
            "name": "김합성",
            "title": "구매팀장",
            "phone": "010-0000-0001",
            "isPrimary": True,
        },
    )
    opp = _made(
        client,
        created,
        f"{CRM}/opportunities",
        {
            "accountId": account["id"],
            "title": "커넥터 연간 계약",
            "repId": rep["id"],
            "amount": "12000000",
            "expectedCloseOn": "2027-03-31",
        },
    )
    return client, created, rep, account, opp


def _to_quote(client, created, opp):
    for to in ("QUALIFY", "PROPOSAL", "QUOTE"):
        answer = _post(
            client, created, f"{CRM}/opportunities/{opp['oppNo']}/move", {"to": to}
        )
        assert answer.status_code == 200, answer.text


def test_a_erp_makes_the_partner_crm_does_not(pipeline):
    """**CRM은 거래처를 만들지 않는다.** ERP가 가져가고, CRM은 그 결과를 되읽어 잇는다(Q1)."""
    client, created, _, account, _ = pipeline

    # 누르기 전에는 아무것도 이어지지 않는다.
    assert _rows(client, f"{CRM}/partner-links")["rows"] == []
    found = _rows(client, f"{ERP}/crm-accounts")
    assert found["sourceOff"] is None
    assert [r["ref"] for r in found["rows"]] == ["A-001"]
    assert found["rows"][0]["state"] == "NEW"

    done = _made(client, created, f"{ERP}/crm-account-imports", {"codes": ["A-001"]})
    assert done == {"sourceOff": None, "created": 1, "same": 0, "blocked": 0}

    partner = next(
        p for p in _rows(client, f"{ERP}/partners") if p["partnerCode"] == "A-001"
    )
    assert partner["partnerName"] == "합성전자"
    assert partner["businessNo"] == "111-22-33333"
    assert partner["contactName"] == "김합성"

    # 다시 눌러도 늘지 않는다 — 멱등이다.
    again = _made(client, created, f"{ERP}/crm-account-imports", {"codes": ["A-001"]})
    assert again["created"] == 0 and again["same"] == 1

    # ERP가 만든 뒤에야 CRM에 이을 것이 생긴다. 잇는 것도 사람이 누른다.
    links = _rows(client, f"{CRM}/partner-links")
    assert [r["partnerCode"] for r in links["rows"]] == ["A-001"]
    assert _rows(client, f"{CRM}/accounts")[0]["erpPartnerCode"] is None

    linked = _made(client, created, f"{CRM}/partner-links")
    assert linked == {"sourceOff": None, "linked": 1}
    assert _rows(client, f"{CRM}/accounts")[0]["erpPartnerCode"] == "A-001"
    assert _rows(client, f"{CRM}/partner-links")["rows"] == []

    # 이미 거래처가 있는 고객사는 ERP 가져오기 목록에서 '그대로'다.
    assert _rows(client, f"{ERP}/crm-accounts")["rows"][0]["state"] == "SAME"


def test_b_quote_draft_needs_the_partner_and_the_items(pipeline):
    """견적 초안은 **거래처와 품목이 ERP에 있어야** 만들어진다(Q2)."""
    client, created, rep, account, opp = pipeline
    _to_quote(client, created, opp)
    # ERP 품목표에 없는 코드로 요청을 만든다 — 받는 쪽이 왜 못 받는지 말해야 한다.
    _made(
        client,
        created,
        f"{CRM}/opportunities/{opp['oppNo']}/items",
        {
            "itemCode": "FG-ZZZ9",
            "itemName": "아직 없는 품목",
            "qty": "1000",
            "targetPrice": "1200",
        },
    )
    stray = _made(
        client, created, f"{CRM}/opportunities/{opp['oppNo']}/quote-requests", {}
    )[0]

    # 거래처가 없으니 아직 받을 수 없다.
    blocked = _rows(client, f"{ERP}/crm-quote-requests")["rows"][0]
    assert blocked["state"] == "BLOCKED"
    assert "거래처" in blocked["blockedReason"]

    _made(client, created, f"{ERP}/crm-account-imports", {"codes": ["A-001"]})
    # 거래처는 생겼지만 품목이 ERP에 없다.
    still = next(
        r
        for r in _rows(client, f"{ERP}/crm-quote-requests")["rows"]
        if r["ref"] == stray["requestNo"]
    )
    assert still["state"] == "BLOCKED" and "FG-ZZZ9" in still["blockedReason"]

    # 품목이 있는 요청은 받는다.
    second = _made(
        client,
        created,
        f"{CRM}/opportunities",
        {
            "accountId": account["id"],
            "title": "커넥터 추가 물량",
            "repId": rep["id"],
            "amount": "3000000",
            "expectedCloseOn": "2027-04-30",
        },
    )
    _to_quote(client, created, second)
    _made(
        client,
        created,
        f"{CRM}/opportunities/{second['oppNo']}/items",
        {
            "itemCode": "FG-C100",
            "itemName": "커넥터 C100",
            "qty": "1000",
            "targetPrice": "1200",
        },
    )
    request = _made(
        client, created, f"{CRM}/opportunities/{second['oppNo']}/quote-requests", {}
    )[0]
    ready = next(
        r
        for r in _rows(client, f"{ERP}/crm-quote-requests")["rows"]
        if r["ref"] == request["requestNo"]
    )
    assert ready["state"] == "NEW" and ready["blockedReason"] is None

    done = _made(
        client,
        created,
        f"{ERP}/crm-quote-imports",
        {"requestNos": [request["requestNo"], stray["requestNo"]]},
    )
    # 받을 수 없는 것을 같이 골라도 그것만 빠진다.
    assert done["created"] == 1 and done["blocked"] == 1

    quote = next(
        q
        for q in _rows(client, f"{ERP}/quotations")
        if q["crmQuoteRequestNo"] == request["requestNo"]
    )
    assert quote["status"] == "draft"
    assert [(line["quoteQty"], line["unitPrice"]) for line in quote["lines"]] == [
        ("1000.000", "1200.0000")
    ]
    # 되물으면 ERP가 어디까지 가져갔는지 안다 — 다시 눌러도 늘지 않는다.
    again = next(
        r
        for r in _rows(client, f"{ERP}/crm-quote-requests")["rows"]
        if r["ref"] == request["requestNo"]
    )
    assert again["state"] == "SAME" and again["localCode"] == quote["quoteNo"]


def test_c_won_is_suggested_never_applied(pipeline):
    """ERP 수주는 **제안일 뿐이다** — 수주 처리는 사람이 CR-04에서 한다(Q2·F14)."""
    client, created, _, _, opp = pipeline
    _to_quote(client, created, opp)
    _made(client, created, f"{ERP}/crm-account-imports", {"codes": ["A-001"]})
    _made(client, created, f"{CRM}/partner-links")
    # ERP 시드에 이미 있는 품목을 쓴다 — 여기서 확인할 것은 수주 제안이지 품목 등록이 아니다.
    item = next(i for i in _rows(client, f"{ERP}/items") if i["itemCode"] == "FG-C100")
    partner = next(
        p for p in _rows(client, f"{ERP}/partners") if p["partnerCode"] == "A-001"
    )
    order = _made(
        client,
        created,
        f"{ERP}/sales-orders",
        {
            "orderNo": "SO-9001",
            "partnerId": partner["id"],
            "orderedOn": "2027-01-05",
            "dueOn": "2027-03-31",
            "lines": [
                {
                    "itemId": item["id"],
                    "orderQty": "1000",
                    "unitPrice": "1200",
                }
            ],
        },
    )
    assert order["orderNo"] == "SO-9001"

    found = _rows(client, f"{CRM}/won-suggestions")
    assert found["sourceOff"] is None
    suggestion = found["rows"][0]
    assert suggestion["orderNo"] == "SO-9001" and suggestion["oppNo"] == opp["oppNo"]
    # 견적 요청으로 이어진 수주가 아니라 거래처만 보고 고른 것이다 — 화면이 그렇게 말해야 한다.
    assert suggestion["certain"] is False
    # 제안했다고 기회가 움직이지는 않는다.
    assert _rows(client, f"{CRM}/opportunities")[0]["stage"] == "QUOTE"

    _post(
        client,
        created,
        f"{CRM}/opportunities/{opp['oppNo']}/move",
        {"to": "WON", "erpOrderNo": "SO-9001"},
    )
    # 처리한 수주는 더 제안하지 않는다.
    assert _rows(client, f"{CRM}/won-suggestions")["rows"] == []


def test_d_qms_receives_the_quality_inquiry(pipeline):
    """**클레임은 QMS가 소유한다.** 수량과 심각도는 받는 사람이 적는다(Q4·F32)."""
    client, created, _, account, _ = pipeline
    plain = _made(
        client,
        created,
        f"{CRM}/inquiries",
        {
            "accountId": account["id"],
            "kind": "QUALITY",
            "subject": "치수 불량",
            "content": "핀 간격이 규격을 벗어납니다.",
            "itemCode": "FG-C100",
            "lotNo": "LT-0001",
        },
    )
    # 아직 CRM이 넘기지 않았다.
    assert _rows(client, f"{QMS}/crm-inquiries")["rows"] == []

    _post(client, created, f"{CRM}/inquiries/{plain['id']}/transfer")
    found = _rows(client, f"{QMS}/crm-inquiries")
    assert found["sourceOff"] is None and found["rows"][0]["state"] == "NEW"

    made = _made(
        client,
        created,
        f"{QMS}/crm-claims",
        {"inquiryNo": plain["inquiryNo"], "qty": "50", "severity": "MAJOR"},
    )
    assert made["claimNo"].startswith("CL-")

    claim = next(
        c for c in _rows(client, f"{QMS}/claims") if c["claimNo"] == made["claimNo"]
    )
    assert claim["customerCode"] == "A-001" and claim["itemCode"] == "FG-C100"
    assert claim["lotNo"] == "LT-0001" and claim["status"] == "RECEIVED"
    assert plain["inquiryNo"] in claim["description"]

    # 문의당 클레임은 하나다.
    again = _post(
        client,
        created,
        f"{QMS}/crm-claims",
        {"inquiryNo": plain["inquiryNo"], "qty": "50", "severity": "MAJOR"},
    )
    assert again.status_code == 409
    assert again.json()["error"]["details"]["reason"] == "SAME"
    assert _rows(client, f"{QMS}/crm-inquiries")["rows"][0]["state"] == "SAME"


def test_e_customer_360_tells_off_apart_from_zero(pipeline):
    """고객 360. **거래가 없는 것과 ERP를 안 쓰는 것은 다르다**(F51)."""
    client, created, _, account, _ = pipeline
    # 교차 조회는 그 공간에서 그 솔루션을 한 번 열어야 켜진다(지연 시드 복사).
    _rows(client, f"{ERP}/partners")
    found = _rows(client, f"{CRM}/accounts/{account['id']}/360")
    assert found["erpPartnerCode"] is None
    # ERP는 켜져 있다 — 거래처가 없으니 거래가 '없다'(None), '모른다'가 아니다.
    assert found["erpOff"] is False and found["trade"] is None
    assert found["grade"] is None and found["yearSales"] is None
    assert found["claims"] == [] and found["deliveries"] == []

    _made(client, created, f"{ERP}/crm-account-imports", {"codes": ["A-001"]})
    _made(client, created, f"{CRM}/partner-links")
    linked = _rows(client, f"{CRM}/accounts/{account['id']}/360")
    assert linked["erpPartnerCode"] == "A-001"
    # 거래처는 생겼지만 아직 매출이 없다 — 등급은 C가 아니라 '없음'이다.
    assert linked["grade"] is None


def test_f_performance_counts_only_closed_opportunities(pipeline):
    """전환율은 **닫힌 기회끼리** 센다 — 아직 진행 중인 기회는 분모에 넣지 않는다(F52)."""
    client, created, rep, account, opp = pipeline
    found = _rows(client, f"{CRM}/performance")
    mine = next(r for r in found["reps"] if r["code"] == "R-001")
    assert mine["openCount"] == 1 and mine["openAmount"] == "12000000.00"
    # 발굴 10%
    assert mine["weighted"] == "1200000"
    # 닫힌 기회가 없으니 전환율은 0%가 아니라 '없음'이다.
    assert mine["winRate"] is None
    assert len(found["forecast"]) == 6

    second = _made(
        client,
        created,
        f"{CRM}/opportunities",
        {
            "accountId": account["id"],
            "title": "하우징 추가",
            "repId": rep["id"],
            "amount": "4000000",
            "expectedCloseOn": "2027-03-31",
        },
    )
    lost = _post(
        client,
        created,
        f"{CRM}/opportunities/{second['oppNo']}/move",
        {"to": "LOST", "lostReason": "PRICE"},
    )
    assert lost.status_code == 200, lost.text
    _to_quote(client, created, opp)
    _post(
        client,
        created,
        f"{CRM}/opportunities/{opp['oppNo']}/move",
        {"to": "WON", "erpOrderNo": "SO-9001"},
    )
    closed = next(
        r for r in _rows(client, f"{CRM}/performance")["reps"] if r["code"] == "R-001"
    )
    assert closed["wonCount"] == 1 and closed["lostCount"] == 1
    assert closed["winRate"] == 50.0
    assert closed["openCount"] == 0


def test_g_dashboard_counts_what_is_waiting(pipeline):
    """대시보드는 **기다리는 일**을 센다 — 밀린 할 일, 답 없는 문의, 안 이어진 고객사."""
    client, created, rep, account, _ = pipeline
    _rows(client, f"{ERP}/partners")  # ERP를 한 번 열어 교차 조회를 켠다
    _made(
        client,
        created,
        f"{CRM}/tasks",
        {"title": "지난 기한", "dueOn": "2020-01-01", "repId": rep["id"]},
    )
    _made(
        client,
        created,
        f"{CRM}/inquiries",
        {
            "accountId": account["id"],
            "kind": "DELIVERY",
            "subject": "납기 문의",
            "content": "언제 나가나요?",
        },
    )
    found = _rows(client, f"{CRM}/dashboard")
    assert found["openTasks"] == 1 and found["lateTasks"] == 1
    assert found["openInquiries"] == 1
    assert found["unlinkedAccounts"] == 1
    assert found["pipeline"]["openCount"] == 0  # 예상 마감이 이번 달이 아니다
    assert found["erpOff"] is False and found["wonSuggestions"] == []
    assert found["recent"] == []
