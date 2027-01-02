"""SCM 공급망 예제 (DSN-26, SCM-1f).

**계획은 실적에서 나온다.** 수요 이력 12개월을 깔아 두고, 그 숫자로 예측·S&OP·재고 정책을
**실제 셈(`fs.scm.statistics`)으로** 만들어 넣는다 — 손으로 적은 숫자를 두면 방문자가 다시
산정했을 때 값이 달라져 시드가 거짓말이 된다.

**수요 이력은 ERP가 다시 만들어 주지 못한다.** ERP 시드는 최근 두 달 전표만 두기 때문이다.
SC-03에서 다시 가져오면 그 두 달만 갱신되고 나머지 열 달은 그대로 남는다 — 그것이 스냅샷의
뜻이다(확정 데이터가 아니다).

**생산 능력은 '모름'으로 둔다.** MES 시드에는 표준 사이클도 근무조도 없어 `mes.capacity()`가
None을 준다. 여기서 숫자를 지어 넣으면 S&OP 화면이 MES와 다른 말을 하게 된다 — 능력을
숫자로 만들려면 MES 시드에 표준 사이클과 근무조를 넣어야 하고, 그것은 MES가 정할 일이다.

남겨 둔 것(직접 해 볼 것):
- **공급처 성과는 비어 있다** — SC-08에서 달을 골라 평가하면 ERP 발주와 WMS 입고를 맞대 본다.
- **WMS 안전재고는 비어 있다** — W-03의 "SCM에서 가져오기"로 제안을 반영해 볼 수 있다.
- **판매계획 초안도 없다** — E-03의 "SCM에서 가져오기"로 확정 예측을 가져올 수 있다.
- **FG-T300은 계획 대상이 아니다** — SC-09에서 켜면 다음 예측부터 줄이 생긴다.
- **RM-PBT 할당 비율이 90%다** — SC-10이 "100% 미달 1건"이라고 알린다.
- **결품 위험이 한 건 있다** — C200의 예상 재고가 둘째 달에 안전재고 밑으로 내려간다.
  재고 목표가 엿새 치뿐이라 그렇다. SC-06에서 목표 일수를 늘려 새 계획을 세워 보면 사라진다.
"""

from __future__ import annotations

from decimal import Decimal
from typing import Any

from fs.scm import statistics as st
from sqlalchemy import text

from seed.common import at, calendar_date, month_text

# (품목, 이름, 단위, 계획 대상, 예측 방법, 서비스 수준, 리드타임, MOQ, 주문 배수)
PLAN_ITEMS = (
    ("FG-C100", "커넥터 C100", "EA", True, "AUTO", "0.900", 30, "1000", "100"),
    ("FG-C200", "커넥터 C200", "EA", True, "AUTO", "0.980", 21, "500", "100"),
    # 계획 대상이 아니다 — 켜 보면 다음 예측부터 줄이 생긴다.
    ("FG-T300", "터미널블록 T300", "EA", False, "MA", "0.950", 45, None, None),
)

# 월별 수요(최근 12개월, 오래된 달부터). 난수가 아니라 고정 표다 — 여름에 낮고 연말에 높다.
DEMAND = {
    "FG-C100": (3800, 4100, 4400, 4200, 3600, 3300, 3500, 4000, 4600, 4900, 5200, 4700),
    "FG-C200": (2400, 2300, 2600, 2700, 2200, 2000, 2100, 2500, 2800, 3000, 3100, 2900),
}

# (원자재, 공급처, 우선순위, 할당 비율, 계약 리드타임). RM-PBT는 합이 90이다(일부러).
SUPPLIER_ITEMS = (
    ("RM-PBT", "V-001", 1, "60.00", 14),
    ("RM-PBT", "B-001", 2, "30.00", 21),
    ("RM-PIN", "V-001", 1, "100.00", 10),
)

HORIZON = 3
TARGET_DAYS = Decimal(6)
NOTE = "수급 회의 — 재고 목표를 엿새 치로 줄인다. C200은 결품을 피하려 서비스 수준을 98%로 올렸다."


def _stock(writer, codes: list[str]) -> dict[str, Decimal]:
    """WMS 현재고. S&OP 첫 달의 기초 재고다 — 없는 품목은 0으로 본다."""
    rows = writer.connection.execute(
        text(
            "SELECT i.item_code, coalesce(sum(m.qty_delta), 0) qty FROM wms.item i"
            " LEFT JOIN wms.stock_move m ON m.workspace_id=i.workspace_id"
            "  AND m.generation_id=i.generation_id AND m.item_id=i.id"
            " WHERE i.workspace_id=:w AND i.generation_id=:g AND i.item_code = ANY(:codes)"
            " GROUP BY i.item_code"
        ),
        {
            "w": writer.workspace_id,
            "g": writer.generation_id,
            "codes": codes,
        },
    )
    return {code: Decimal(str(qty)) for code, qty in rows}


def seed_scm(writer) -> None:
    day = writer.seed_date
    base = month_text(day, -1)
    months = [month_text(day, offset) for offset in range(-12, 0)]
    planned = [row for row in PLAN_ITEMS if row[3]]

    writer.add(
        "scm.plan_item",
        [
            {
                "item_code": code,
                "item_name": name,
                "unit": unit,
                "is_planned": is_planned,
                "method_pref": method,
                "service_level": Decimal(level),
                "lead_time_days": lead,
                "moq": None if moq is None else Decimal(moq),
                "order_multiple": None if mult is None else Decimal(mult),
            }
            for code, name, unit, is_planned, method, level, lead, moq, mult in PLAN_ITEMS
        ],
    )
    writer.add(
        "scm.supplier_item",
        [
            {
                "item_code": item,
                "partner_code": partner,
                "priority": priority,
                "share_pct": Decimal(share),
                "contract_lead_time_days": lead,
                "valid_from": calendar_date(day, -180),
            }
            for item, partner, priority, share, lead in SUPPLIER_ITEMS
        ],
    )

    history: dict[str, list[st.Point]] = {
        code: [(month, Decimal(qty)) for month, qty in zip(months, DEMAND[code])]
        for code, *_ in planned
    }
    writer.add(
        "scm.demand_history",
        [
            {
                "item_code": code,
                "history_month": month,
                "qty": qty,
                "captured_at": at(day, -1, 9),
            }
            for code, points in history.items()
            for month, qty in points
        ],
    )

    # ---- 확정 예측 한 벌 (F14) ----
    runs = writer.add(
        "scm.forecast_run",
        [
            {
                "run_no": f"FC-{base}-01",
                "base_month": base,
                "horizon_months": HORIZON,
                "version": 1,
                "status": "confirmed",
                "confirmed_at": at(day, -1, 14),
            }
        ],
        "run_no",
    )
    run_id = runs[f"FC-{base}-01"]
    targets = st.months_after(base, HORIZON)
    lines = []
    for code, *_ in planned:
        points = history[code]
        method, error = st.choose(points)
        for month in targets:
            guess = st.predict(method, points, month)
            if guess is None:
                continue
            lines.append(
                {
                    "forecast_run_id": run_id,
                    "item_code": code,
                    "target_month": month,
                    "method": method,
                    "stat_qty": guess,
                    "adjusted_qty": guess,
                    "adjust_reason": None,
                    "method_mape": error,
                }
            )
    writer.add("scm.forecast_line", lines)
    demand = {
        (row["item_code"], row["target_month"]): row["adjusted_qty"] for row in lines
    }

    # ---- 확정 S&OP 한 벌 (F21~F23) ----
    plans = writer.add(
        "scm.sop_plan",
        [
            {
                "sop_month": base,
                "forecast_run_id": run_id,
                "version": 1,
                "status": "confirmed",
                "confirmed_at": at(day, -1, 16),
                "note": NOTE,
            }
        ],
        "sop_month",
    )
    plan_id = plans[base]
    opening = _stock(writer, [code for code, *_ in planned])
    sop_lines = []
    for code, *_ in planned:
        carried = opening.get(code, Decimal(0))
        for month in targets:
            want = demand.get((code, month))
            if want is None:
                continue
            target = (want * TARGET_DAYS / st.MONTH_DAYS).quantize(Decimal("0.001"))
            production = max(Decimal(0), want + target - carried)
            carried = carried + production - want
            sop_lines.append(
                {
                    "sop_plan_id": plan_id,
                    "item_code": code,
                    "target_month": month,
                    "demand_qty": want,
                    # 0은 '모름'이다 — MES가 표준 사이클·근무조를 모른다(1e에서 정한 규칙).
                    "capacity_qty": Decimal(0),
                    "production_qty": production,
                    "target_days": TARGET_DAYS,
                    "projected_inventory": carried,
                }
            )
    writer.add("scm.sop_line", sop_lines)

    # ---- 제안 재고 정책 (F31) ----
    policies: list[dict[str, Any]] = []
    for code, _name, _unit, _planned, _method, level, lead, _moq, _mult in planned:
        found = st.policy([qty for _, qty in history[code]], lead, Decimal(level))
        if found is None:
            continue
        average, deviation, safety, reorder = found
        policies.append(
            {
                "item_code": code,
                "calc_month": base,
                "avg_monthly_demand": average,
                "demand_std": deviation,
                "lead_time_days": lead,
                "service_level": Decimal(level),
                "z_value": st.z_for(Decimal(level)),
                "safety_stock": safety,
                "reorder_point": reorder,
                "status": "proposed",
            }
        )
    writer.add("scm.inventory_policy", policies)
