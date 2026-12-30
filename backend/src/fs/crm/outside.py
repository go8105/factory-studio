"""CRM이 밖에서 읽어 오는 것 — 고객 360·등급·거래처 연결·수주 확인 (DSN-25 F04·F14·F51).

CRM은 **남의 전표를 만들지 않는다.** ERP 수주·매출·채권, QMS 클레임, TMS 배송은 모두
읽기만 하고, CRM이 고치는 것은 자기 칸 하나뿐이다 — `crm.account.erp_partner_code`
(ERP가 "CRM에서 가져오기"로 거래처를 만든 뒤, 그 결과를 되읽어 잇는다 · Q1).

**꺼진 솔루션은 0이 아니라 '모름'이다.** 거래가 없는 것과 ERP를 안 쓰는 것은 다르고,
화면이 그 둘을 다르게 적어야 한다.
"""

from __future__ import annotations

from datetime import date, timedelta
from decimal import Decimal
from typing import Any

from sqlalchemy import Connection, text

from fs.common.auth import AuthContext
from fs.common.clock import business_today
from fs.common.engine import action, read
from fs.common.errors import ApiError
from fs.common.scope import read_scope
from fs.crm.sales import OPEN_STAGES
from fs.erp import interface as erp
from fs.qms import interface as qms
from fs.tms import interface as tms

MODULE = "crm"
_S = "workspace_id=:w AND generation_id=:g"

# 등급 = 최근 12개월 ERP 매출(F04). 거래가 없으면 C가 아니라 **등급 없음**이다 —
# 아직 안 판 곳과 조금 판 곳은 다르다.
GRADES = ((Decimal(100000000), "A"), (Decimal(30000000), "B"))


def _s(scoped: AuthContext) -> dict[str, int]:
    return {"w": scoped.workspace_id, "g": scoped.generation_id}


def grade_of(sales_amount: Decimal | None) -> str | None:
    """최근 12개월 매출 → A/B/C. 거래가 없으면(None) 등급도 없다."""
    if sales_amount is None:
        return None
    for floor, name in GRADES:
        if sales_amount >= floor:
            return name
    return "C"


def _year_ago(today: date) -> date:
    return today - timedelta(days=365)


# ---- 고객 360 (F51) ----
_ACCOUNT = """
SELECT a.id, a.code, a.name, a.erp_partner_code FROM crm.account a
WHERE a.workspace_id=:w AND a.generation_id=:g AND a.id=:id
"""


def customer_360(context: AuthContext, account_id: int) -> dict[str, Any]:
    """고객사 하나를 ERP·QMS·TMS까지 한 장에. 꺼진 솔루션은 그 칸이 None이다."""
    with read() as connection:
        scoped = read_scope(connection, context, MODULE)
        account = (
            connection.execute(text(_ACCOUNT), {**_s(scoped), "id": account_id})
            .mappings()
            .first()
        )
        if account is None:
            raise ApiError(404, "NOT_FOUND", "고객사를 찾을 수 없습니다.")
        partner = account["erp_partner_code"]
        today = business_today()

        summary = erp.partner_summary(connection, scoped, [partner] if partner else [])
        recent = erp.sales_summary(connection, scoped, _year_ago(today), today)
        claims = qms.claims(connection, scoped, partner) if partner else None
        deliveries = _deliveries(connection, scoped, partner)

        trade = None if summary is None else summary.get(partner or "")
        year_sales = None
        if recent is not None and partner:
            found = next(
                (p for p in recent["partners"] if p["partnerCode"] == partner), None
            )
            year_sales = None if found is None else Decimal(found["salesAmount"])
        return {
            "accountId": account["id"],
            "code": account["code"],
            "name": account["name"],
            "erpPartnerCode": partner,
            # ERP를 안 쓰면 None, 거래처가 없거나 거래가 없으면 키가 없다 → 빈 dict가 아니라 None.
            "erpOff": summary is None,
            "trade": trade,
            "yearSales": None if year_sales is None else str(year_sales),
            "grade": grade_of(year_sales),
            "qmsOff": claims is None and partner is not None,
            "claims": claims or [],
            "tmsOff": deliveries is None,
            "deliveries": deliveries or [],
        }


def _deliveries(
    connection: Connection, scoped: AuthContext, partner: str | None
) -> list[dict[str, Any]] | None:
    """그 고객에게 간 배송. TMS는 거래처를 모르므로 ERP 출하 지시로 잇는다."""
    finished = tms.deliveries(connection, scoped)
    if finished is None:
        return None
    if not partner:
        return []
    orders = erp.shipment_orders(connection, scoped) or []
    mine = {o["shipmentOrderNo"] for o in orders if o["partnerCode"] == partner}
    return [d for d in finished if d["shipmentOrderNo"] in mine]


# ---- ERP 거래처 연결 (Q1) ----
def partner_links(context: AuthContext) -> dict[str, Any]:
    """ERP가 만든 거래처 가운데 **아직 안 이어진** 고객사. ERP가 꺼져 있으면 sourceOff."""
    with read() as connection:
        scoped = read_scope(connection, context, MODULE)
        return _links(connection, scoped)


def _links(connection: Connection, scoped: AuthContext) -> dict[str, Any]:
    imported = erp.crm_imports(connection, scoped)
    if imported is None:
        return {"sourceOff": "erp", "rows": []}
    mine = {
        row[0]: (row[1], row[2])
        for row in connection.execute(
            text(f"SELECT code, name, erp_partner_code FROM crm.account WHERE {_S}"),
            _s(scoped),
        )
    }
    rows = []
    for found in imported:
        if found["kind"] != "ACCOUNT" or found["ref"] not in mine:
            continue
        name, linked = mine[found["ref"]]
        if linked:
            continue
        rows.append(
            {
                "code": found["ref"],
                "name": name,
                "partnerCode": found["localCode"],
                "partnerName": found["localName"],
            }
        )
    return {"sourceOff": None, "rows": rows}


def link_partners(context: AuthContext, key: str):
    """ERP가 만든 거래처 코드를 고객사에 적는다. **자동 동기화가 아니라 사람이 누른다**(Q1)."""

    def run(connection: Connection, scoped: AuthContext):
        found = _links(connection, scoped)
        if found["sourceOff"]:
            return {"sourceOff": "erp", "linked": 0}, "crm_account", 0
        for row in found["rows"]:
            connection.execute(
                text(
                    f"UPDATE crm.account SET erp_partner_code=:partner "
                    f"WHERE {_S} AND code=:code AND erp_partner_code IS NULL"
                ),
                {**_s(scoped), "partner": row["partnerCode"], "code": row["code"]},
            )
        return {"sourceOff": None, "linked": len(found["rows"])}, "crm_account", 0

    return action(MODULE, context, "crm.account.link_partner", key, {}, run)


# ---- 수주 확인 제안 (F14·Q2) ----
_OPEN_OPPS = """
SELECT o.id, o.opp_no, o.title, o.amount, o.stage, a.code account_code,
       a.name account_name, a.erp_partner_code, q.request_no
FROM crm.opportunity o
JOIN crm.account a ON a.workspace_id=o.workspace_id
 AND a.generation_id=o.generation_id AND a.id=o.account_id
LEFT JOIN crm.quote_request q ON q.workspace_id=o.workspace_id
 AND q.generation_id=o.generation_id AND q.opportunity_id=o.id AND q.status='OPEN'
WHERE o.workspace_id=:w AND o.generation_id=:g AND o.stage = ANY(:stages)
"""


def won_suggestions(context: AuthContext) -> dict[str, Any]:
    """ERP에 수주가 잡혔는데 기회는 아직 열려 있는 것. **수주 처리는 사람이 한다**(Q2)."""
    with read() as connection:
        scoped = read_scope(connection, context, MODULE)
        return _suggestions(connection, scoped)


def _suggestions(connection: Connection, scoped: AuthContext) -> dict[str, Any]:
    orders = erp.sales_orders_for_crm(connection, scoped)
    if orders is None:
        return {"sourceOff": "erp", "rows": []}
    opps = (
        connection.execute(
            text(_OPEN_OPPS), {**_s(scoped), "stages": list(OPEN_STAGES)}
        )
        .mappings()
        .all()
    )
    taken = {
        row[0]
        for row in connection.execute(
            text(f"SELECT erp_order_no FROM crm.opportunity WHERE {_S}"), _s(scoped)
        )
        if row[0]
    }
    by_request = {o["request_no"]: o for o in opps if o["request_no"]}
    by_partner: dict[str, list[Any]] = {}
    for opp in opps:
        if opp["erp_partner_code"]:
            by_partner.setdefault(opp["erp_partner_code"], []).append(opp)
    rows = []
    for order in orders:
        if order["orderNo"] in taken:
            continue
        # 견적 요청에서 나온 수주는 어느 기회인지 확실하다. 아니면 거래처로 좁혀 '아마'로 준다.
        sure = by_request.get(order["crmQuoteRequestNo"] or "")
        maybe = by_partner.get(order["partnerCode"], [])
        opp = sure or (maybe[0] if len(maybe) == 1 else None)
        if opp is None:
            continue
        rows.append(
            {
                "orderNo": order["orderNo"],
                "orderedOn": order["orderedOn"],
                "amount": order["amount"],
                "partnerCode": order["partnerCode"],
                "partnerName": order["partnerName"],
                "oppId": opp["id"],
                "oppNo": opp["opp_no"],
                "oppTitle": opp["title"],
                "oppAmount": str(opp["amount"]),
                "stage": opp["stage"],
                # 견적 요청으로 이어진 것인지, 거래처만 보고 고른 것인지 화면이 말해야 한다.
                "certain": sure is not None,
            }
        )
    return {"sourceOff": None, "rows": rows}
