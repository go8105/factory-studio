"""SCM 읽기 전용 조회 인터페이스 (DSN-26 §6).

**SCM은 계획·분석만 한다**(Q1). 확정 예측·확정 S&OP·제안 재고 정책·공급처 점수를 여기로
내주면 ERP가 판매계획 초안을, MES가 생산계획 참고를, WMS가 안전재고를 **자기 손으로** 받는다 —
자동 동기화는 없다. SCM이 꺼져 있으면 None이다(빈 목록 '내보낼 것이 없다'와 구분하라고 그렇게 한다).

예측과 S&OP는 **확정한 것만** 나간다. 작성 중(draft)·물러난(superseded) 버전은 밖에서 보이지
않는다 — 가져가는 쪽이 조용히 바뀌는 숫자를 베끼면 안 된다.
"""

from __future__ import annotations

from typing import Any

from sqlalchemy import Connection, text

from fs.common.auth import AuthContext
from fs.common.scope import module_available


def enabled(connection: Connection, scoped: AuthContext) -> bool:
    """SCM 사용 여부. None 반환이 '꺼짐'인지 '대상 없음'인지 구분할 때 쓴다."""
    return module_available(connection, scoped.workspace_id, "scm")


def _s(scoped: AuthContext) -> dict[str, int]:
    return {"w": scoped.workspace_id, "g": scoped.generation_id}


def _num(value: Any) -> str | None:
    return None if value is None else str(value)


def _latest(
    connection: Connection, scoped: AuthContext, table: str, column: str
) -> str | None:
    """가장 최근에 확정한 버전의 기준 월. 가져가는 쪽은 그 달을 모른다 — 여기서 고른다."""
    return connection.execute(
        text(
            f"SELECT {column} FROM {table} WHERE workspace_id=:w AND generation_id=:g "
            f"AND status='confirmed' ORDER BY {column} DESC LIMIT 1"
        ),
        _s(scoped),
    ).scalar()


_DEMAND_FORECAST = """
SELECT l.item_code, l.target_month, l.adjusted_qty, l.stat_qty, l.method,
       r.run_no, r.confirmed_at
FROM scm.forecast_line l
JOIN scm.forecast_run r ON r.workspace_id=l.workspace_id
 AND r.generation_id=l.generation_id AND r.id=l.forecast_run_id
WHERE l.workspace_id=:w AND l.generation_id=:g
  AND r.base_month=:month AND r.status='confirmed'
ORDER BY l.target_month, l.item_code
"""


def demand_forecast(
    connection: Connection, scoped: AuthContext, month: str | None = None
) -> list[dict[str, Any]] | None:
    """기준 월의 확정 수요 예측 `[{runNo, itemCode, month, qty, statQty, method}]`.

    SCM이 꺼져 있으면 None, 그 달에 확정한 예측이 없으면 빈 목록. ERP가 "SCM에서 가져오기"로
    판매계획 초안을 만든다(Q3). `month`는 **기준 월**이고 줄의 `month`는 예측 대상 월이다.
    `qty`는 사람이 조정한 값(`adjusted_qty`)이다 — 통계값은 `statQty`로 따로 준다.
    `month`를 비우면 **가장 최근에 확정한 기준 월**을 쓴다 — ERP는 그 달을 모른다.
    """
    if not enabled(connection, scoped):
        return None
    month = month or _latest(connection, scoped, "scm.forecast_run", "base_month")
    if month is None:
        return []
    rows = connection.execute(
        text(_DEMAND_FORECAST), {**_s(scoped), "month": month}
    ).mappings()
    return [
        {
            "runNo": r["run_no"],
            "baseMonth": month,
            "itemCode": r["item_code"],
            "month": r["target_month"],
            "qty": _num(r["adjusted_qty"]),
            "statQty": _num(r["stat_qty"]),
            "method": r["method"],
        }
        for r in rows
    ]


_SOP_PLAN = """
SELECT l.item_code, l.target_month, l.demand_qty, l.capacity_qty, l.production_qty,
       l.target_days, l.projected_inventory, p.sop_month, p.version
FROM scm.sop_line l
JOIN scm.sop_plan p ON p.workspace_id=l.workspace_id
 AND p.generation_id=l.generation_id AND p.id=l.sop_plan_id
WHERE l.workspace_id=:w AND l.generation_id=:g
  AND p.sop_month=:month AND p.status='confirmed'
ORDER BY l.target_month, l.item_code
"""


def sop_plan(
    connection: Connection, scoped: AuthContext, month: str | None = None
) -> list[dict[str, Any]] | None:
    """기준 월의 확정 S&OP `[{itemCode, month, productionQty, capacityQty, …, short}]`.

    SCM이 꺼져 있으면 None, 확정 S&OP가 없으면 빈 목록. MES가 생산계획 참고로 읽는다(Q4).
    `short`는 계획 생산이 능력을 넘었다는 뜻이다 — **막지 않고 알린다**, 능력은 개략값이다.
    `month`를 비우면 **가장 최근에 확정한 기준 월**을 쓴다 — MES는 그 달을 모른다.
    """
    if not enabled(connection, scoped):
        return None
    month = month or _latest(connection, scoped, "scm.sop_plan", "sop_month")
    if month is None:
        return []
    rows = connection.execute(
        text(_SOP_PLAN), {**_s(scoped), "month": month}
    ).mappings()
    return [
        {
            "sopMonth": r["sop_month"],
            "version": r["version"],
            "itemCode": r["item_code"],
            "month": r["target_month"],
            "demandQty": _num(r["demand_qty"]),
            "capacityQty": _num(r["capacity_qty"]),
            "productionQty": _num(r["production_qty"]),
            "targetDays": _num(r["target_days"]),
            "projectedInventory": _num(r["projected_inventory"]),
            # 능력 0은 **모름**이다(MES가 표준 사이클·설비·근무조를 모를 때). 모르는 것을
            # 부족이라 말하지 않는다 — `capacityKnown`이 거짓이면 `short`는 뜻이 없다.
            "capacityKnown": r["capacity_qty"] > 0,
            "short": r["capacity_qty"] > 0 and r["production_qty"] > r["capacity_qty"],
        }
        for r in rows
    ]


_POLICIES = """
SELECT item_code, calc_month, lead_time_days, service_level, safety_stock, reorder_point,
       avg_monthly_demand, demand_std
FROM scm.inventory_policy
WHERE workspace_id=:w AND generation_id=:g AND status='proposed'
ORDER BY item_code
"""


def inventory_policies(
    connection: Connection, scoped: AuthContext
) -> list[dict[str, Any]] | None:
    """제안 중인 재고 정책 `[{itemCode, safetyStock, reorderPoint, leadTimeDays, …}]`.

    SCM이 꺼져 있으면 None. WMS가 가져가 품목 안전재고에 반영한다(Q5) — **품목당 한 건**이고,
    새로 산정하면 이전 제안은 물러난다(`superseded`). 반영 여부는 WMS가 안다, SCM은 모른다.
    """
    if not enabled(connection, scoped):
        return None
    rows = connection.execute(text(_POLICIES), _s(scoped)).mappings()
    return [
        {
            "itemCode": r["item_code"],
            "calcMonth": r["calc_month"],
            "leadTimeDays": r["lead_time_days"],
            "serviceLevel": _num(r["service_level"]),
            "safetyStock": _num(r["safety_stock"]),
            "reorderPoint": _num(r["reorder_point"]),
            "avgMonthlyDemand": _num(r["avg_monthly_demand"]),
            "demandStd": _num(r["demand_std"]),
        }
        for r in rows
    ]


_SCORES = """
SELECT partner_code, po_line_count, on_time_rate, avg_lead_time_days, quality_grade,
       score, grade
FROM scm.supplier_score
WHERE workspace_id=:w AND generation_id=:g AND score_month=:month
ORDER BY score DESC, partner_code
"""


def supplier_scores(
    connection: Connection, scoped: AuthContext, month: str
) -> list[dict[str, Any]] | None:
    """그 달 공급처 종합 점수 `[{partnerCode, score, grade, onTimeRate, qualityGrade}]`.

    SCM이 꺼져 있으면 None. ERP 구매와 QMS가 참고한다(Q6). **품질 등급은 QMS 스냅샷이라
    없을 수 있다** — 그때 종합 점수는 납기·리드타임만으로 비례 환산한 값이다.
    """
    if not enabled(connection, scoped):
        return None
    rows = connection.execute(text(_SCORES), {**_s(scoped), "month": month}).mappings()
    return [
        {
            "month": month,
            "partnerCode": r["partner_code"],
            "poLineCount": r["po_line_count"],
            "onTimeRate": _num(r["on_time_rate"]),
            "avgLeadTimeDays": _num(r["avg_lead_time_days"]),
            "qualityGrade": r["quality_grade"],
            "score": _num(r["score"]),
            "grade": r["grade"],
        }
        for r in rows
    ]


# 정확도는 **그 달을 겨눈 확정 예측**과 그 달 실적을 맞대 본다. 기준 월이 아니라 대상 월이다.
_ACCURACY = """
SELECT sum(abs(l.adjusted_qty - h.qty)) err, sum(h.qty) actual,
       sum(l.adjusted_qty - h.qty) bias, count(*) lines
FROM scm.forecast_line l
JOIN scm.forecast_run r ON r.workspace_id=l.workspace_id
 AND r.generation_id=l.generation_id AND r.id=l.forecast_run_id AND r.status='confirmed'
JOIN scm.demand_history h ON h.workspace_id=l.workspace_id
 AND h.generation_id=l.generation_id AND h.item_code=l.item_code
 AND h.history_month=l.target_month
WHERE l.workspace_id=:w AND l.generation_id=:g AND l.target_month=:month
"""

_SOP_SUMMARY = """
SELECT count(*) lines, count(*) FILTER (WHERE l.capacity_qty > 0
         AND l.production_qty > l.capacity_qty) short,
       sum(l.demand_qty) demand, sum(l.projected_inventory) inventory
FROM scm.sop_line l
JOIN scm.sop_plan p ON p.workspace_id=l.workspace_id
 AND p.generation_id=l.generation_id AND p.id=l.sop_plan_id AND p.status='confirmed'
WHERE l.workspace_id=:w AND l.generation_id=:g AND l.target_month=:month
"""

_SUPPLIER_SUMMARY = """
SELECT count(*) suppliers, avg(on_time_rate) on_time, avg(score) score
FROM scm.supplier_score
WHERE workspace_id=:w AND generation_id=:g AND score_month=:month
"""


def monthly_summary(
    connection: Connection, scoped: AuthContext, month: str
) -> dict[str, Any] | None:
    """그 달 공급망 요약 `{month, forecastMape, inventoryDays, onTimeRate, shortageItems, …}`.

    SCM이 꺼져 있으면 None. EIP 타일이 읽는다(F52). 모두 SCM이 가진 것만 세고 ERP·WMS를
    읽지 않는다 — 요약은 계획의 요약이지 실행의 요약이 아니다.

    **없는 것은 0이 아니라 None이다**: 맞대 볼 실적이 없으면 정확도가 없고, 확정 S&OP가
    없으면 재고 일수가 없고, 점수 낸 공급처가 없으면 납기 준수율이 없다.
    """
    if not enabled(connection, scoped):
        return None
    params = {**_s(scoped), "month": month}
    acc = connection.execute(text(_ACCURACY), params).mappings().one()
    sop = connection.execute(text(_SOP_SUMMARY), params).mappings().one()
    sup = connection.execute(text(_SUPPLIER_SUMMARY), params).mappings().one()
    actual = acc["actual"]
    demand = sop["demand"]
    return {
        "month": month,
        "forecastLines": acc["lines"],
        "forecastMape": None
        if not actual
        else str(round(float(acc["err"]) / float(actual) * 100, 1)),
        "forecastBias": None if not acc["lines"] else _num(acc["bias"]),
        "sopLines": sop["lines"],
        "shortageItems": sop["short"],
        # 예상 기말 재고를 그 달 수요의 하루치로 나눈다. 수요가 0이면 '며칠 치'라는 말이 없다.
        "inventoryDays": None
        if not demand
        else str(round(float(sop["inventory"]) / (float(demand) / 30), 1)),
        "supplierCount": sup["suppliers"],
        "onTimeRate": None
        if not sup["suppliers"]
        else str(round(float(sup["on_time"]) * 100, 1)),
        "supplierScore": None if not sup["suppliers"] else str(round(sup["score"], 1)),
    }
