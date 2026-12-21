"""DSN-11 1h 채권·채무·자금: 연령 분석·상계·대손·계좌 입출금·법인카드·자금 계획."""

from datetime import date
from decimal import Decimal
from uuid import uuid4

import pytest

BASE = "/api/v1/erp"
TODAY = date(2026, 9, 24)  # conftest가 못 박은 기준일


def _headers(data):
    return {"X-CSRF-Token": data["csrfToken"], "Idempotency-Key": uuid4().hex}


def _call(client, data, method, path, body=None):
    return client.request(method, f"{BASE}{path}", json=body, headers=_headers(data))


def _get(client, path):
    return client.get(f"{BASE}{path}").json()["data"]


def _id(client, path, field, value):
    return next(r["id"] for r in _get(client, path) if r[field] == value)


@pytest.fixture
def erp(guest_space):
    return guest_space[0], guest_space[1]


# ---- E-38 연령 분석 ----
def test_aging_buckets_add_up_to_the_open_balance(erp):
    client, _ = erp
    body = _get(client, f"/aging?side=receivable&as_of={TODAY}")
    assert body["partners"], body
    total = sum(Decimal(p["total"]) for p in body["partners"])
    assert Decimal(body["total"]) == total
    # 구간 합도 같다 — 한 잔액이 두 구간에 들어가면 깨진다.
    assert sum(Decimal(v) for v in body["totals"].values()) == total
    assert {b["key"] for b in body["buckets"]} == {
        "NOT_DUE",
        "D30",
        "D60",
        "D90",
        "OVER",
    }


def test_aging_puts_an_undated_item_in_not_due_not_in_overdue(erp):
    """만기를 모르는 것을 연체라고 부르지 않는다."""
    client, _ = erp
    far = _get(client, "/aging?side=receivable&as_of=2099-12-31")
    assert Decimal(far["totals"]["OVER"]) > 0
    for item in far["items"]:
        assert item["bucket"] == ("NOT_DUE" if item["dueDate"] is None else "OVER")


def test_aging_rejects_an_unknown_side(erp):
    client, _ = erp
    assert client.get(f"{BASE}/aging?side=sales&as_of={TODAY}").status_code == 400


# ---- E-38 상계·대손 ----
def _open_item(client, path):
    return next(r for r in _get(client, path) if Decimal(r["balance"]) > 0)


def _payable_for(client, data, partner_id: int) -> dict:
    """같은 거래처의 채무를 만든다 — 상계는 짝이 있어야 한다."""
    assert (
        _call(
            client, data, "PATCH", f"/partners/{partner_id}", {"partnerKind": "BOTH"}
        ).status_code
        == 200
    )
    invoice = _call(
        client,
        data,
        "POST",
        "/purchase-invoices",
        {
            "invoiceNo": f"PI-OFF-{uuid4().hex[:6]}",
            "partnerId": partner_id,
            "invoiceDate": TODAY.isoformat(),
        },
    ).json()["data"]
    item = _id(client, "/items", "itemCode", "RM-PBT")
    _call(
        client,
        data,
        "PUT",
        f"/purchase-invoices/{invoice['id']}/lines",
        {
            "lines": [
                {"itemId": item, "quantity": "100", "unit": "KG", "unitPrice": "3500"}
            ]
        },
    )
    confirmed = _call(
        client, data, "POST", f"/purchase-invoices/{invoice['id']}/confirm"
    )
    assert confirmed.status_code == 200, confirmed.text
    return next(
        p for p in _get(client, "/payables") if p["invoiceNo"] == invoice["invoiceNo"]
    )


def test_offset_clears_both_sides_in_one_go(erp):
    client, data = erp
    receivable = _open_item(client, "/receivables")
    payable = _payable_for(client, data, receivable["partnerId"])
    amount = min(Decimal(receivable["balance"]), Decimal(payable["balance"]))
    made = _call(
        client,
        data,
        "POST",
        "/adjustments/offset",
        {
            "receivableId": receivable["id"],
            "payableId": payable["id"],
            "amount": str(amount),
            "adjustedOn": TODAY.isoformat(),
        },
    )
    assert made.status_code == 201, made.text
    offset_no = made.json()["data"]["offsetNo"]
    after_r = next(
        r for r in _get(client, "/receivables") if r["id"] == receivable["id"]
    )
    after_p = next(p for p in _get(client, "/payables") if p["id"] == payable["id"])
    assert Decimal(after_r["balance"]) == Decimal(receivable["balance"]) - amount
    assert Decimal(after_p["balance"]) == Decimal(payable["balance"]) - amount
    # 양쪽에 같은 번호가 하나씩 남는다.
    for side in ("receivable", "payable"):
        rows = [
            a
            for a in _get(client, f"/adjustments?side={side}")
            if a["offsetNo"] == offset_no
        ]
        assert len(rows) == 1 and rows[0]["adjustKind"] == "OFFSET"
    # 상계·대손 전표는 둘 다 ADJUST다(DB가 허용하는 종류). 규칙은 계정으로 갈린다.
    entry = next(
        e
        for e in _get(client, "/journal-entries")
        if e["entryKind"] == "ADJUST" and e["sourceRef"] == offset_no
    )
    assert entry["debitTotal"] == entry["creditTotal"]
    assert {line["accountCode"] for line in entry["lines"]} == {"AP", "AR"}


def test_offset_refuses_two_different_partners(erp):
    client, data = erp
    receivable = _open_item(client, "/receivables")
    payable = _open_item(client, "/payables")
    assert receivable["partnerId"] != payable["partnerId"]
    refused = _call(
        client,
        data,
        "POST",
        "/adjustments/offset",
        {
            "receivableId": receivable["id"],
            "payableId": payable["id"],
            "amount": "1000",
            "adjustedOn": TODAY.isoformat(),
        },
    )
    assert refused.status_code == 400
    assert "payableId" in refused.json()["error"]["details"]["fields"]


def test_bad_debt_lowers_the_balance_and_cannot_exceed_it(erp):
    client, data = erp
    receivable = _open_item(client, "/receivables")
    too_much = _call(
        client,
        data,
        "POST",
        "/adjustments/bad-debt",
        {
            "receivableId": receivable["id"],
            "amount": str(Decimal(receivable["balance"]) + 1),
            "adjustedOn": TODAY.isoformat(),
            "reason": "회수 불능(합성)",
        },
    )
    assert too_much.status_code == 409
    assert too_much.json()["error"]["details"]["reason"] == "OVER_BALANCE"
    made = _call(
        client,
        data,
        "POST",
        "/adjustments/bad-debt",
        {
            "receivableId": receivable["id"],
            "amount": "1000",
            "adjustedOn": TODAY.isoformat(),
            "reason": "회수 불능(합성)",
        },
    )
    assert made.status_code == 201, made.text
    after = next(r for r in _get(client, "/receivables") if r["id"] == receivable["id"])
    assert Decimal(after["balance"]) == Decimal(receivable["balance"]) - 1000
    # 상계·대손 전표는 둘 다 ADJUST다(DB가 허용하는 종류). 규칙은 계정으로 갈린다.
    entry = next(
        e
        for e in _get(client, "/journal-entries")
        if e["entryKind"] == "ADJUST"
        and {x["accountCode"] for x in e["lines"]} == {"BAD_DEBT_EXPENSE", "AR"}
    )
    assert entry["debitTotal"] == "1000.00"


# ---- E-39 계좌·입출금 ----
def test_linking_a_receipt_takes_its_direction_and_amount(erp):
    client, data = erp
    account = _id(client, "/bank-accounts", "code", "BK-MAIN")
    receipt = next(r for r in _get(client, "/receipts") if r["status"] == "confirmed")
    made = _call(
        client,
        data,
        "POST",
        "/bank-transactions",
        {
            "bankAccountId": account,
            "txnOn": TODAY.isoformat(),
            "direction": "OUT",  # 일부러 반대로 적는다
            "amount": "1",
            "receiptId": receipt["id"],
        },
    )
    assert made.status_code == 201, made.text
    row = made.json()["data"]
    assert row["direction"] == "IN" and Decimal(row["amount"]) == Decimal(
        receipt["amount"]
    )
    assert (
        _call(client, data, "DELETE", f"/bank-transactions/{row['id']}").status_code
        == 204
    )


def test_a_transaction_cannot_be_both_a_receipt_and_a_payment(erp):
    client, data = erp
    account = _id(client, "/bank-accounts", "code", "BK-MAIN")
    receipt = next(r for r in _get(client, "/receipts") if r["status"] == "confirmed")
    payment = next(p for p in _get(client, "/payments") if p["status"] == "confirmed")
    refused = _call(
        client,
        data,
        "POST",
        "/bank-transactions",
        {
            "bankAccountId": account,
            "txnOn": TODAY.isoformat(),
            "receiptId": receipt["id"],
            "paymentId": payment["id"],
        },
    )
    assert refused.status_code == 400


# ---- E-40 법인카드 ----
def test_card_entry_splits_vat_and_credits_the_card_payable(erp):
    client, data = erp
    row = next(
        c
        for c in _get(client, "/card-transactions")
        if c["status"] == "draft" and c["expenseAccountId"]
    )
    posted = _call(client, data, "POST", f"/card-transactions/{row['id']}/post")
    assert posted.status_code == 200, posted.text
    assert posted.json()["data"]["status"] == "posted"
    entry = next(
        e for e in _get(client, "/journal-entries") if e["entryKind"] == "CARD"
    )
    codes = {line["accountCode"] for line in entry["lines"]}
    assert {"WELFARE_EXPENSE", "VAT_RECEIVABLE", "CARD_PAYABLE"} == codes
    assert entry["debitTotal"] == entry["creditTotal"] == row["totalAmount"]
    twice = _call(client, data, "POST", f"/card-transactions/{row['id']}/post")
    assert twice.status_code == 409


def test_a_card_row_without_an_account_cannot_be_posted_but_can_be_excluded(erp):
    client, data = erp
    row = next(
        c
        for c in _get(client, "/card-transactions")
        if c["status"] == "draft" and not c["expenseAccountId"]
    )
    refused = _call(client, data, "POST", f"/card-transactions/{row['id']}/post")
    assert refused.status_code == 400
    assert "expenseAccountId" in refused.json()["error"]["details"]["fields"]
    excluded = _call(client, data, "POST", f"/card-transactions/{row['id']}/exclude")
    assert excluded.json()["data"]["status"] == "excluded"


# ---- E-41 자금 계획 ----
def test_cash_plan_mixes_manual_items_with_due_amounts_and_runs_a_balance(erp):
    client, _ = erp
    body = _get(client, "/cash-plan?date_from=2026-09-01&date_to=2026-12-31")
    assert body["days"], body
    memos = {item["memo"] for day in body["days"] for item in day["items"]}
    assert any("예정" in m for m in memos)  # 손으로 적은 항목
    assert {"채권 만기", "채무 만기"} & memos  # 만기에서 온 예정액
    balance = Decimal(body["opening"])
    for day in body["days"]:
        balance += Decimal(day["in"]) - Decimal(day["out"])
        assert Decimal(day["balance"]) == balance
    assert Decimal(body["closing"]) == balance
    # 저장하지 않는다: 같은 질문에 같은 답.
    assert _get(client, "/cash-plan?date_from=2026-09-01&date_to=2026-12-31") == body
