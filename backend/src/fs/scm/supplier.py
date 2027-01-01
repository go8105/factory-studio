"""공급처 성과 — SC-08 (DSN-26 F33, Q6).

ERP 발주와 WMS 입고를 맞대 그 달의 납기 준수율·평균 리드타임을 내고, QMS 품질 등급을 얹어
종합 점수를 낸다. 셋 다 남의 실적이다 — SCM은 맞대 보고 적어 둘 뿐이다.

**본 것만 말한다.** 그 달에 입고가 한 건도 없는 공급처는 점수를 내지 않는다 — 납기 준수율 0%는
"다 늦었다"는 뜻이지 "아무것도 안 왔다"는 뜻이 아니다.
"""

from __future__ import annotations

from datetime import date, timedelta
from decimal import Decimal
from typing import Any

from sqlalchemy import Connection, text

from fs.common.auth import AuthContext
from fs.common.engine import action, read
from fs.common.master import present
from fs.common.scope import read_scope
from fs.erp import interface as erp
from fs.qms import interface as qms
from fs.scm import statistics as st
from fs.scm.service import _S, MODULE, _conflict, _on, _scope
from fs.wms import interface as wms

_LIST = f"""
SELECT s.id, s.score_month, s.partner_code, s.po_line_count, s.on_time_rate,
       s.avg_lead_time_days, s.quality_grade, s.score, s.grade, s.created_at
FROM scm.supplier_score s WHERE {_on("s")}
"""


def scores(
    context: AuthContext,
    *,
    month: str | None = None,
    offset: int = 0,
    limit: int = 50,
) -> tuple[list[dict[str, Any]], int]:
    where, params = "", {"offset": offset, "limit": limit}
    if month:
        where = " AND s.score_month=:month"
        params["month"] = month
    with read() as connection:
        scoped = read_scope(connection, context, MODULE)
        params.update(_scope(scoped))
        total = connection.execute(
            text(f"SELECT count(*) FROM scm.supplier_score s WHERE {_on('s')}{where}"),
            params,
        ).scalar_one()
        rows = connection.execute(
            text(
                _LIST
                + where
                + " ORDER BY s.score_month DESC, s.score DESC, s.partner_code "
                "OFFSET :offset LIMIT :limit"
            ),
            params,
        ).mappings()
        return [present(row) for row in rows], total


def month_range(month: str) -> tuple[date, date]:
    """'YYYY-MM'의 첫날과 마지막 날(양끝 포함)."""
    year, number = int(month[:4]), int(month[5:7])
    first = date(year, number, 1)
    after = date(year + 1, 1, 1) if number == 12 else date(year, number + 1, 1)
    return first, after - timedelta(days=1)


def _contract_days(connection: Connection, scoped: AuthContext) -> dict[str, Decimal]:
    """공급처별 계약 리드타임 평균. 등록하지 않았으면 키가 없다 — 리드타임 점수를 빼는 근거다."""
    return {
        row[0]: Decimal(str(row[1]))
        for row in connection.execute(
            text(
                f"SELECT partner_code, avg(contract_lead_time_days) FROM scm.supplier_item "
                f"WHERE {_S} GROUP BY partner_code"
            ),
            _scope(scoped),
        )
    }


def _po_lines(orders: list[dict[str, Any]]):
    """발주 줄을 `{(발주번호, 품목): (주문일, 납기)}`로. 납기는 줄 것이 있으면 줄 것을 쓴다."""
    found: dict[tuple[str, str], tuple[date, date | None]] = {}
    for order in orders:
        ordered = date.fromisoformat(order["orderedOn"])
        for line in order["lines"]:
            due = line["dueOn"] or order["dueOn"]
            found[(order["poNo"], line["itemCode"])] = (
                ordered,
                None if due is None else date.fromisoformat(due),
            )
    return found


def _measure(orders, receipts) -> dict[str, dict[str, Any]]:
    """공급처별 `{받은 줄 수, 납기 맞춘 줄 수, 리드타임 합}`. 발주를 못 찾은 입고는 뺀다."""
    po_lines = _po_lines(orders)
    partner_of = {order["poNo"]: order["partnerCode"] for order in orders}
    out: dict[str, dict[str, Any]] = {}
    for notice in receipts:
        po_no = notice["partnerRef"]
        if po_no not in partner_of:
            continue
        inspected = date.fromisoformat(notice["inspectedAt"][:10])
        for line in notice["lines"]:
            key = (po_no, line["itemCode"])
            if key not in po_lines:
                continue
            ordered, due = po_lines[key]
            found = out.setdefault(
                partner_of[po_no], {"count": 0, "onTime": 0, "days": Decimal(0)}
            )
            found["count"] += 1
            # 납기를 적지 않은 줄은 늦었다고 말할 수 없다 — 맞췄다고 본다.
            if due is None or inspected <= due:
                found["onTime"] += 1
            found["days"] += Decimal((inspected - ordered).days)
    return out


_UPSERT = """
INSERT INTO scm.supplier_score (workspace_id, generation_id, score_month, partner_code,
  po_line_count, on_time_rate, avg_lead_time_days, quality_grade, score, grade)
VALUES (:w, :g, :month, :code, :count, :rate, :lead, :quality, :score, :grade)
ON CONFLICT (workspace_id, generation_id, score_month, partner_code)
DO UPDATE SET po_line_count=EXCLUDED.po_line_count, on_time_rate=EXCLUDED.on_time_rate,
  avg_lead_time_days=EXCLUDED.avg_lead_time_days, quality_grade=EXCLUDED.quality_grade,
  score=EXCLUDED.score, grade=EXCLUDED.grade
"""


def evaluate(context: AuthContext, score_month: str, key: str) -> dict[str, Any]:
    """그 달 공급처 성과를 다시 낸다. 돌려주는 것: `{month, scored, qualityOff, noReceipt}`."""

    def run(connection: Connection, scoped: AuthContext):
        orders = erp.purchase_orders(connection, scoped, open_only=False)
        if orders is None:
            raise _conflict("ERP를 켜야 발주를 맞대 볼 수 있습니다.", "ERP_OFF")
        first, last = month_range(score_month)
        receipts = wms.receipts(connection, scoped, first, last)
        if receipts is None:
            raise _conflict("WMS를 켜야 입고를 맞대 볼 수 있습니다.", "WMS_OFF")
        grades = qms.supplier_grades(connection, scoped, score_month)
        contracts = _contract_days(connection, scoped)
        measured = _measure(orders, receipts)
        for code, found in measured.items():
            count = found["count"]
            rate = Decimal(found["onTime"]) / Decimal(count)
            lead = (found["days"] / Decimal(count)).quantize(Decimal("0.1"))
            contract = contracts.get(code)
            ratio = (
                None
                if contract is None
                else min(Decimal(1), contract / max(lead, Decimal("0.1")))
            )
            quality = (grades or {}).get(code, {}).get("grade")
            score, grade = st.supplier_score(rate, ratio, quality)
            connection.execute(
                text(_UPSERT),
                {
                    **_scope(scoped),
                    "month": score_month,
                    "code": code,
                    "count": count,
                    "rate": rate.quantize(Decimal("0.0001")),
                    "lead": lead,
                    "quality": quality,
                    "score": score,
                    "grade": grade,
                },
            )
        result = {
            "month": score_month,
            "scored": len(measured),
            # QMS를 꺼 뒀으면 품질 30점을 빼고 나머지로 환산했다는 뜻이다.
            "qualityOff": grades is None,
            "noReceipt": sorted(
                {order["partnerCode"] for order in orders} - set(measured)
            ),
        }
        return result, "supplier_score", 0

    return action(
        MODULE,
        context,
        "scm.supplier_score.evaluate",
        key,
        {"month": score_month},
        run,
    )
