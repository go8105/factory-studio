"""DSN-11 1g 세무: 세금계산서 전송·조회 흉내(Q6)와 부가세 분기 집계(F63)."""

from decimal import Decimal
from uuid import uuid4

import pytest

BASE = "/api/v1/erp"


def _headers(data):
    return {"X-CSRF-Token": data["csrfToken"], "Idempotency-Key": uuid4().hex}


def _call(client, data, method, path, body=None):
    return client.request(method, f"{BASE}{path}", json=body, headers=_headers(data))


def _get(client, path):
    return client.get(f"{BASE}{path}").json()["data"]


@pytest.fixture
def erp(guest_space):
    return guest_space[0], guest_space[1]


def _invoice(client, approval_no):
    return next(
        t for t in _get(client, "/tax-invoices") if t["approvalNo"] == approval_no
    )


def test_seed_shows_three_different_stages(erp):
    client, _ = erp
    rows = {t["status"] for t in _get(client, "/tax-invoices")}
    assert {"transmitted", "failed", "pending"} <= rows
    failed = _invoice(client, "SYNTH-TI-0003")
    # 실패 사유가 거짓이 아니다 — 그 거래처는 정말로 사업자등록번호가 없다.
    assert failed["businessNo"] is None
    assert "사업자등록번호" in failed["transmitMessage"]


def test_transmission_fails_without_a_business_number_and_succeeds_after_filling_it(
    erp,
):
    client, data = erp
    failed = _invoice(client, "SYNTH-TI-0003")
    again = _call(client, data, "POST", f"/tax-invoices/{failed['id']}/transmit")
    assert again.status_code == 200
    assert again.json()["data"]["status"] == "transmitting"
    polled = _call(client, data, "POST", f"/tax-invoices/{failed['id']}/poll")
    assert polled.json()["data"]["status"] == "failed"  # 아직 번호가 없다

    patched = _call(
        client,
        data,
        "PATCH",
        f"/partners/{failed['partnerId']}",
        {"businessNo": "101-81-09999"},
    )
    assert patched.status_code == 200, patched.text
    assert (
        _call(
            client, data, "POST", f"/tax-invoices/{failed['id']}/transmit"
        ).status_code
        == 200
    )
    done = _call(client, data, "POST", f"/tax-invoices/{failed['id']}/poll")
    assert done.json()["data"]["status"] == "transmitted"
    assert done.json()["data"]["transmitMessage"] is None


def test_only_issued_invoices_transmit_and_only_transmitting_ones_poll(erp):
    client, data = erp
    pending = next(t for t in _get(client, "/tax-invoices") if t["status"] == "pending")
    refused = _call(client, data, "POST", f"/tax-invoices/{pending['id']}/transmit")
    assert refused.status_code == 409
    assert refused.json()["error"]["details"]["reason"] == "NOT_TRANSMITTABLE"
    sent = _invoice(client, "SYNTH-TI-0001")
    early = _call(client, data, "POST", f"/tax-invoices/{sent['id']}/poll")
    assert early.status_code == 409
    assert early.json()["error"]["details"]["reason"] == "NOT_TRANSMITTING"


def test_cancelling_a_sales_invoice_keeps_it_out_of_the_vat_return(erp):
    client, data = erp
    sent = _invoice(client, "SYNTH-TI-0001")
    before = _collect(client, data, _quarter(sent["issuedOn"]))
    cancelled = _call(
        client, data, "POST", f"/tax-invoices/{sent['id']}/cancel", {"reason": "오발행"}
    )
    assert cancelled.status_code == 200
    assert cancelled.json()["data"]["status"] == "cancelled"
    after = _collect(client, data, _quarter(sent["issuedOn"]))
    assert Decimal(after["salesTax"]) < Decimal(before["salesTax"])


def _quarter(day: str) -> str:
    return f"{day[:4]}-Q{(int(day[5:7]) - 1) // 3 + 1}"


def _collect(client, data, period):
    made = _call(client, data, "POST", "/vat-returns", {"vatPeriod": period})
    assert made.status_code == 201, made.text
    return made.json()["data"]


# ---- 매입 세금계산서 ----
def test_matching_receipt_verifies_and_a_different_one_mismatches(erp):
    client, data = erp
    rows = _get(client, "/purchase-tax-invoices")
    assert len(rows) == 2
    same = next(
        r
        for r in rows
        if r["supplyAmount"] == r["invoiceSupply"] and r["taxAmount"] == r["invoiceTax"]
    )
    other = next(r for r in rows if r["id"] != same["id"])
    assert (
        _call(
            client, data, "POST", f"/purchase-tax-invoices/{same['id']}/verify"
        ).json()["data"]["status"]
        == "verified"
    )
    assert (
        _call(
            client, data, "POST", f"/purchase-tax-invoices/{other['id']}/verify"
        ).json()["data"]["status"]
        == "mismatch"
    )
    # 조회가 끝난 기록은 취소하지 않는다.
    refused = _call(client, data, "POST", f"/purchase-tax-invoices/{same['id']}/cancel")
    assert refused.status_code == 409
    assert refused.json()["error"]["details"]["reason"] == "ALREADY_VERIFIED"


def test_one_receipt_per_purchase_invoice_and_only_confirmed_ones(erp):
    client, data = erp
    invoices = _get(client, "/purchase-invoices")
    taken = {r["purchaseInvoiceId"] for r in _get(client, "/purchase-tax-invoices")}
    free = next(
        p for p in invoices if p["status"] == "confirmed" and p["id"] not in taken
    )
    body = {
        "purchaseInvoiceId": free["id"],
        "approvalNo": "TEST-PTI-1",
        "issuedOn": free["invoiceDate"],
        "supplyAmount": free["supplyAmount"],
        "taxAmount": free["taxAmount"],
    }
    assert (
        _call(client, data, "POST", "/purchase-tax-invoices", body).status_code == 201
    )
    twice = _call(
        client, data, "POST", "/purchase-tax-invoices", {**body, "approvalNo": "TEST-2"}
    )
    assert twice.status_code == 409
    assert twice.json()["error"]["details"]["reason"] == "INVOICE_EXISTS"
    draft = next(p for p in invoices if p["status"] == "draft")
    refused = _call(
        client,
        data,
        "POST",
        "/purchase-tax-invoices",
        {**body, "purchaseInvoiceId": draft["id"], "approvalNo": "TEST-3"},
    )
    assert refused.status_code == 409
    assert refused.json()["error"]["details"]["reason"] == "INVOICE_NOT_CONFIRMED"


# ---- 부가세 집계 ----
def test_collect_totals_match_the_lines_and_payable_is_the_difference(erp):
    client, data = erp
    sent = _invoice(client, "SYNTH-TI-0001")
    body = _collect(client, data, _quarter(sent["issuedOn"]))
    for side, supply, tax in (
        ("SALES", "salesSupply", "salesTax"),
        ("PURCHASE", "purchaseSupply", "purchaseTax"),
    ):
        lines = [x for x in body["lines"] if x["side"] == side]
        assert Decimal(body[supply]) == sum(
            (Decimal(x["supplyAmount"]) for x in lines), Decimal(0)
        )
        assert Decimal(body[tax]) == sum(
            (Decimal(x["taxAmount"]) for x in lines), Decimal(0)
        )
    assert Decimal(body["payableTax"]) == Decimal(body["salesTax"]) - Decimal(
        body["purchaseTax"]
    )
    assert body["status"] == "draft" and body["version"] == 1


def test_confirming_again_makes_a_new_version_and_pushes_the_old_one_aside(erp):
    client, data = erp
    sent = _invoice(client, "SYNTH-TI-0001")
    period = _quarter(sent["issuedOn"])
    first = _collect(client, data, period)
    assert (
        _call(client, data, "POST", f"/vat-returns/{first['id']}/confirm").json()[
            "data"
        ]["status"]
        == "confirmed"
    )
    second = _collect(client, data, period)
    assert second["version"] == 2
    assert (
        _call(client, data, "POST", f"/vat-returns/{second['id']}/confirm").status_code
        == 200
    )
    rows = {r["id"]: r for r in _get(client, "/vat-returns")}
    assert rows[first["id"]]["status"] == "superseded"
    assert rows[second["id"]]["status"] == "confirmed"
    twice = _call(client, data, "POST", f"/vat-returns/{second['id']}/confirm")
    assert twice.status_code == 409
    assert twice.json()["error"]["details"]["reason"] == "NOT_DRAFT"


def test_collecting_again_supersedes_an_unconfirmed_version(erp):
    client, data = erp
    sent = _invoice(client, "SYNTH-TI-0001")
    period = _quarter(sent["issuedOn"])
    first = _collect(client, data, period)
    _collect(client, data, period)
    rows = {r["id"]: r for r in _get(client, "/vat-returns")}
    assert rows[first["id"]]["status"] == "superseded"


def test_a_quarter_with_nothing_collects_to_zero_not_to_an_error(erp):
    client, data = erp
    body = _collect(client, data, "2000-Q1")
    assert Decimal(body["salesTax"]) == 0 and body["lines"] == []
