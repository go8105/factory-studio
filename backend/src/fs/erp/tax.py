"""E-36 세금계산서 진행(매출·매입) · E-37 부가세 신고 집계 (DSN-11 F61~F63, Q6).

**국세청에 보내지 않는다.** 전송 단계와 조회 결과는 흉내다(Q6). 흉내지만 **동전 던지기는 아니다** —
결과는 가진 데이터에서 나온다. 그래야 화면이 가르치는 것이 생긴다.

- 매출 세금계산서 전송: 거래처 **사업자등록번호가 없으면 실패**한다. 실제로 국세청이 받지 않는 자료다.
  실패는 사유와 함께 남고, 번호를 채운 뒤 **재전송**한다.
- 매입 세금계산서 조회: 수취 금액이 매입 전표와 **다르면 불일치**다. 맞으면 확인이다.
  불일치를 숨기지 않는다 — 부가세 신고에는 그대로 들어가고, 화면이 차이를 적어 준다.
- 부가세 신고는 **집계**다(F63). 분기의 세금계산서를 거래처별로 모아 신고서 금액을 낸다.
  **확정한 집계는 고치지 않는다.** 다시 집계하면 새 버전이고, 확정하면 먼저 것이 `superseded`가 된다.
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import Any

from sqlalchemy import text

from fs.common.scope import read_scope
from fs.erp.sales import _S, MODULE, _action, _locked, _rows, _s
from fs.erp.service import _read, invalid, not_found

ZERO = Decimal(0)
# 전송 단계. 대기 → 발급 → 전송 중 → 완료 | 실패(→ 재전송), 발급 뒤에는 언제든 취소.
OPEN_STATUSES = ("issued", "transmitting", "transmitted", "failed")
NO_BUSINESS_NO = "거래처 사업자등록번호가 없어 국세청이 자료를 받지 않습니다."

SALES_SQL = """
SELECT t.id, t.sales_record_id, t.partner_id, t.currency, t.status, t.approval_no,
       t.issued_on, t.created_at, t.transmitted_at, t.transmit_message, t.cancelled_at,
       r.supply_amount, r.tax_amount, r.total_amount, r.recognized_at,
       p.partner_code, p.partner_name, p.business_no, sh.shipment_no
FROM erp.tax_invoice t
JOIN erp.sales_record r ON r.workspace_id=t.workspace_id AND r.generation_id=t.generation_id
 AND r.id=t.sales_record_id
JOIN erp.partner p ON p.workspace_id=t.workspace_id AND p.generation_id=t.generation_id
 AND p.id=t.partner_id
JOIN erp.shipment sh ON sh.workspace_id=r.workspace_id AND sh.generation_id=r.generation_id
 AND sh.id=r.shipment_id
WHERE t.workspace_id=:w AND t.generation_id=:g"""

PURCHASE_SQL = """
SELECT x.id, x.purchase_invoice_id, x.partner_id, x.approval_no, x.issued_on,
       x.currency, x.supply_amount, x.tax_amount, x.total_amount, x.status,
       x.verified_at, x.created_at,
       p.partner_code, p.partner_name, p.business_no,
       pi.invoice_no, pi.supply_amount invoice_supply, pi.tax_amount invoice_tax,
       pi.total_amount invoice_total, pi.status invoice_status
FROM erp.purchase_tax_invoice x
JOIN erp.purchase_invoice pi ON pi.workspace_id=x.workspace_id
 AND pi.generation_id=x.generation_id AND pi.id=x.purchase_invoice_id
JOIN erp.partner p ON p.workspace_id=x.workspace_id AND p.generation_id=x.generation_id
 AND p.id=x.partner_id
WHERE x.workspace_id=:w AND x.generation_id=:g"""

# 분기 집계. 취소한 것은 빼고, 발급일(수취는 발급일) 기준으로 묶는다.
COLLECT_SQL = """
SELECT 'SALES' side, t.partner_id, coalesce(p.business_no, '') business_no,
       count(*) invoice_count, sum(r.supply_amount) supply_amount,
       sum(r.tax_amount) tax_amount
FROM erp.tax_invoice t
JOIN erp.sales_record r ON r.workspace_id=t.workspace_id AND r.generation_id=t.generation_id
 AND r.id=t.sales_record_id
JOIN erp.partner p ON p.workspace_id=t.workspace_id AND p.generation_id=t.generation_id
 AND p.id=t.partner_id
WHERE t.workspace_id=:w AND t.generation_id=:g AND t.status <> 'cancelled'
  AND t.issued_on BETWEEN :date_from AND :date_to
GROUP BY t.partner_id, coalesce(p.business_no, '')
UNION ALL
SELECT 'PURCHASE', x.partner_id, coalesce(p.business_no, ''),
       count(*), sum(x.supply_amount), sum(x.tax_amount)
FROM erp.purchase_tax_invoice x
JOIN erp.partner p ON p.workspace_id=x.workspace_id AND p.generation_id=x.generation_id
 AND p.id=x.partner_id
WHERE x.workspace_id=:w AND x.generation_id=:g AND x.status <> 'cancelled'
  AND x.issued_on BETWEEN :date_from AND :date_to
GROUP BY x.partner_id, coalesce(p.business_no, '')"""

RETURN_SQL = """
SELECT v.id, v.vat_period, v.version, v.status, v.currency, v.sales_supply,
       v.sales_tax, v.purchase_supply, v.purchase_tax, v.payable_tax,
       v.confirmed_at, v.created_at
FROM erp.vat_return v
WHERE v.workspace_id=:w AND v.generation_id=:g"""
RETURN_LINE_SQL = """
SELECT l.id, l.vat_return_id, l.side, l.partner_id, l.business_no, l.invoice_count,
       l.supply_amount, l.tax_amount, p.partner_code, p.partner_name
FROM erp.vat_return_line l
JOIN erp.partner p ON p.workspace_id=l.workspace_id AND p.generation_id=l.generation_id
 AND p.id=l.partner_id
WHERE l.workspace_id=:w AND l.generation_id=:g AND l.vat_return_id = ANY(:ids)
ORDER BY l.side DESC, l.supply_amount DESC"""


def quarter_range(period: str) -> tuple[date, date]:
    """'YYYY-Qn' → 그 분기의 첫날과 마지막 날."""
    year, quarter = int(period[:4]), int(period[-1])
    first = date(year, quarter * 3 - 2, 1)
    last = date(year + (quarter == 4), 1 if quarter == 4 else quarter * 3 + 1, 1)
    return first, date.fromordinal(last.toordinal() - 1)


# ---- E-36 매출 세금계산서 ----
def list_sales_invoices(context) -> list[dict[str, Any]]:
    with _read() as connection:
        return _sales(connection, read_scope(connection, context, MODULE))


def _sales(connection, scoped, where: str = "", **params: Any):
    return _rows(
        connection,
        SALES_SQL + where + " ORDER BY t.created_at DESC, t.id DESC",
        {**_s(scoped), **params},
    )


def _lock_sales(connection, scoped, invoice_id: int):
    found = connection.execute(
        text(f"SELECT status FROM erp.tax_invoice WHERE {_S} AND id=:id FOR UPDATE"),
        {**_s(scoped), "id": invoice_id},
    ).first()
    if found is None:
        raise not_found()
    return found


def transmit(context, invoice_id: int, key: str):
    """발급한 것을 국세청으로 보낸다(흉내). 실패한 것은 여기서 재전송한다."""

    def run(connection, scoped):
        found = _lock_sales(connection, scoped, invoice_id)
        if found.status not in ("issued", "failed"):
            raise _locked(
                "발급했거나 전송에 실패한 세금계산서만 전송합니다.", "NOT_TRANSMITTABLE"
            )
        connection.execute(
            text(
                "UPDATE erp.tax_invoice SET status='transmitting', transmit_message=NULL "
                f"WHERE {_S} AND id=:id"
            ),
            {**_s(scoped), "id": invoice_id},
        )
        return sales_invoice(connection, scoped, invoice_id), "tax_invoice", invoice_id

    return _action(context, "erp.tax_invoice.transmit", key, {"id": invoice_id}, run)


def poll(context, invoice_id: int, key: str):
    """국세청 결과를 받는다(흉내). 사업자등록번호가 없으면 실패다 — 실제로 받아 주지 않는다."""

    def run(connection, scoped):
        found = _lock_sales(connection, scoped, invoice_id)
        if found.status != "transmitting":
            raise _locked("전송 중인 세금계산서가 아닙니다.", "NOT_TRANSMITTING")
        invoice = sales_invoice(connection, scoped, invoice_id)
        if invoice["businessNo"]:
            connection.execute(
                text(
                    "UPDATE erp.tax_invoice SET status='transmitted', "
                    "transmitted_at=now(), transmit_message=NULL "
                    f"WHERE {_S} AND id=:id"
                ),
                {**_s(scoped), "id": invoice_id},
            )
        else:
            connection.execute(
                text(
                    "UPDATE erp.tax_invoice SET status='failed', transmit_message=:why "
                    f"WHERE {_S} AND id=:id"
                ),
                {**_s(scoped), "id": invoice_id, "why": NO_BUSINESS_NO},
            )
        return sales_invoice(connection, scoped, invoice_id), "tax_invoice", invoice_id

    return _action(context, "erp.tax_invoice.poll", key, {"id": invoice_id}, run)


def cancel_sales(context, invoice_id: int, reason: str, key: str):
    def run(connection, scoped):
        found = _lock_sales(connection, scoped, invoice_id)
        if found.status not in OPEN_STATUSES:
            raise _locked("발급한 세금계산서만 취소할 수 있습니다.", "NOT_CANCELLABLE")
        connection.execute(
            text(
                "UPDATE erp.tax_invoice SET status='cancelled', cancelled_at=now(), "
                f"transmitted_at=NULL, transmit_message=:why WHERE {_S} AND id=:id"
            ),
            {**_s(scoped), "id": invoice_id, "why": reason},
        )
        return sales_invoice(connection, scoped, invoice_id), "tax_invoice", invoice_id

    body = {"id": invoice_id, "reason": reason}
    return _action(context, "erp.tax_invoice.cancel", key, body, run)


def sales_invoice(connection, scoped, invoice_id: int) -> dict[str, Any]:
    return _sales(connection, scoped, " AND t.id=:id", id=invoice_id)[0]


# ---- E-36 매입 세금계산서(F62) ----
def list_purchases(context) -> list[dict[str, Any]]:
    with _read() as connection:
        scoped = read_scope(connection, context, MODULE)
        return _rows(
            connection,
            PURCHASE_SQL + " ORDER BY x.issued_on DESC, x.id DESC",
            _s(scoped),
        )


def _purchase(connection, scoped, row_id: int) -> dict[str, Any]:
    found = _rows(
        connection, PURCHASE_SQL + " AND x.id=:id", {**_s(scoped), "id": row_id}
    )
    if not found:
        raise not_found()
    return found[0]


def receive(context, values: dict[str, Any], key: str):
    """매입 전표 1건당 세금계산서 1건을 수취 기록한다."""

    def run(connection, scoped):
        invoice = connection.execute(
            text(
                "SELECT partner_id, status FROM erp.purchase_invoice "
                f"WHERE {_S} AND id=:id FOR UPDATE"
            ),
            {**_s(scoped), "id": values["purchase_invoice_id"]},
        ).first()
        if invoice is None:
            raise not_found()
        if invoice.status != "confirmed":
            raise _locked(
                "확정한 매입 전표에만 세금계산서를 기록합니다.", "INVOICE_NOT_CONFIRMED"
            )
        if connection.execute(
            text(
                f"SELECT 1 FROM erp.purchase_tax_invoice WHERE {_S} "
                "AND purchase_invoice_id=:id"
            ),
            {**_s(scoped), "id": values["purchase_invoice_id"]},
        ).first():
            raise _locked(
                "이 매입 전표에는 이미 세금계산서가 있습니다.", "INVOICE_EXISTS"
            )
        if connection.execute(
            text(
                f"SELECT 1 FROM erp.purchase_tax_invoice WHERE {_S} AND approval_no=:no"
            ),
            {**_s(scoped), "no": values["approval_no"]},
        ).first():
            raise invalid("approval_no", "이미 사용 중인 승인번호입니다.")
        supply, tax = Decimal(values["supply_amount"]), Decimal(values["tax_amount"])
        if supply < 0 or tax < 0:
            raise invalid("supply_amount", "금액은 0 이상이어야 합니다.")
        row_id = connection.execute(
            text(
                "INSERT INTO erp.purchase_tax_invoice (workspace_id, generation_id, "
                "purchase_invoice_id, partner_id, approval_no, issued_on, supply_amount, "
                "tax_amount, total_amount) VALUES (:w, :g, :invoice, :partner, :no, "
                ":on, :supply, :tax, :total) RETURNING id"
            ),
            {
                **_s(scoped),
                "invoice": values["purchase_invoice_id"],
                "partner": invoice.partner_id,
                "no": values["approval_no"],
                "on": values["issued_on"],
                "supply": supply,
                "tax": tax,
                "total": supply + tax,
            },
        ).scalar_one()
        return _purchase(connection, scoped, row_id), "purchase_tax_invoice", row_id

    return _action(context, "erp.purchase_tax_invoice.receive", key, values, run, 201)


def verify(context, row_id: int, key: str):
    """국세청 조회(흉내). 매입 전표와 금액이 다르면 불일치다 — 숨기지 않는다."""

    def run(connection, scoped):
        found = connection.execute(
            text(
                f"SELECT status FROM erp.purchase_tax_invoice WHERE {_S} AND id=:id "
                "FOR UPDATE"
            ),
            {**_s(scoped), "id": row_id},
        ).first()
        if found is None:
            raise not_found()
        if found.status != "received":
            raise _locked("수취한 세금계산서만 조회합니다.", "NOT_RECEIVED")
        row = _purchase(connection, scoped, row_id)
        same = Decimal(row["supplyAmount"]) == Decimal(
            row["invoiceSupply"]
        ) and Decimal(row["taxAmount"]) == Decimal(row["invoiceTax"])
        connection.execute(
            text(
                "UPDATE erp.purchase_tax_invoice SET status=:status, verified_at=now() "
                f"WHERE {_S} AND id=:id"
            ),
            {**_s(scoped), "id": row_id, "status": "verified" if same else "mismatch"},
        )
        return _purchase(connection, scoped, row_id), "purchase_tax_invoice", row_id

    return _action(context, "erp.purchase_tax_invoice.verify", key, {"id": row_id}, run)


def cancel_purchase(context, row_id: int, key: str):
    def run(connection, scoped):
        found = connection.execute(
            text(
                f"SELECT status FROM erp.purchase_tax_invoice WHERE {_S} AND id=:id "
                "FOR UPDATE"
            ),
            {**_s(scoped), "id": row_id},
        ).first()
        if found is None:
            raise not_found()
        # 조회까지 끝난 기록은 취소하지 않는다. 조회 결과를 지운 척하게 되기 때문이다.
        if found.status != "received":
            raise _locked("조회 전 기록만 취소할 수 있습니다.", "ALREADY_VERIFIED")
        connection.execute(
            text(
                f"UPDATE erp.purchase_tax_invoice SET status='cancelled' WHERE {_S} "
                "AND id=:id"
            ),
            {**_s(scoped), "id": row_id},
        )
        return _purchase(connection, scoped, row_id), "purchase_tax_invoice", row_id

    return _action(context, "erp.purchase_tax_invoice.cancel", key, {"id": row_id}, run)


# ---- E-37 부가세 신고 집계(F63) ----
def list_returns(context) -> list[dict[str, Any]]:
    with _read() as connection:
        scoped = read_scope(connection, context, MODULE)
        heads = _rows(
            connection,
            RETURN_SQL + " ORDER BY v.vat_period DESC, v.version DESC",
            _s(scoped),
        )
        lines = _rows(
            connection, RETURN_LINE_SQL, {**_s(scoped), "ids": [h["id"] for h in heads]}
        )
    for head in heads:
        head["lines"] = [x for x in lines if x["vatReturnId"] == head["id"]]
    return heads


def collect(context, period: str, key: str):
    """분기 집계를 새 버전으로 만든다. 집계만 하고 신고 전송은 없다."""

    def run(connection, scoped):
        date_from, date_to = quarter_range(period)
        rows = connection.execute(
            text(COLLECT_SQL),
            {**_s(scoped), "date_from": date_from, "date_to": date_to},
        ).all()
        totals = {
            side: (
                sum((r.supply_amount for r in rows if r.side == side), ZERO),
                sum((r.tax_amount for r in rows if r.side == side), ZERO),
            )
            for side in ("SALES", "PURCHASE")
        }
        version = (
            connection.execute(
                text(
                    f"SELECT coalesce(max(version), 0) FROM erp.vat_return WHERE {_S} "
                    "AND vat_period=:period"
                ),
                {**_s(scoped), "period": period},
            ).scalar_one()
            + 1
        )
        # 작성 중인 옛 버전은 치운다. 확정본은 새 집계를 확정할 때 비킨다.
        connection.execute(
            text(
                f"UPDATE erp.vat_return SET status='superseded' WHERE {_S} "
                "AND vat_period=:period AND status='draft'"
            ),
            {**_s(scoped), "period": period},
        )
        return_id = connection.execute(
            text(
                "INSERT INTO erp.vat_return (workspace_id, generation_id, vat_period, "
                "version, sales_supply, sales_tax, purchase_supply, purchase_tax, "
                "payable_tax) VALUES (:w, :g, :period, :version, :ss, :st, :ps, :pt, "
                ":payable) RETURNING id"
            ),
            {
                **_s(scoped),
                "period": period,
                "version": version,
                "ss": totals["SALES"][0],
                "st": totals["SALES"][1],
                "ps": totals["PURCHASE"][0],
                "pt": totals["PURCHASE"][1],
                "payable": totals["SALES"][1] - totals["PURCHASE"][1],
            },
        ).scalar_one()
        for row in rows:
            connection.execute(
                text(
                    "INSERT INTO erp.vat_return_line (workspace_id, generation_id, "
                    "vat_return_id, side, partner_id, business_no, invoice_count, "
                    "supply_amount, tax_amount) VALUES (:w, :g, :return, :side, "
                    ":partner, :business_no, :count, :supply, :tax)"
                ),
                {
                    **_s(scoped),
                    "return": return_id,
                    "side": row.side,
                    "partner": row.partner_id,
                    "business_no": row.business_no,
                    "count": row.invoice_count,
                    "supply": row.supply_amount,
                    "tax": row.tax_amount,
                },
            )
        return _return(connection, scoped, return_id), "vat_return", return_id

    return _action(context, "erp.vat_return.collect", key, {"period": period}, run, 201)


def confirm_return(context, return_id: int, key: str):
    def run(connection, scoped):
        found = connection.execute(
            text(
                f"SELECT vat_period, status FROM erp.vat_return WHERE {_S} AND id=:id "
                "FOR UPDATE"
            ),
            {**_s(scoped), "id": return_id},
        ).first()
        if found is None:
            raise not_found()
        if found.status != "draft":
            raise _locked("작성 중인 집계만 확정합니다.", "NOT_DRAFT")
        # 분기당 확정은 하나다(부분 유니크 인덱스). 먼저 것이 비킨다.
        connection.execute(
            text(
                f"UPDATE erp.vat_return SET status='superseded' WHERE {_S} "
                "AND vat_period=:period AND status='confirmed'"
            ),
            {**_s(scoped), "period": found.vat_period},
        )
        connection.execute(
            text(
                "UPDATE erp.vat_return SET status='confirmed', confirmed_at=now() "
                f"WHERE {_S} AND id=:id"
            ),
            {**_s(scoped), "id": return_id},
        )
        return _return(connection, scoped, return_id), "vat_return", return_id

    return _action(context, "erp.vat_return.confirm", key, {"id": return_id}, run)


def _return(connection, scoped, return_id: int) -> dict[str, Any]:
    head = _rows(
        connection, RETURN_SQL + " AND v.id=:id", {**_s(scoped), "id": return_id}
    )[0]
    head["lines"] = _rows(
        connection, RETURN_LINE_SQL, {**_s(scoped), "ids": [return_id]}
    )
    return head
