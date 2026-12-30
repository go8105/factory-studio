"""CR-01 영업 대시보드 · CR-09 실적·예측 (DSN-25 F16·F52·F53).

**모두 조회 계산이다.** 저장하는 숫자가 없으므로 볼 때마다 다시 센다 — 실적표와 파이프라인이
어긋날 일이 없다.

예측은 Σ(금액 × 확률)이고 **기회별로 조정한 확률**을 쓴다(Q3 — 단계 기본값은 단계를 옮길 때
채워 넣고, 그 뒤 사람이 고친 값이 그대로 셈에 들어간다). 닫힌 단계(수주·실주)는 파이프라인
금액에서 빠지고 따로 센다.
"""

from __future__ import annotations

from datetime import date
from typing import Any

from sqlalchemy import Connection, text

from fs.common.auth import AuthContext
from fs.common.clock import business_today
from fs.common.engine import read
from fs.common.scope import read_scope
from fs.crm.outside import _suggestions
from fs.crm.sales import OPEN_STAGES, STALE_DAYS

MODULE = "crm"
_S = "workspace_id=:w AND generation_id=:g"
MONTHS = 6


def _s(scoped: AuthContext) -> dict[str, int]:
    return {"w": scoped.workspace_id, "g": scoped.generation_id}


def _month(day: date, ahead: int) -> str:
    month = day.month - 1 + ahead
    return f"{day.year + month // 12:04d}-{month % 12 + 1:02d}"


def _rows(connection: Connection, sql: str, params: dict[str, Any]):
    return connection.execute(text(sql), params).mappings().all()


# ---- CR-09 영업 실적·예측 ----
_BY_REP = """
SELECT r.id, r.code, r.name,
       count(*) FILTER (WHERE o.stage = ANY(:open_stages)) open_count,
       coalesce(sum(o.amount) FILTER (WHERE o.stage = ANY(:open_stages)), 0) open_amount,
       coalesce(sum(o.amount * o.probability / 100.0)
                FILTER (WHERE o.stage = ANY(:open_stages)), 0) weighted,
       count(*) FILTER (WHERE o.stage='WON') won_count,
       coalesce(sum(o.amount) FILTER (WHERE o.stage='WON'), 0) won_amount,
       count(*) FILTER (WHERE o.stage='LOST') lost_count
FROM crm.sales_rep r
LEFT JOIN crm.opportunity o ON o.workspace_id=r.workspace_id
 AND o.generation_id=r.generation_id AND o.rep_id=r.id
WHERE r.workspace_id=:w AND r.generation_id=:g
GROUP BY r.id, r.code, r.name ORDER BY won_amount DESC, r.code
"""
_FORECAST = """
SELECT to_char(o.expected_close_on, 'YYYY-MM') "month",
       count(*) FILTER (WHERE o.stage = ANY(:open_stages)) open_count,
       coalesce(sum(o.amount) FILTER (WHERE o.stage = ANY(:open_stages)), 0) open_amount,
       coalesce(sum(o.amount * o.probability / 100.0)
                FILTER (WHERE o.stage = ANY(:open_stages)), 0) weighted,
       coalesce(sum(o.amount) FILTER (WHERE o.stage='WON'), 0) won_amount
FROM crm.opportunity o
WHERE o.workspace_id=:w AND o.generation_id=:g AND to_char(o.expected_close_on, 'YYYY-MM') = ANY(:months)
GROUP BY 1 ORDER BY 1
"""
_BY_STAGE = """
SELECT o.stage, count(*) opp_count, coalesce(sum(o.amount), 0) amount,
       coalesce(avg(EXTRACT(day FROM now() - (SELECT max(h.changed_at) FROM crm.stage_history h
          WHERE h.workspace_id=o.workspace_id AND h.generation_id=o.generation_id
            AND h.opportunity_id=o.id))), 0) avg_days,
       count(*) FILTER (WHERE (SELECT max(h.changed_at) FROM crm.stage_history h
          WHERE h.workspace_id=o.workspace_id AND h.generation_id=o.generation_id
            AND h.opportunity_id=o.id) < now() - make_interval(days => :stale))
         stale_count
FROM crm.opportunity o
WHERE o.workspace_id=:w AND o.generation_id=:g AND o.stage = ANY(:open_stages)
GROUP BY o.stage
"""


def _rate(won: int, lost: int) -> float | None:
    """전환율 = 수주 / (수주 + 실주). **닫힌 기회가 없으면 0%가 아니라 '없음'이다.**"""
    closed = won + lost
    return None if closed == 0 else round(won * 100 / closed, 1)


def performance(context: AuthContext) -> dict[str, Any]:
    """담당자별 실적 · 월별 예측 · 단계별 체류(F52·F53·F16)."""
    with read() as connection:
        scoped = read_scope(connection, context, MODULE)
        today = business_today()
        months = [_month(today, ahead) for ahead in range(MONTHS)]
        common = {**_s(scoped), "open_stages": list(OPEN_STAGES)}
        reps = [
            {
                "id": r["id"],
                "code": r["code"],
                "name": r["name"],
                "openCount": r["open_count"],
                "openAmount": str(r["open_amount"]),
                "weighted": str(round(r["weighted"])),
                "wonCount": r["won_count"],
                "wonAmount": str(r["won_amount"]),
                "lostCount": r["lost_count"],
                "winRate": _rate(r["won_count"], r["lost_count"]),
            }
            for r in _rows(connection, _BY_REP, common)
        ]
        found = {
            r["month"]: r
            for r in _rows(connection, _FORECAST, {**common, "months": months})
        }
        forecast = [
            {
                "month": month,
                "openCount": found[month]["open_count"] if month in found else 0,
                "openAmount": str(found[month]["open_amount"])
                if month in found
                else "0",
                "weighted": str(round(found[month]["weighted"]))
                if month in found
                else "0",
                "wonAmount": str(found[month]["won_amount"]) if month in found else "0",
            }
            for month in months
        ]
        stages = {
            r["stage"]: {
                "count": r["opp_count"],
                "amount": str(r["amount"]),
                "avgDays": round(float(r["avg_days"])),
                "staleCount": r["stale_count"],
            }
            for r in _rows(connection, _BY_STAGE, {**common, "stale": STALE_DAYS})
        }
        return {
            "months": months,
            "reps": reps,
            "forecast": forecast,
            "byStage": stages,
            "staleDays": STALE_DAYS,
        }


# ---- CR-01 영업 대시보드 ----
_COUNTS = f"""
SELECT
 (SELECT count(*) FROM crm.lead WHERE {_S}
   AND status IN ('NEW','CONTACTED','QUALIFIED')) open_leads,
 (SELECT count(*) FROM crm.task WHERE {_S} AND status='OPEN') open_tasks,
 (SELECT count(*) FROM crm.task WHERE {_S} AND status='OPEN' AND due_on < :today) late_tasks,
 (SELECT count(*) FROM crm.inquiry WHERE {_S} AND status='OPEN') open_inquiries,
 (SELECT count(*) FROM crm.opportunity WHERE {_S} AND stage = ANY(:open_stages)
   AND (SELECT max(h.changed_at) FROM crm.stage_history h
         WHERE h.workspace_id=crm.opportunity.workspace_id
           AND h.generation_id=crm.opportunity.generation_id
           AND h.opportunity_id=crm.opportunity.id)
       < now() - make_interval(days => :stale)) stale_opps,
 (SELECT count(*) FROM crm.account WHERE {_S} AND is_active
   AND erp_partner_code IS NULL) unlinked_accounts
"""
_RECENT = """
SELECT a.kind, a.subject, a.occurred_at, r.name rep_name,
       coalesce(ac.name, o.title, l.company_name) target
FROM crm.activity a
LEFT JOIN crm.sales_rep r ON r.workspace_id=a.workspace_id
 AND r.generation_id=a.generation_id AND r.id=a.rep_id
LEFT JOIN crm.account ac ON ac.workspace_id=a.workspace_id
 AND ac.generation_id=a.generation_id AND ac.id=a.account_id
LEFT JOIN crm.opportunity o ON o.workspace_id=a.workspace_id
 AND o.generation_id=a.generation_id AND o.id=a.opportunity_id
LEFT JOIN crm.lead l ON l.workspace_id=a.workspace_id
 AND l.generation_id=a.generation_id AND l.id=a.lead_id
WHERE a.workspace_id=:w AND a.generation_id=:g ORDER BY a.occurred_at DESC LIMIT 8
"""


def dashboard(context: AuthContext) -> dict[str, Any]:
    """이번 달 파이프라인 · 밀린 일 · 수주 확인 제안 · 최근 활동."""
    with read() as connection:
        scoped = read_scope(connection, context, MODULE)
        today = business_today()
        common = {**_s(scoped), "open_stages": list(OPEN_STAGES)}
        counts = _rows(
            connection, _COUNTS, {**common, "today": today, "stale": STALE_DAYS}
        )[0]
        month = _month(today, 0)
        found = _rows(connection, _FORECAST, {**common, "months": [month]})
        this_month = found[0] if found else None
        suggestions = _suggestions(connection, scoped)
        return {
            "today": today.isoformat(),
            "month": month,
            "pipeline": {
                "openCount": this_month["open_count"] if this_month else 0,
                "openAmount": str(this_month["open_amount"]) if this_month else "0",
                "weighted": str(round(this_month["weighted"])) if this_month else "0",
                "wonAmount": str(this_month["won_amount"]) if this_month else "0",
            },
            "openLeads": counts["open_leads"],
            "openTasks": counts["open_tasks"],
            "lateTasks": counts["late_tasks"],
            "openInquiries": counts["open_inquiries"],
            "staleOpps": counts["stale_opps"],
            "staleDays": STALE_DAYS,
            "unlinkedAccounts": counts["unlinked_accounts"],
            # ERP가 꺼져 있으면 '수주가 없다'가 아니라 '모른다'다.
            "erpOff": suggestions["sourceOff"] is not None,
            "wonSuggestions": suggestions["rows"],
            "recent": [
                {
                    "kind": r["kind"],
                    "subject": r["subject"],
                    "occurredAt": r["occurred_at"].isoformat(),
                    "repName": r["rep_name"],
                    "target": r["target"],
                }
                for r in _rows(connection, _RECENT, _s(scoped))
            ],
        }
