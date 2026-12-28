"""운임·비용·정산 (DSN-23 F31~F33, 화면 R-08·R-09).

- **운임은 운행이 끝난 자리에서 생긴다**(F31). 운임표에서 BASE 한 줄과 경유지 수만큼의
  EXTRA_STOP 한 줄을 만든다. 대기(WAITING)와 자차 운행비(TOLL·FUEL)는 사람이 R-08에서 적는다.
- **맞는 운임표가 없으면 0원짜리 줄을 만들지 않는다.** 0원은 "공짜로 갔다"는 뜻이라 거짓말이
  된다. 줄이 없는 것이 '아직 모른다'는 뜻이고, R-08이 그렇게 말한다.
- **확정한 정산에 들어간 배차의 비용은 바뀌지 않는다**(`tms.dispatch.settlement_id`).
  정정은 정산을 취소하고 다시 만든다.
"""

from __future__ import annotations

from datetime import UTC, datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import Connection, text

from fs.common.auth import AuthContext
from fs.common.engine import action, read
from fs.common.master import present
from fs.common.scope import read_scope
from fs.tms.service import _S, MODULE, _conflict, _invalid, _missing, _row, _scope

# 사람이 적는 비용. BASE·EXTRA_STOP는 운행 완료가 만든다 — 손으로 넣지 못한다.
MANUAL_KINDS = ("WAITING", "TOLL", "FUEL", "OTHER")

_CHARGE_SQL = """
SELECT id, dispatch_id, kind, amount, currency, note, created_at
FROM tms.dispatch_charge
WHERE workspace_id=:w AND generation_id=:g AND dispatch_id=:d ORDER BY id
"""


def _now() -> datetime:
    return datetime.now(UTC)


def _dispatch(connection: Connection, scoped: AuthContext, no: str) -> dict[str, Any]:
    found = _row(
        connection,
        scoped,
        "SELECT d.*, v.tonnage, v.ownership, v.carrier_id FROM tms.dispatch d "
        "JOIN tms.vehicle v ON v.workspace_id=d.workspace_id "
        " AND v.generation_id=d.generation_id AND v.id=d.vehicle_id "
        "WHERE d.workspace_id=:w AND d.generation_id=:g AND d.dispatch_no=:no",
        no=no,
    )
    if found is None:
        raise _missing("배차를 찾을 수 없습니다.")
    return found


def _locked(connection: Connection, scoped: AuthContext, dispatch: dict[str, Any]):
    """확정된 정산에 들어간 배차인가. 들어갔으면 비용은 더 바뀌지 않는다."""
    if dispatch["settlement_id"] is None:
        return
    found = _row(
        connection,
        scoped,
        f"SELECT settlement_no, status FROM tms.settlement WHERE {_S} AND id=:id",
        id=dispatch["settlement_id"],
    )
    if found and found["status"] == "confirmed":
        raise _conflict(
            f"{found['settlement_no']} 정산에 확정된 배차입니다. "
            "비용을 고치려면 정산을 먼저 취소하세요.",
            "SETTLEMENT_CONFIRMED",
        )


def make_freight(connection: Connection, scoped: AuthContext, dispatch_id: int) -> None:
    """운행 완료 때 운임 줄을 만든다. 권역은 **마지막 방문지**, 톤수는 차량, 적용일은 운행일이다.

    맞는 운임표가 없으면 **아무 줄도 만들지 않는다**. 이미 만든 운행에는 다시 만들지 않는다.
    """
    made = connection.execute(
        text(
            f"SELECT 1 FROM tms.dispatch_charge WHERE {_S} AND dispatch_id=:d "
            "AND kind IN ('BASE', 'EXTRA_STOP') LIMIT 1"
        ),
        {**_scope(scoped), "d": dispatch_id},
    ).first()
    if made:
        return
    last = (
        connection.execute(
            text(
                "SELECT p.zone_id, count(*) OVER () stops FROM tms.dispatch_stop s "
                "JOIN tms.delivery_point p ON p.workspace_id=s.workspace_id "
                " AND p.generation_id=s.generation_id AND p.id=s.delivery_point_id "
                "WHERE s.workspace_id=:w AND s.generation_id=:g AND s.dispatch_id=:d "
                " AND s.status <> 'CANCELLED' ORDER BY s.seq DESC LIMIT 1"
            ),
            {**_scope(scoped), "d": dispatch_id},
        )
        .mappings()
        .first()
    )
    if last is None:
        return
    head = (
        connection.execute(
            text(
                "SELECT d.dispatch_on, v.tonnage FROM tms.dispatch d "
                "JOIN tms.vehicle v ON v.workspace_id=d.workspace_id "
                " AND v.generation_id=d.generation_id AND v.id=d.vehicle_id "
                "WHERE d.workspace_id=:w AND d.generation_id=:g AND d.id=:d"
            ),
            {**_scope(scoped), "d": dispatch_id},
        )
        .mappings()
        .one()
    )
    rate = (
        connection.execute(
            text(
                f"SELECT base_rate, extra_stop_rate FROM tms.freight_rate WHERE {_S} "
                "AND zone_id=:zone AND tonnage=:tonnage AND valid_from<=:on "
                "ORDER BY valid_from DESC LIMIT 1"
            ),
            {
                **_scope(scoped),
                "zone": last["zone_id"],
                "tonnage": head["tonnage"],
                "on": head["dispatch_on"],
            },
        )
        .mappings()
        .first()
    )
    if rate is None:
        return
    rows = [("BASE", Decimal(str(rate["base_rate"])), "기본 운임")]
    extra = last["stops"] - 1
    if extra > 0 and rate["extra_stop_rate"]:
        rows.append(
            (
                "EXTRA_STOP",
                Decimal(str(rate["extra_stop_rate"])) * extra,
                f"경유지 {extra}곳",
            )
        )
    for kind, amount, note in rows:
        connection.execute(
            text(
                "INSERT INTO tms.dispatch_charge (workspace_id, generation_id, "
                " dispatch_id, kind, amount, note) "
                "VALUES (:w, :g, :d, :kind, :amount, :note)"
            ),
            {
                **_scope(scoped),
                "d": dispatch_id,
                "kind": kind,
                "amount": amount,
                "note": note,
            },
        )


# ── R-08 운행 비용 ────────────────────────────────────────────────────────────


def charges(context: AuthContext, no: str) -> dict[str, Any]:
    """배차 하나의 비용 줄과 합계. 확정된 정산에 들어갔으면 `settlementNo`가 붙는다."""
    with read() as connection:
        scoped = read_scope(connection, context, MODULE)
        head = _dispatch(connection, scoped, no)
        rows = [
            present(dict(r))
            for r in connection.execute(
                text(_CHARGE_SQL), {**_scope(scoped), "d": head["id"]}
            ).mappings()
        ]
        settled = None
        if head["settlement_id"] is not None:
            settled = _row(
                connection,
                scoped,
                f"SELECT settlement_no, status FROM tms.settlement WHERE {_S} AND id=:id",
                id=head["settlement_id"],
            )
        return {
            "dispatchNo": no,
            "status": head["status"],
            "ownership": head["ownership"],
            "rows": rows,
            "totalAmount": str(sum((Decimal(r["amount"]) for r in rows), Decimal(0))),
            "currency": "KRW",
            "settlementNo": None if settled is None else settled["settlement_no"],
            "locked": settled is not None and settled["status"] == "confirmed",
        }


def add_charge(
    context: AuthContext, no: str, values: dict[str, Any], key: str
) -> dict[str, Any]:
    """대기·유류·통행료 등을 사람이 적는다. 운임(BASE·EXTRA_STOP)은 여기로 넣지 못한다."""

    def run(connection: Connection, scoped: AuthContext):
        head = _dispatch(connection, scoped, no)
        if head["status"] != "COMPLETED":
            raise _conflict(
                "운행이 끝난 뒤에 비용을 적습니다.", "DISPATCH_NOT_COMPLETED"
            )
        _locked(connection, scoped, head)
        if values["kind"] not in MANUAL_KINDS:
            raise _invalid("kind", "운임은 운행 완료 때 운임표로 만들어집니다.")
        row_id = connection.execute(
            text(
                "INSERT INTO tms.dispatch_charge (workspace_id, generation_id, "
                " dispatch_id, kind, amount, note) "
                "VALUES (:w, :g, :d, :kind, :amount, :note) RETURNING id"
            ),
            {
                **_scope(scoped),
                "d": head["id"],
                "kind": values["kind"],
                "amount": values["amount"],
                "note": values.get("note"),
            },
        ).scalar_one()
        return {"id": row_id}, "dispatch_charge", row_id

    return action(
        MODULE, context, "tms.charge.add", key, {"no": no, **values}, run, 201
    )


def delete_charge(context: AuthContext, no: str, row_id: int, key: str) -> None:
    def run(connection: Connection, scoped: AuthContext):
        head = _dispatch(connection, scoped, no)
        _locked(connection, scoped, head)
        found = _row(
            connection,
            scoped,
            f"SELECT kind FROM tms.dispatch_charge WHERE {_S} AND id=:id "
            "AND dispatch_id=:d",
            id=row_id,
            d=head["id"],
        )
        if found is None:
            raise _missing("비용 줄을 찾을 수 없습니다.")
        if found["kind"] not in MANUAL_KINDS:
            raise _conflict("운임표가 만든 줄은 지우지 않습니다.", "CHARGE_NOT_MANUAL")
        connection.execute(
            text(f"DELETE FROM tms.dispatch_charge WHERE {_S} AND id=:id"),
            {**_scope(scoped), "id": row_id},
        )
        return {}, "dispatch_charge", row_id

    action(MODULE, context, "tms.charge.delete", key, {"no": no, "id": row_id}, run)


# ── R-09 운송사 정산 ──────────────────────────────────────────────────────────

_SETTLEMENT_SQL = """
SELECT t.id, t.settlement_no, t.settle_month, t.total_amount, t.currency, t.status,
       t.confirmed_at, t.cancel_reason, c.code carrier_code, c.name carrier_name,
       c.erp_partner_code,
       (SELECT count(*) FROM tms.dispatch d WHERE d.workspace_id=t.workspace_id
          AND d.generation_id=t.generation_id AND d.settlement_id=t.id) dispatch_count
FROM tms.settlement t
JOIN tms.carrier c ON c.workspace_id=t.workspace_id
 AND c.generation_id=t.generation_id AND c.id=t.carrier_id
WHERE t.workspace_id=:w AND t.generation_id=:g
"""

# 정산 대상 = 그 달 운행을 마친 그 운송사 용차. 이미 다른 정산에 들어간 배차는 빼지 않는다
# — 확정이 1건뿐이라 취소한 정산의 배차는 settlement_id가 비어 있다.
_SETTLE_TARGETS = """
SELECT d.id, d.dispatch_no, d.dispatch_on, d.direction,
       COALESCE((SELECT sum(ch.amount) FROM tms.dispatch_charge ch
                 WHERE ch.workspace_id=d.workspace_id
                   AND ch.generation_id=d.generation_id AND ch.dispatch_id=d.id), 0) amount
FROM tms.dispatch d
JOIN tms.vehicle v ON v.workspace_id=d.workspace_id
 AND v.generation_id=d.generation_id AND v.id=d.vehicle_id
WHERE d.workspace_id=:w AND d.generation_id=:g AND d.status='COMPLETED' AND v.carrier_id=:carrier
  AND to_char(d.dispatch_on, 'YYYY-MM')=:month
ORDER BY d.dispatch_on, d.dispatch_no
"""


def settlements(context: AuthContext, month: str | None = None) -> list[dict[str, Any]]:
    where = "" if month is None else " AND t.settle_month=:month"
    with read() as connection:
        scoped = read_scope(connection, context, MODULE)
        rows = connection.execute(
            text(_SETTLEMENT_SQL + where + " ORDER BY t.settle_month DESC, c.code"),
            {**_scope(scoped), **({} if month is None else {"month": month})},
        ).mappings()
        return [present({k: v for k, v in r.items() if k != "id"}) for r in rows]


def settlement(context: AuthContext, no: str) -> dict[str, Any]:
    with read() as connection:
        scoped = read_scope(connection, context, MODULE)
        head = _row(
            connection, scoped, _SETTLEMENT_SQL + " AND t.settlement_no=:no", no=no
        )
        if head is None:
            raise _missing("정산서를 찾을 수 없습니다.")
        rows = connection.execute(
            text(
                "SELECT d.dispatch_no, d.dispatch_on, d.direction, "
                " COALESCE((SELECT sum(ch.amount) FROM tms.dispatch_charge ch "
                "   WHERE ch.workspace_id=d.workspace_id "
                "     AND ch.generation_id=d.generation_id AND ch.dispatch_id=d.id), 0) amount "
                "FROM tms.dispatch d WHERE d.workspace_id=:w AND d.generation_id=:g "
                " AND d.settlement_id=:id "
                "ORDER BY d.dispatch_on, d.dispatch_no"
            ),
            {**_scope(scoped), "id": head["id"]},
        ).mappings()
        data = present({k: v for k, v in head.items() if k != "id"})
        data["dispatches"] = [present(dict(r)) for r in rows]
        return data


def _next_no(connection: Connection, scoped: AuthContext, month: str) -> str:
    prefix = f"ST-{month.replace('-', '')}-"
    used = connection.execute(
        text(
            f"SELECT settlement_no FROM tms.settlement WHERE {_S} "
            "AND settlement_no LIKE :prefix ORDER BY settlement_no DESC LIMIT 1"
        ),
        {**_scope(scoped), "prefix": prefix + "%"},
    ).scalar_one_or_none()
    return f"{prefix}{(int(used[-3:]) + 1) if used else 1:03d}"


def create_settlement(
    context: AuthContext, values: dict[str, Any], key: str
) -> dict[str, Any]:
    """그 달 운행을 마친 그 운송사 용차의 비용을 모아 작성한다. 확정 전에는 고쳐 만들 수 있다."""

    def run(connection: Connection, scoped: AuthContext):
        carrier = _row(
            connection,
            scoped,
            f"SELECT id, name FROM tms.carrier WHERE {_S} AND id=:id",
            id=values["carrier_id"],
        )
        if carrier is None:
            raise _invalid("carrier_id", "현재 공간에서 쓰는 운송사를 고르세요.")
        month = values["settle_month"]
        done = _row(
            connection,
            scoped,
            f"SELECT settlement_no, status FROM tms.settlement WHERE {_S} "
            "AND carrier_id=:c AND settle_month=:m AND status<>'cancelled'",
            c=carrier["id"],
            m=month,
        )
        if done:
            raise _conflict(
                f"{month} {carrier['name']} 정산 {done['settlement_no']}이 이미 있습니다. "
                "다시 만들려면 그 정산을 취소하세요.",
                "SETTLEMENT_EXISTS",
            )
        targets = (
            connection.execute(
                text(_SETTLE_TARGETS),
                {**_scope(scoped), "carrier": carrier["id"], "month": month},
            )
            .mappings()
            .all()
        )
        if not targets:
            raise _conflict(
                f"{month}에 운행을 마친 {carrier['name']} 배차가 없습니다.",
                "NOTHING_TO_SETTLE",
            )
        total = sum((Decimal(str(t["amount"])) for t in targets), Decimal(0))
        no = _next_no(connection, scoped, month)
        row_id = connection.execute(
            text(
                "INSERT INTO tms.settlement (workspace_id, generation_id, "
                " settlement_no, carrier_id, settle_month, total_amount, status) "
                "VALUES (:w, :g, :no, :c, :m, :amount, 'draft') RETURNING id"
            ),
            {
                **_scope(scoped),
                "no": no,
                "c": carrier["id"],
                "m": month,
                "amount": total,
            },
        ).scalar_one()
        connection.execute(
            text(
                f"UPDATE tms.dispatch SET settlement_id=:s WHERE {_S} "
                "AND id = ANY(:ids) AND settlement_id IS NULL"
            ),
            {**_scope(scoped), "s": row_id, "ids": [t["id"] for t in targets]},
        )
        head = _row(connection, scoped, _SETTLEMENT_SQL + " AND t.id=:id", id=row_id)
        return (
            present({k: v for k, v in head.items() if k != "id"}),
            "settlement",
            row_id,
        )

    return action(MODULE, context, "tms.settlement.create", key, values, run, 201)


def _settlement_row(connection: Connection, scoped: AuthContext, no: str):
    found = _row(
        connection, scoped, _SETTLEMENT_SQL + " AND t.settlement_no=:no", no=no
    )
    if found is None:
        raise _missing("정산서를 찾을 수 없습니다.")
    return found


def confirm_settlement(context: AuthContext, no: str, key: str) -> dict[str, Any]:
    """확정. 이때부터 그 배차들의 비용은 바뀌지 않고, ERP가 직접 매입으로 읽는다(Q5)."""

    def run(connection: Connection, scoped: AuthContext):
        head = _settlement_row(connection, scoped, no)
        if head["status"] != "draft":
            raise _conflict(
                "작성 중인 정산만 확정할 수 있습니다.", "SETTLEMENT_NOT_DRAFT"
            )
        connection.execute(
            text(
                f"UPDATE tms.settlement SET status='confirmed', confirmed_at=:at "
                f"WHERE {_S} AND id=:id"
            ),
            {**_scope(scoped), "id": head["id"], "at": _now()},
        )
        return (
            present(
                {
                    k: v
                    for k, v in _settlement_row(connection, scoped, no).items()
                    if k != "id"
                }
            ),
            "settlement",
            head["id"],
        )

    return action(MODULE, context, "tms.settlement.confirm", key, {"no": no}, run)


def cancel_settlement(
    context: AuthContext, no: str, reason: str, key: str
) -> dict[str, Any]:
    """취소. 배차를 놓아 주므로 비용을 고치고 다시 작성할 수 있다."""

    def run(connection: Connection, scoped: AuthContext):
        head = _settlement_row(connection, scoped, no)
        if head["status"] == "cancelled":
            raise _conflict("이미 취소한 정산입니다.", "SETTLEMENT_CANCELLED")
        connection.execute(
            text(
                f"UPDATE tms.dispatch SET settlement_id=NULL WHERE {_S} AND settlement_id=:id"
            ),
            {**_scope(scoped), "id": head["id"]},
        )
        connection.execute(
            text(
                f"UPDATE tms.settlement SET status='cancelled', confirmed_at=NULL, "
                f" cancel_reason=:reason WHERE {_S} AND id=:id"
            ),
            {**_scope(scoped), "id": head["id"], "reason": reason},
        )
        return (
            present(
                {
                    k: v
                    for k, v in _settlement_row(connection, scoped, no).items()
                    if k != "id"
                }
            ),
            "settlement",
            head["id"],
        )

    return action(
        MODULE, context, "tms.settlement.cancel", key, {"no": no, "reason": reason}, run
    )


def settle_targets(context: AuthContext, carrier_id: int, month: str) -> dict[str, Any]:
    """R-09 미리보기 — 그 달 그 운송사의 완료 배차와 비용 합."""
    with read() as connection:
        scoped = read_scope(connection, context, MODULE)
        rows = connection.execute(
            text(_SETTLE_TARGETS),
            {**_scope(scoped), "carrier": carrier_id, "month": month},
        ).mappings()
        rows = [present({k: v for k, v in r.items() if k != "id"}) for r in rows]
        return {
            "month": month,
            "rows": rows,
            "totalAmount": str(sum((Decimal(r["amount"]) for r in rows), Decimal(0))),
            "currency": "KRW",
        }
