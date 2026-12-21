"""E-38 채권·채무 조정·연령 분석 (DSN-11 F75·F76).

- **연령 분석은 조회 계산이다.** 만기일과 기준일의 차이로 구간을 나눌 뿐 아무것도 저장하지 않는다.
  잔액은 `receipts._open_sql` 한 벌에서 온다(원금 − 소명 − 조정).
- 조정은 세 가지다. **반품 대변**은 1d가 반품 확정에서 만들고, 여기서는 **상계**와 **대손**을 만든다.
  - **상계**는 같은 거래처의 채권과 채무를 같은 상계 번호로 **한 트랜잭션에** 지운다. 한쪽만 남으면
    잔액이 거짓이 되므로 둘을 따로 만들 수 없게 했다.
  - **대손**은 채권만이다. 받을 수 없다고 적는 것이지 채무가 사라지는 일은 아니다.
- 둘 다 전표가 따라온다(E-18 규칙 OFFSET·BAD_DEBT). 업무는 회계 때문에 막히지 않는다 —
  규칙이 없거나 그 달이 마감됐으면 조정만 남고 전표는 E-31에 사유와 함께 남는다.
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import Any

from sqlalchemy import text

from fs.common.scope import read_scope
from fs.erp import posting
from fs.erp.receipts import PAYABLE, RECEIVABLE, Side, _open_sql
from fs.erp.sales import _S, MODULE, _action, _locked, _rows, _s
from fs.erp.service import _read, invalid, not_found

ZERO = Decimal(0)
# 만기 기준 구간. 숫자는 '기준일 − 만기일'의 일수다(음수는 아직 안 왔다).
BUCKETS = (
    ("NOT_DUE", "미도래", None, 0),
    ("D30", "30일 이내", 1, 30),
    ("D60", "31~60일", 31, 60),
    ("D90", "61~90일", 61, 90),
    ("OVER", "90일 초과", 91, None),
)
SIDES = {"receivable": RECEIVABLE, "payable": PAYABLE}

ADJUST_SQL = """
SELECT j.id, j.{item}_id item_id, j.partner_id, j.adjust_kind, j.amount,
       j.adjusted_on, j.offset_no, j.reason, j.apply_key, j.created_at,
       p.partner_code, p.partner_name
FROM erp.{item}_adjust j
JOIN erp.partner p ON p.workspace_id=j.workspace_id AND p.generation_id=j.generation_id
 AND p.id=j.partner_id
WHERE j.workspace_id=:w AND j.generation_id=:g
ORDER BY j.adjusted_on DESC, j.id DESC"""


def _side(name: str) -> Side:
    found = SIDES.get(name)
    if found is None:
        raise invalid("side", "receivable 또는 payable이어야 합니다.")
    return found


def _bucket(due: date | None, as_of: date) -> str:
    """만기가 없으면 미도래로 본다 — 언제까지인지 모르는 것을 연체라고 부르지 않는다."""
    if due is None:
        return "NOT_DUE"
    days = (as_of - due).days
    for key, _label, low, high in BUCKETS:
        if (low is None or days >= low) and (high is None or days <= high):
            return key
    return "NOT_DUE"


def _open_rows(connection, scoped, side: Side) -> list[dict[str, Any]]:
    return _rows(
        connection,
        _open_sql(side) + " AND balance > 0 ORDER BY due_date NULLS LAST, id",
        _s(scoped),
    )


def aging(context, side_name: str, as_of: date):
    """F75. 거래처별로 만기 구간에 잔액을 담는다. 저장하지 않는다."""
    side = _side(side_name)
    with _read() as connection:
        scoped = read_scope(connection, context, MODULE)
        rows = _open_rows(connection, scoped, side)
        names = {
            r["id"]: r
            for r in _rows(
                connection,
                f"SELECT id, partner_code, partner_name FROM erp.partner WHERE {_S}",
                _s(scoped),
            )
        }
    partners: dict[int, dict[str, Any]] = {}
    totals = dict.fromkeys((key for key, *_ in BUCKETS), ZERO)
    for row in rows:
        bucket = _bucket(
            date.fromisoformat(row["dueDate"]) if row["dueDate"] else None, as_of
        )
        row["bucket"] = bucket
        partner = partners.setdefault(
            row["partnerId"],
            {
                "partnerId": row["partnerId"],
                "partnerCode": names.get(row["partnerId"], {}).get("partnerCode", ""),
                "partnerName": names.get(row["partnerId"], {}).get("partnerName", ""),
                "total": ZERO,
                **dict.fromkeys((key for key, *_ in BUCKETS), ZERO),
            },
        )
        balance = Decimal(row["balance"])
        partner[bucket] += balance
        partner["total"] += balance
        totals[bucket] += balance
    return {
        "asOf": as_of.isoformat(),
        "buckets": [{"key": key, "label": label} for key, label, *_ in BUCKETS],
        "partners": [
            {k: (str(v) if isinstance(v, Decimal) else v) for k, v in partner.items()}
            for partner in sorted(partners.values(), key=lambda p: -p["total"])
        ],
        "totals": {k: str(v) for k, v in totals.items()},
        "total": str(sum(totals.values(), ZERO)),
        "items": rows,
    }


def list_adjusts(context, side_name: str) -> list[dict[str, Any]]:
    side = _side(side_name)
    with _read() as connection:
        scoped = read_scope(connection, context, MODULE)
        return _rows(connection, ADJUST_SQL.format(item=side.open_item), _s(scoped))


def _balance(connection, scoped, side: Side, item_id: int) -> dict[str, Any]:
    found = _rows(
        connection,
        _open_sql(side) + " AND id=:id",
        {**_s(scoped), "id": item_id},
    )
    if not found:
        raise not_found()
    return found[0]


def _write(
    connection,
    scoped,
    side: Side,
    *,
    item: dict[str, Any],
    kind: str,
    amount: Decimal,
    adjusted_on: date,
    apply_key: str,
    offset_no: str | None,
    reason: str,
) -> int:
    if amount <= 0:
        raise invalid("amount", "금액은 0보다 커야 합니다.")
    if amount > Decimal(item["balance"]):
        raise _locked(
            f"{side.label} 잔액({item['balance']}원)보다 큰 금액은 조정할 수 없습니다.",
            "OVER_BALANCE",
            balance=item["balance"],
        )
    return connection.execute(
        text(
            f"INSERT INTO erp.{side.adjust} (workspace_id, generation_id, "
            f"{side.item_fk}, partner_id, adjust_kind, amount, adjusted_on, "
            "offset_no, reason, apply_key) VALUES (:w, :g, :item, :partner, :kind, "
            ":amount, :on, :offset_no, :reason, :apply_key) RETURNING id"
        ),
        {
            **_s(scoped),
            "item": item["id"],
            "partner": item["partnerId"],
            "kind": kind,
            "amount": amount,
            "on": adjusted_on,
            "offset_no": offset_no,
            "reason": reason,
            "apply_key": apply_key,
        },
    ).scalar_one()


def _next_no(connection, scoped, prefix: str, on: date) -> str:
    like = f"{prefix}-{on:%Y%m%d}-%"
    taken = connection.execute(
        text(
            f"SELECT offset_no FROM erp.receivable_adjust WHERE {_S} "
            "AND offset_no LIKE :like ORDER BY offset_no DESC LIMIT 1"
        ),
        {**_s(scoped), "like": like},
    ).scalar_one_or_none()
    return f"{prefix}-{on:%Y%m%d}-{(int(taken[-3:]) if taken else 0) + 1:03d}"


def offset(context, values: dict[str, Any], key: str):
    """F76 상계. 같은 거래처의 채권과 채무를 **한 트랜잭션에** 같은 번호로 지운다."""

    def run(connection, scoped):
        receivable = _balance(connection, scoped, RECEIVABLE, values["receivable_id"])
        payable = _balance(connection, scoped, PAYABLE, values["payable_id"])
        if receivable["partnerId"] != payable["partnerId"]:
            raise invalid("payable_id", "같은 거래처의 채권·채무만 상계합니다.")
        amount = Decimal(values["amount"])
        on = values["adjusted_on"]
        offset_no = _next_no(connection, scoped, "OFF", on)
        reason = values.get("reason") or f"상계 {offset_no}"
        for side, item in ((RECEIVABLE, receivable), (PAYABLE, payable)):
            _write(
                connection,
                scoped,
                side,
                item=item,
                kind="OFFSET",
                amount=amount,
                adjusted_on=on,
                apply_key=f"{offset_no}:{side.open_item}",
                offset_no=offset_no,
                reason=reason,
            )
        made = connection.execute(
            text(f"SELECT id FROM erp.receivable_adjust WHERE {_S} AND offset_no=:no"),
            {**_s(scoped), "no": offset_no},
        ).scalar_one()
        posting.post(connection, scoped, posting.OFFSET, made)
        return (
            {"offsetNo": offset_no, "amount": str(amount)},
            "receivable_adjust",
            made,
        )

    return _action(context, "erp.adjust.offset", key, values, run, 201)


def bad_debt(context, values: dict[str, Any], key: str):
    """F76 대손. 채권만이다 — 받을 수 없다고 적는 것이지 갚을 돈이 사라지지는 않는다."""

    def run(connection, scoped):
        item = _balance(connection, scoped, RECEIVABLE, values["receivable_id"])
        on = values["adjusted_on"]
        made = _write(
            connection,
            scoped,
            RECEIVABLE,
            item=item,
            kind="BAD_DEBT",
            amount=Decimal(values["amount"]),
            adjusted_on=on,
            apply_key=f"BAD:{item['id']}:{on}:{values['amount']}",
            offset_no=None,
            reason=values["reason"],
        )
        posting.post(connection, scoped, posting.BAD_DEBT, made)
        return (
            {"id": made, "amount": values["amount"]},
            "receivable_adjust",
            made,
        )

    return _action(context, "erp.adjust.bad_debt", key, values, run, 201)
