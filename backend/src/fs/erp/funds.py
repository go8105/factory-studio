"""E-39 계좌·입출금 · E-40 법인카드 사용 내역 · E-41 자금 계획 (DSN-11 F81~F83).

- **은행·카드사에서 가져오지 않는다**(F86은 범위 밖). 전부 손으로 적는다.
- 계좌번호는 **합성 마스킹 값**(뒤 4자리)만, 카드번호도 **뒤 4자리**만 둔다. 실제 번호를 담지 않는다.
- 입출금은 수금·지급 문서와 이을 수 있다. 이으면 **방향과 금액을 문서에서 가져온다** —
  손으로 다시 적으면 둘이 어긋나고, 어긋난 쪽이 맞는지 아무도 모른다.
- 카드 사용 내역은 **비용 전표로 만들거나 제외**한다. 둘 다 사람이 고른다 —
  카드 명세에는 업무와 무관한 것이 섞이고, 그것을 자동으로 비용으로 올리면 장부가 거짓이 된다.
- 자금 계획은 **수동 예정 항목 + 채권·채무 만기 예정액**이다. 만기액은 저장하지 않고 조회할 때 합친다.
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import Any

from sqlalchemy import text

from fs.common.scope import read_scope
from fs.erp import posting
from fs.erp.receipts import PAYABLE, RECEIVABLE, _open_sql
from fs.erp.sales import _S, MODULE, _action, _locked, _rows, _s
from fs.erp.service import _read, invalid, not_found

ZERO = Decimal(0)
CARD_CREDIT = "CARD_PAYABLE"  # 카드 사용액은 미지급금이다. 현금이 나간 것이 아니다.
VAT_ACCOUNT = "VAT_RECEIVABLE"

BANK_TXN_SQL = """
SELECT t.id, t.bank_account_id, t.txn_on, t.direction, t.amount, t.currency,
       t.counterparty, t.memo, t.receipt_id, t.payment_id, t.journal_entry_id,
       b.code bank_code, b.alias bank_alias, b.masked_no,
       r.receipt_no, y.payment_no
FROM erp.bank_transaction t
JOIN erp.bank_account b ON b.workspace_id=t.workspace_id
 AND b.generation_id=t.generation_id AND b.id=t.bank_account_id
LEFT JOIN erp.receipt r ON r.workspace_id=t.workspace_id
 AND r.generation_id=t.generation_id AND r.id=t.receipt_id
LEFT JOIN erp.payment y ON y.workspace_id=t.workspace_id
 AND y.generation_id=t.generation_id AND y.id=t.payment_id
WHERE t.workspace_id=:w AND t.generation_id=:g
ORDER BY t.txn_on DESC, t.id DESC"""

CARD_TXN_SQL = """
SELECT c.id, c.corporate_card_id, c.used_on, c.merchant, c.currency, c.supply_amount,
       c.tax_amount, c.total_amount, c.expense_account_id, c.department_id,
       c.project_id, c.status, c.journal_entry_id,
       k.code card_code, k.alias card_alias, k.last4,
       a.account_code, a.account_name, d.code department_code, p.code project_code
FROM erp.card_transaction c
JOIN erp.corporate_card k ON k.workspace_id=c.workspace_id
 AND k.generation_id=c.generation_id AND k.id=c.corporate_card_id
LEFT JOIN erp.account a ON a.workspace_id=c.workspace_id
 AND a.generation_id=c.generation_id AND a.id=c.expense_account_id
LEFT JOIN erp.department d ON d.workspace_id=c.workspace_id
 AND d.generation_id=c.generation_id AND d.id=c.department_id
LEFT JOIN erp.project p ON p.workspace_id=c.workspace_id
 AND p.generation_id=c.generation_id AND p.id=c.project_id
WHERE c.workspace_id=:w AND c.generation_id=:g
ORDER BY c.used_on DESC, c.id DESC"""


# ---- E-39 계좌 입출금 ----
def list_bank_transactions(context) -> list[dict[str, Any]]:
    with _read() as connection:
        return _rows(
            connection, BANK_TXN_SQL, _s(read_scope(connection, context, MODULE))
        )


def _one_txn(connection, scoped, row_id: int) -> dict[str, Any]:
    found = _rows(
        connection,
        BANK_TXN_SQL.replace("ORDER BY", "AND t.id=:id ORDER BY"),
        {**_s(scoped), "id": row_id},
    )
    if not found:
        raise not_found()
    return found[0]


def _linked(connection, scoped, values: dict[str, Any]) -> tuple[str, Decimal, str]:
    """수금·지급과 이으면 방향·금액은 문서가 정한다. 손으로 적은 값은 버린다."""
    for field, money, direction, no in (
        ("receipt_id", "receipt", "IN", "receipt_no"),
        ("payment_id", "payment", "OUT", "payment_no"),
    ):
        if not values.get(field):
            continue
        found = connection.execute(
            text(
                f"SELECT amount, status, {no} doc FROM erp.{money} WHERE {_S} AND id=:id"
            ),
            {**_s(scoped), "id": values[field]},
        ).first()
        if found is None:
            raise not_found()
        if found.status != "confirmed":
            raise _locked("확정한 문서만 이을 수 있습니다.", "DOC_NOT_CONFIRMED")
        return direction, Decimal(found.amount), found.doc
    return values["direction"], Decimal(values["amount"]), ""


def add_bank_transaction(context, values: dict[str, Any], key: str):
    def run(connection, scoped):
        if values.get("receipt_id") and values.get("payment_id"):
            raise invalid("paymentId", "수금과 지급을 함께 이을 수 없습니다.")
        if not connection.execute(
            text(f"SELECT 1 FROM erp.bank_account WHERE {_S} AND id=:id AND is_active"),
            {**_s(scoped), "id": values["bank_account_id"]},
        ).first():
            raise invalid("bankAccountId", "사용 중인 계좌를 선택하세요.")
        direction, amount, doc = _linked(connection, scoped, values)
        if amount <= 0:
            raise invalid("amount", "금액은 0보다 커야 합니다.")
        row_id = connection.execute(
            text(
                "INSERT INTO erp.bank_transaction (workspace_id, generation_id, "
                "bank_account_id, txn_on, direction, amount, counterparty, memo, "
                "receipt_id, payment_id) VALUES (:w, :g, :account, :on, :direction, "
                ":amount, :counterparty, :memo, :receipt, :payment) RETURNING id"
            ),
            {
                **_s(scoped),
                "account": values["bank_account_id"],
                "on": values["txn_on"],
                "direction": direction,
                "amount": amount,
                "counterparty": values.get("counterparty"),
                "memo": values.get("memo") or (f"{doc} 연결" if doc else None),
                "receipt": values.get("receipt_id"),
                "payment": values.get("payment_id"),
            },
        ).scalar_one()
        return _one_txn(connection, scoped, row_id), "bank_transaction", row_id

    return _action(context, "erp.bank_transaction.create", key, values, run, 201)


def delete_bank_transaction(context, row_id: int, key: str) -> None:
    def run(connection, scoped):
        _one_txn(connection, scoped, row_id)
        connection.execute(
            text(f"DELETE FROM erp.bank_transaction WHERE {_S} AND id=:id"),
            {**_s(scoped), "id": row_id},
        )
        return {}, "bank_transaction", row_id

    _action(context, "erp.bank_transaction.delete", key, {"id": row_id}, run, 204)


# ---- E-40 법인카드 사용 내역 ----
def list_card_transactions(context) -> list[dict[str, Any]]:
    with _read() as connection:
        return _rows(
            connection, CARD_TXN_SQL, _s(read_scope(connection, context, MODULE))
        )


def _one_card(connection, scoped, row_id: int) -> dict[str, Any]:
    found = _rows(
        connection,
        CARD_TXN_SQL.replace("ORDER BY", "AND c.id=:id ORDER BY"),
        {**_s(scoped), "id": row_id},
    )
    if not found:
        raise not_found()
    return found[0]


def add_card_transaction(context, values: dict[str, Any], key: str):
    def run(connection, scoped):
        if not connection.execute(
            text(
                f"SELECT 1 FROM erp.corporate_card WHERE {_S} AND id=:id AND is_active"
            ),
            {**_s(scoped), "id": values["corporate_card_id"]},
        ).first():
            raise invalid("corporateCardId", "사용 중인 카드를 선택하세요.")
        supply, tax = Decimal(values["supply_amount"]), Decimal(values["tax_amount"])
        if supply + tax <= 0:
            raise invalid("supplyAmount", "금액은 0보다 커야 합니다.")
        row_id = connection.execute(
            text(
                "INSERT INTO erp.card_transaction (workspace_id, generation_id, "
                "corporate_card_id, used_on, merchant, supply_amount, tax_amount, "
                "total_amount, expense_account_id, department_id, project_id) "
                "VALUES (:w, :g, :card, :on, :merchant, :supply, :tax, :total, "
                ":account, :department, :project) RETURNING id"
            ),
            {
                **_s(scoped),
                "card": values["corporate_card_id"],
                "on": values["used_on"],
                "merchant": values["merchant"],
                "supply": supply,
                "tax": tax,
                "total": supply + tax,
                "account": values.get("expense_account_id"),
                "department": values.get("department_id"),
                "project": values.get("project_id"),
            },
        ).scalar_one()
        return _one_card(connection, scoped, row_id), "card_transaction", row_id

    return _action(context, "erp.card_transaction.create", key, values, run, 201)


def _account_id(connection, scoped, code: str) -> int | None:
    return connection.execute(
        text(
            f"SELECT id FROM erp.account WHERE {_S} AND account_code=:code AND is_active"
        ),
        {**_s(scoped), "code": code},
    ).scalar_one_or_none()


def post_card(context, row_id: int, key: str):
    """비용 전표를 만든다. 비용 계정은 사람이 고른 것이고, 상대는 미지급금이다."""

    def run(connection, scoped):
        row = _one_card(connection, scoped, row_id)
        if row["status"] != "draft":
            raise _locked("작성 중인 사용 내역만 전표로 만듭니다.", "NOT_DRAFT")
        if not row["expenseAccountId"]:
            raise invalid("expenseAccountId", "비용 계정을 먼저 고르세요.")
        if posting.month_closed(connection, scoped, row["usedOn"]):
            raise _locked(
                "마감한 달에는 전표를 넣을 수 없습니다.", posting.MONTH_CLOSED
            )
        credit = _account_id(connection, scoped, CARD_CREDIT)
        if credit is None:
            raise _locked(
                f"{CARD_CREDIT} 계정이 없거나 사용 중지됐습니다(E-18).",
                posting.NO_ACCOUNT,
            )
        lines = [
            {
                "account_id": row["expenseAccountId"],
                "side": "DEBIT",
                "amount": Decimal(row["supplyAmount"]),
                "department_id": row["departmentId"],
                "project_id": row["projectId"],
                "memo": row["merchant"],
            }
        ]
        tax = Decimal(row["taxAmount"])
        if tax:
            vat = _account_id(connection, scoped, VAT_ACCOUNT)
            if vat is None:
                raise _locked(
                    f"{VAT_ACCOUNT} 계정이 없거나 사용 중지됐습니다(E-18).",
                    posting.NO_ACCOUNT,
                )
            lines.append(
                {"account_id": vat, "side": "DEBIT", "amount": tax, "memo": None}
            )
        lines.append(
            {
                "account_id": credit,
                "side": "CREDIT",
                "amount": Decimal(row["totalAmount"]),
                "memo": None,
            }
        )
        entry_id = posting.write_entry(
            connection,
            scoped,
            entry_kind="CARD",
            entry_date=row["usedOn"],
            lines=lines,
            description=f"법인카드 {row['last4']} {row['merchant']}",
            source_kind="card_transaction",
            source_id=row_id,
            department_id=row["departmentId"],
        )
        connection.execute(
            text(
                "UPDATE erp.card_transaction SET status='posted', "
                f"journal_entry_id=:entry WHERE {_S} AND id=:id"
            ),
            {**_s(scoped), "id": row_id, "entry": entry_id},
        )
        return _one_card(connection, scoped, row_id), "card_transaction", row_id

    return _action(context, "erp.card_transaction.post", key, {"id": row_id}, run)


def exclude_card(context, row_id: int, key: str):
    """업무와 무관한 사용은 제외한다. 지우지 않는다 — 명세에는 남아 있기 때문이다."""

    def run(connection, scoped):
        row = _one_card(connection, scoped, row_id)
        if row["status"] != "draft":
            raise _locked("작성 중인 사용 내역만 제외합니다.", "NOT_DRAFT")
        connection.execute(
            text(
                f"UPDATE erp.card_transaction SET status='excluded' WHERE {_S} AND id=:id"
            ),
            {**_s(scoped), "id": row_id},
        )
        return _one_card(connection, scoped, row_id), "card_transaction", row_id

    return _action(context, "erp.card_transaction.exclude", key, {"id": row_id}, run)


# ---- E-41 자금 계획 ----
DUE_SQL = """
SELECT due_date expected_on, '{direction}' direction, sum(balance) amount
FROM ({open_sql}) v
WHERE balance > 0 AND due_date IS NOT NULL AND due_date BETWEEN :date_from AND :date_to
GROUP BY due_date"""
PLAN_SQL = """
SELECT i.expected_on, i.direction, i.amount, i.memo, b.alias bank_alias
FROM erp.cash_plan_item i
LEFT JOIN erp.bank_account b ON b.workspace_id=i.workspace_id
 AND b.generation_id=i.generation_id AND b.id=i.bank_account_id
WHERE i.workspace_id=:w AND i.generation_id=:g
  AND i.expected_on BETWEEN :date_from AND :date_to"""
BALANCE_SQL = f"""
SELECT coalesce(sum(CASE WHEN direction='IN' THEN amount ELSE -amount END), 0) balance
FROM erp.bank_transaction WHERE {_S} AND txn_on < :date_from"""


def cash_plan(context, date_from: date, date_to: date):
    """F83. 손으로 적은 예정과 채권·채무 만기를 날짜별로 합쳐 잔고 추이를 본다."""
    params: dict[str, Any] = {"date_from": date_from, "date_to": date_to}
    with _read() as connection:
        scoped = read_scope(connection, context, MODULE)
        opening = Decimal(
            connection.execute(text(BALANCE_SQL), {**_s(scoped), **params}).scalar_one()
        )
        rows = _rows(connection, PLAN_SQL, {**_s(scoped), **params})
        for side, direction in ((RECEIVABLE, "IN"), (PAYABLE, "OUT")):
            rows += [
                {**r, "memo": f"{side.label} 만기", "bankAlias": None}
                for r in _rows(
                    connection,
                    DUE_SQL.format(
                        direction=direction, open_sql=_open_sql(side).strip()
                    ),
                    {**_s(scoped), **params},
                )
            ]
    days: dict[str, dict[str, Any]] = {}
    for row in sorted(rows, key=lambda r: r["expectedOn"]):
        day = days.setdefault(
            row["expectedOn"],
            {"expectedOn": row["expectedOn"], "in": ZERO, "out": ZERO, "items": []},
        )
        day["in" if row["direction"] == "IN" else "out"] += Decimal(row["amount"])
        day["items"].append(row)
    balance = opening
    out = []
    for day in days.values():
        balance += day["in"] - day["out"]
        out.append(
            {
                **day,
                "in": str(day["in"]),
                "out": str(day["out"]),
                "balance": str(balance),
            }
        )
    return {
        "from": date_from.isoformat(),
        "to": date_to.isoformat(),
        "opening": str(opening),
        "closing": str(balance),
        "days": out,
    }
