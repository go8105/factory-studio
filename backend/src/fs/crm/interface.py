"""CRM 읽기 전용 조회 인터페이스 (DSN-25 §6).

CRM은 **남의 스키마에 쓰지 않는다**(Q1·Q2). 거래처로 만들 고객사와 견적 요청을 여기로 내주면
ERP가 "CRM에서 가져오기"로 자기 마스터를 만들고, 품질 문의는 QMS가 클레임으로 받는다 —
자동 동기화는 없다. CRM이 꺼져 있으면 None이다(빈 목록 '내보낼 것이 없다'와 구분하라고 그렇게 한다).

**아직 넘기지 않은 것만 내준다.** 이미 ERP 거래처 코드가 붙은 고객사, 취소한 견적 요청,
아직 전환하지 않은 품질 문의는 밖으로 나가지 않는다.

`since`를 주면 그 시각 **뒤에** 생긴 것만 준다. 안 주면 전부다.
"""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import Connection, text

from fs.common.auth import AuthContext
from fs.common.scope import module_available

# 아직 닫히지 않은 단계. 파이프라인 금액은 이것만 세고, 예측은 **기회별로 조정한**
# probability를 쓴다(DSN-25 Q3 — 단계별 기본값은 화면이 채워 넣는다).
OPEN_STAGES = ("DISCOVERY", "QUALIFY", "PROPOSAL", "QUOTE", "NEGOTIATION")


def enabled(connection: Connection, scoped: AuthContext) -> bool:
    """CRM 사용 여부. None 반환이 '꺼짐'인지 '대상 없음'인지 구분할 때 쓴다."""
    return module_available(connection, scoped.workspace_id, "crm")


def _s(scoped: AuthContext) -> dict[str, Any]:
    return {"w": scoped.workspace_id, "g": scoped.generation_id}


def _iso(value: Any) -> str | None:
    return None if value is None else value.isoformat()


def _num(value: Any) -> str | None:
    return None if value is None else str(value)


_SINCE = " AND (CAST(:since AS timestamptz) IS NULL OR {column} > :since)"

# 대표 담당자 한 명만 붙인다 — ERP 거래처의 담당자 칸이 하나다.
_ACCOUNTS = """
SELECT a.code, a.name, a.industry, a.business_no, a.address, a.erp_partner_code,
       r.code rep_code, r.name rep_name,
       (SELECT c.name FROM crm.contact c
         WHERE c.workspace_id=a.workspace_id AND c.generation_id=a.generation_id
           AND c.account_id=a.id AND c.is_primary ORDER BY c.id LIMIT 1) contact_name,
       (SELECT c.phone FROM crm.contact c
         WHERE c.workspace_id=a.workspace_id AND c.generation_id=a.generation_id
           AND c.account_id=a.id AND c.is_primary ORDER BY c.id LIMIT 1) contact_phone
FROM crm.account a
LEFT JOIN crm.sales_rep r ON r.workspace_id=a.workspace_id
 AND r.generation_id=a.generation_id AND r.id=a.rep_id
WHERE a.workspace_id=:w AND a.generation_id=:g AND a.is_active
"""


def accounts(
    connection: Connection, scoped: AuthContext, ready_for_erp: bool = True
) -> list[dict[str, Any]] | None:
    """고객사 `[{code, name, businessNo, address, erpPartnerCode, contactName, …}]`.

    CRM이 꺼져 있으면 None. ERP의 "CRM에서 가져오기"가 읽는다(Q1).
    `ready_for_erp`면 **아직 거래처가 없는 고객사만** 준다 — 이미 코드가 붙은 곳을 또 만들지
    않는다. False면 전부(고객 360이 코드를 보여 줄 때 쓴다).
    """
    if not enabled(connection, scoped):
        return None
    where = " AND a.erp_partner_code IS NULL" if ready_for_erp else ""
    rows = connection.execute(
        text(_ACCOUNTS + where + " ORDER BY a.code"), _s(scoped)
    ).mappings()
    return [
        {
            "code": r["code"],
            "name": r["name"],
            "industry": r["industry"],
            "businessNo": r["business_no"],
            "address": r["address"],
            "erpPartnerCode": r["erp_partner_code"],
            "repCode": r["rep_code"],
            "repName": r["rep_name"],
            "contactName": r["contact_name"],
            "contactPhone": r["contact_phone"],
        }
        for r in rows
    ]


_QUOTE_REQUESTS = """
SELECT q.request_no, q.requested_at, q.note, o.opp_no, o.title opp_title,
       o.amount, o.expected_close_on, a.code account_code, a.name account_name,
       a.erp_partner_code, r.code rep_code, r.name rep_name
FROM crm.quote_request q
JOIN crm.opportunity o ON o.workspace_id=q.workspace_id
 AND o.generation_id=q.generation_id AND o.id=q.opportunity_id
JOIN crm.account a ON a.workspace_id=o.workspace_id
 AND a.generation_id=o.generation_id AND a.id=o.account_id
LEFT JOIN crm.sales_rep r ON r.workspace_id=o.workspace_id
 AND r.generation_id=o.generation_id AND r.id=o.rep_id
WHERE q.workspace_id=:w AND q.generation_id=:g AND q.status='OPEN'
"""
_QUOTE_LINES = """
SELECT q.request_no, l.line_no, l.item_code, l.item_name, l.qty, l.target_price
FROM crm.quote_request_line l
JOIN crm.quote_request q ON q.workspace_id=l.workspace_id
 AND q.generation_id=l.generation_id AND q.id=l.quote_request_id
WHERE l.workspace_id=:w AND l.generation_id=:g AND q.request_no = ANY(:nos)
ORDER BY q.request_no, l.line_no
"""


def quote_requests(
    connection: Connection, scoped: AuthContext, since: datetime | None = None
) -> list[dict[str, Any]] | None:
    """견적 요청 `[{requestNo, oppNo, accountCode, erpPartnerCode, lines:[…]}]`.

    CRM이 꺼져 있으면 None. ERP가 견적 초안으로 가져간다(Q2). **취소한 요청은 빠진다.**
    품목은 요청 시점 스냅샷이라 뒤에 기회 품목이 바뀌어도 움직이지 않는다.
    """
    if not enabled(connection, scoped):
        return None
    heads = (
        connection.execute(
            text(
                _QUOTE_REQUESTS
                + _SINCE.format(column="q.requested_at")
                + " ORDER BY q.requested_at, q.request_no"
            ),
            {**_s(scoped), "since": since},
        )
        .mappings()
        .all()
    )
    lines = (
        connection.execute(
            text(_QUOTE_LINES),
            {**_s(scoped), "nos": [h["request_no"] for h in heads]},
        )
        .mappings()
        .all()
    )
    return [
        {
            "requestNo": h["request_no"],
            "requestedAt": _iso(h["requested_at"]),
            "note": h["note"],
            "oppNo": h["opp_no"],
            "oppTitle": h["opp_title"],
            "amount": _num(h["amount"]),
            "expectedCloseOn": None
            if h["expected_close_on"] is None
            else str(h["expected_close_on"]),
            "accountCode": h["account_code"],
            "accountName": h["account_name"],
            # ERP 거래처가 아직 없으면 None — 가져오는 쪽이 거래처부터 만들어야 한다.
            "erpPartnerCode": h["erp_partner_code"],
            "repCode": h["rep_code"],
            "repName": h["rep_name"],
            "lines": [
                {
                    "lineNo": line["line_no"],
                    "itemCode": line["item_code"],
                    "itemName": line["item_name"],
                    "qty": _num(line["qty"]),
                    "targetPrice": _num(line["target_price"]),
                }
                for line in lines
                if line["request_no"] == h["request_no"]
            ],
        }
        for h in heads
    ]


def quality_inquiries(
    connection: Connection, scoped: AuthContext, since: datetime | None = None
) -> list[dict[str, Any]] | None:
    """QMS로 넘긴 품질 문의 `[{inquiryNo, accountCode, itemCode, lotNo, subject, content}]`.

    CRM이 꺼져 있으면 None. QMS가 클레임으로 접수한다(Q4) — **클레임은 QMS가 소유한다.**
    사람이 "QMS 클레임으로 전환"을 누른 것(`TRANSFERRED`)만 나간다.
    """
    if not enabled(connection, scoped):
        return None
    rows = connection.execute(
        text(
            "SELECT i.inquiry_no, i.subject, i.content, i.item_code, i.lot_no, "
            "       i.received_at, i.closed_at, a.code account_code, a.name account_name, "
            "       a.erp_partner_code, c.name contact_name "
            "FROM crm.inquiry i "
            "JOIN crm.account a ON a.workspace_id=i.workspace_id "
            " AND a.generation_id=i.generation_id AND a.id=i.account_id "
            "LEFT JOIN crm.contact c ON c.workspace_id=i.workspace_id "
            " AND c.generation_id=i.generation_id AND c.id=i.contact_id "
            "WHERE i.workspace_id=:w AND i.generation_id=:g AND i.status='TRANSFERRED'"
            + _SINCE.format(column="i.closed_at")
            + " ORDER BY i.closed_at, i.inquiry_no"
        ),
        {**_s(scoped), "since": since},
    ).mappings()
    return [
        {
            "inquiryNo": r["inquiry_no"],
            "subject": r["subject"],
            "content": r["content"],
            "itemCode": r["item_code"],
            "lotNo": r["lot_no"],
            "accountCode": r["account_code"],
            "accountName": r["account_name"],
            # 클레임의 고객 코드는 ERP 거래처 코드다. 없으면 QMS가 고객사 이름으로 받는다.
            "erpPartnerCode": r["erp_partner_code"],
            "contactName": r["contact_name"],
            "receivedAt": _iso(r["received_at"]),
            "transferredAt": _iso(r["closed_at"]),
        }
        for r in rows
    ]


_PIPELINE = """
SELECT o.stage, count(*) opp_count, coalesce(sum(o.amount), 0) amount,
       coalesce(sum(o.amount * o.probability / 100.0), 0) weighted
FROM crm.opportunity o
WHERE o.workspace_id=:w AND o.generation_id=:g
  AND to_char(o.expected_close_on, 'YYYY-MM') = :month
GROUP BY o.stage
"""


def pipeline_summary(
    connection: Connection, scoped: AuthContext, month: str
) -> dict[str, Any] | None:
    """그 달 파이프라인 `{month, openAmount, weightedAmount, wonAmount, byStage:{…}}`.

    CRM이 꺼져 있으면 None. EIP 타일과 SCM 수요 참고가 읽는다.
    **예상 마감월 기준**이고, 예측은 Σ(금액 × 확률)이다(Q3 — 확률은 기회별로 조정한 값).
    닫힌 단계(수주·실주)는 파이프라인 금액에서 빠지고 따로 센다.
    """
    if not enabled(connection, scoped):
        return None
    rows = (
        connection.execute(text(_PIPELINE), {**_s(scoped), "month": month})
        .mappings()
        .all()
    )
    by_stage = {
        r["stage"]: {
            "count": r["opp_count"],
            "amount": _num(r["amount"]),
            "weighted": _num(Decimal(r["weighted"]).quantize(Decimal(1))),
        }
        for r in rows
    }
    open_rows = [r for r in rows if r["stage"] in OPEN_STAGES]
    won = next((r for r in rows if r["stage"] == "WON"), None)
    lost = next((r for r in rows if r["stage"] == "LOST"), None)
    return {
        "month": month,
        "openCount": sum(r["opp_count"] for r in open_rows),
        "openAmount": _num(sum((r["amount"] for r in open_rows), Decimal(0))),
        "weightedAmount": _num(
            sum((r["weighted"] for r in open_rows), Decimal(0)).quantize(Decimal(1))
        ),
        "wonCount": 0 if won is None else won["opp_count"],
        "wonAmount": _num(Decimal(0) if won is None else won["amount"]),
        "lostCount": 0 if lost is None else lost["opp_count"],
        "byStage": by_stage,
    }


def pending_tasks(
    connection: Connection, scoped: AuthContext, hr_employee_code: str
) -> list[dict[str, Any]] | None:
    """그 사람의 남은 영업 할 일. CRM이 꺼져 있으면 None, 사람이 없거나 할 일이 없으면 빈 목록.

    EIP 개인 화면이 읽는다(DSN-28). 담당자는 `crm.sales_rep.hr_employee_code`로 잇는다 —
    업무 스키마 간 FK가 아니라 코드 문자열이다.
    """
    if not enabled(connection, scoped):
        return None
    count = connection.execute(
        text(
            "SELECT count(*) FROM crm.task t "
            "JOIN crm.sales_rep r ON r.workspace_id=t.workspace_id "
            " AND r.generation_id=t.generation_id AND r.id=t.rep_id "
            "WHERE t.workspace_id=:w AND t.generation_id=:g AND t.status='OPEN' "
            "  AND r.hr_employee_code=:code AND r.is_active"
        ),
        {**_s(scoped), "code": hr_employee_code},
    ).scalar_one()
    return (
        [
            {
                "kind": "TASK",
                "label": "영업 할 일",
                "count": count,
                "path": "/crm/activities",
            }
        ]
        if count
        else []
    )


def lookup(
    connection: Connection, scoped: AuthContext, code: str
) -> dict[str, Any] | None:
    """번호 하나로 CRM 기록을 찾는다. 꺼져 있거나 못 찾으면 None(EIP 통합 검색, DSN-28)."""
    if not enabled(connection, scoped):
        return None
    for table, column, kind, label, path, caption in (
        (
            "opportunity",
            "opp_no",
            "opportunity",
            "영업 기회",
            "/crm/opportunities",
            "title",
        ),
        ("account", "code", "account", "고객사", "/crm/accounts", "name"),
        ("lead", "lead_no", "lead", "잠재 고객", "/crm/leads", "company_name"),
        ("inquiry", "inquiry_no", "inquiry", "고객 문의", "/crm/inquiries", "subject"),
    ):
        found = (
            connection.execute(
                text(
                    f"SELECT id, {caption} caption FROM crm.{table} "
                    f"WHERE workspace_id=:w AND generation_id=:g AND {column}=:code"
                ),
                {**_s(scoped), "code": code},
            )
            .mappings()
            .first()
        )
        if found:
            return {
                "kind": kind,
                "label": label,
                "code": code,
                "caption": found["caption"],
                "path": f"{path}?open={found['id']}",
            }
    return None
