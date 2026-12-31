"""SCM-1b: SCM이 소비·제공하는 교차 조회 함수 (DSN-26 §6).

SCM은 ERP 출하와 MES 능력·생산계획을 읽어 예측·S&OP를 세우고, **확정한 것만** 내준다 —
ERP가 판매계획 초안을, MES가 생산계획 참고를, WMS가 안전재고를 자기 손으로 가져간다(Q1).

여기서 보는 것은 그 계약이다. 꺼진 솔루션은 None이고, 어느 함수도 상대의 행을 건드리지 않는다.
"""

from datetime import UTC, date, datetime, timedelta
from decimal import Decimal

import pytest
from fs.common.auth import AuthContext
from fs.erp import interface as erp
from fs.mes import interface as mes
from fs.scm import interface as scm
from sqlalchemy import text

# SCM 시드는 1f에 생긴다. 받는 쪽 둘은 시드가 필요하다(출하·반품·표준경로·생산계획).
# SCM은 **빈 채로 열어 둔다** — 복사 표시가 없으면 module_available이 '꺼짐'으로 본다(W0-1).
SEEDS = ("erp", "mes")
EMPTY_MODULES = ("scm",)

# 시드 달은 템플릿 날짜(2026-09-24)에서 상대로 잡히므로 **데이터에서 찾아 쓴다** — 날짜를
# 박아 두면 템플릿 기준일이 바뀔 때 조용히 빈 목록을 보게 된다.
MONTH = "2026-12"  # SCM 제 표만 쓰는 검사용. 시드와 무관하다.
FROM = date(2026, 1, 1)
TO = date(2027, 12, 31)
CONFIRMED = datetime(2026, 12, 20, 3, 0, tzinfo=UTC)


def _plan_month(connection, context) -> str:
    return connection.execute(
        text(
            "SELECT target_month FROM mes.production_plan "
            "WHERE workspace_id=:w AND generation_id=:g AND status='confirmed' "
            "ORDER BY target_month DESC LIMIT 1"
        ),
        _scope(context),
    ).scalar_one()


@pytest.fixture
def scoped(guest_space):
    _, created, engine = guest_space
    context = AuthContext(
        actor_kind="GUEST",
        actor_key="test",
        workspace_id=created["workspaceId"],
        generation_id=created["generationId"],
        user_id=None,
        roles=("GUEST",),
        token=None,
    )
    return engine, context


def _scope(context):
    return {"w": context.workspace_id, "g": context.generation_id}


def _disable(connection, context, module: str) -> None:
    connection.execute(
        text(
            "UPDATE core.workspace_module SET enabled=false "
            "WHERE workspace_id=:w AND module_key=:m"
        ),
        {"w": context.workspace_id, "m": module},
    )


def _insert(connection, context, table: str, **values) -> int:
    columns = ", ".join(["workspace_id", "generation_id", *values])
    binds = ", ".join([":w", ":g", *(f":{k}" for k in values)])
    return connection.execute(
        text(f"INSERT INTO {table} ({columns}) VALUES ({binds}) RETURNING id"),
        {**_scope(context), **values},
    ).scalar_one()


def _run(connection, context, base_month=MONTH, status="confirmed", version=1) -> int:
    return _insert(
        connection,
        context,
        "scm.forecast_run",
        run_no=f"FC-{base_month}-{version}",
        base_month=base_month,
        horizon_months=12,
        version=version,
        status=status,
        confirmed_at=None if status == "draft" else CONFIRMED,
    )


def _by(rows, code, month=None):
    found = [
        r
        for r in rows
        if r["itemCode"] == code and (month is None or r["month"] == month)
    ]
    return found[0] if found else None


def test_a_off_modules_answer_none_not_empty(scoped):
    """꺼진 솔루션은 빈 목록이 아니라 None이다 — '없다'와 '모른다'는 다른 말이다."""
    engine, context = scoped
    with engine.begin() as connection:
        _disable(connection, context, "scm")
        assert scm.enabled(connection, context) is False
        assert scm.demand_forecast(connection, context, MONTH) is None
        assert scm.sop_plan(connection, context, MONTH) is None
        assert scm.inventory_policies(connection, context) is None
        assert scm.supplier_scores(connection, context, MONTH) is None
        assert scm.monthly_summary(connection, context, MONTH) is None
    with engine.begin() as connection:
        _disable(connection, context, "erp")
        _disable(connection, context, "mes")
        assert erp.shipments_monthly(connection, context, FROM, TO) is None
        assert mes.capacity(connection, context, MONTH) is None
        assert mes.production_plan(connection, context, MONTH) is None


def _move_return(connection, context, item_code: str, on: date) -> None:
    """시드 반품 한 건을 지정한 품목·날짜로 옮긴다. 시드가 반품을 어디에 뒀든 검사는 같다."""
    connection.execute(
        text(
            "UPDATE erp.sales_return_line SET item_id = ("
            "  SELECT id FROM erp.item WHERE workspace_id=:w AND generation_id=:g"
            "    AND item_code=:code) "
            "WHERE workspace_id=:w AND generation_id=:g"
        ),
        {**_scope(context), "code": item_code},
    )
    connection.execute(
        text(
            "UPDATE erp.sales_return SET returned_on=:on "
            "WHERE workspace_id=:w AND generation_id=:g"
        ),
        {**_scope(context), "on": on},
    )


def test_b_shipments_subtract_confirmed_returns(scoped):
    """돌아온 물건은 팔린 적이 없다 — 확정 반품을 그 달 출하에서 뺀다."""
    engine, context = scoped
    with engine.begin() as connection:
        shipped = [
            r
            for r in erp.shipments_monthly(connection, context, FROM, TO)
            if Decimal(r["shipQty"]) > 0
        ]
        assert shipped, "시드에 확정 출하가 있다"
        target = shipped[0]
        _move_return(
            connection,
            context,
            target["itemCode"],
            date(int(target["month"][:4]), int(target["month"][5:7]), 15),
        )
        rows = erp.shipments_monthly(connection, context, FROM, TO)
    hit = _by(rows, target["itemCode"], target["month"])
    assert Decimal(hit["returnQty"]) > 0
    assert hit["shipQty"] == target["shipQty"]
    assert Decimal(hit["qty"]) == Decimal(hit["shipQty"]) - Decimal(hit["returnQty"])
    # 나머지 달은 출하 그대로다.
    assert all(r["qty"] == r["shipQty"] for r in rows if r is not hit)


def test_c_shipments_keep_cancelled_returns_out(scoped):
    """취소한 반품은 빼지 않는다 — 취소된 것은 일어나지 않은 일이다."""
    engine, context = scoped
    with engine.begin() as connection:
        connection.execute(
            text(
                "UPDATE erp.sales_return SET status='cancelled', cancelled_at=:t, "
                "  confirmed_at=NULL, cancel_reason='검사' "
                "WHERE workspace_id=:w AND generation_id=:g"
            ),
            {**_scope(context), "t": CONFIRMED},
        )
        rows = erp.shipments_monthly(connection, context, FROM, TO)
    assert rows
    assert all(r["returnQty"] == "0" and r["qty"] == r["shipQty"] for r in rows)


def test_c2_a_return_without_a_shipment_goes_negative(scoped):
    """그 달에 판 적 없는 품목이 돌아오면 음수다 — 숨기지 않는다, 가져가는 쪽이 0으로 깎는다."""
    engine, context = scoped
    with engine.begin() as connection:
        _move_return(connection, context, "FG-C200", date(2027, 6, 15))
        rows = erp.shipments_monthly(connection, context, FROM, TO)
    row = _by(rows, "FG-C200", "2027-06")
    assert row["shipQty"] == "0"
    assert Decimal(row["qty"]) < 0


def test_d_shipments_respect_the_period(scoped):
    """기간 밖은 세지 않는다 — 양끝은 포함이다."""
    engine, context = scoped
    with engine.begin() as connection:
        every = erp.shipments_monthly(connection, context, FROM, TO)
        month = every[-1]["month"]
        first = date(int(month[:4]), int(month[5:7]), 1)
        last = date(
            int(month[:4]) + (month[5:7] == "12"),
            int(month[5:7]) % 12 + 1,
            1,
        ) - timedelta(days=1)
        rows = erp.shipments_monthly(connection, context, first, last)
    assert rows and all(r["month"] == month for r in rows)


def test_e_capacity_is_unknown_without_cycles_or_shifts(scoped):
    """시드에는 근무조도 표준 사이클도 없다 — 그래서 능력은 0이 아니라 모름이다."""
    engine, context = scoped
    with engine.begin() as connection:
        rows = mes.capacity(connection, context, MONTH)
    assert rows, "게시된 표준경로가 있는 품목은 사이클이 없어도 목록에 나온다"
    assert all(r["capacityQty"] is None for r in rows)
    assert all(r["cycleSec"] is None and r["unknownCycleSteps"] > 0 for r in rows)
    assert all(r["shiftHours"] == "0.0" for r in rows)


def test_f_capacity_counts_the_slowest_process(scoped):
    """능력은 병목이 정한다 — 근무일 × 근무조 시간 × 설비 ÷ 가장 느린 표준 사이클."""
    engine, context = scoped
    with engine.begin() as connection:
        _insert(
            connection,
            context,
            "mes.shift",
            code="D",
            name="주간",
            start_time="08:00",
            end_time="17:00",
            is_active=True,
        )
        # 시드에 표준 사이클이 없다 — 공정마다 다른 값을 넣어 병목을 만든다.
        connection.execute(
            text(
                "UPDATE mes.route_step SET standard_cycle_sec = 10 * sequence_no "
                "WHERE workspace_id=:w AND generation_id=:g"
            ),
            _scope(context),
        )
        rows = mes.capacity(connection, context, MONTH)
        published = connection.execute(
            text(
                "SELECT count(*) FROM mes.route_version "
                "WHERE workspace_id=:w AND generation_id=:g AND status='published'"
            ),
            _scope(context),
        ).scalar_one()
        slowest = connection.execute(
            text(
                "SELECT max(standard_cycle_sec) FROM mes.route_step "
                "WHERE workspace_id=:w AND generation_id=:g"
            ),
            _scope(context),
        ).scalar_one()
    # 게시된 경로를 가진 품목만 나온다(초안 경로는 능력을 주지 않는다).
    assert 0 < len(rows) <= published
    for r in rows:
        assert r["shiftHours"] == "9.0"
        assert 19 <= r["workDays"] <= 23
        assert r["unknownCycleSteps"] == 0
        # 가장 느린 공정이 능력을 정한다 — 첫 공정(10초)이 아니다.
        assert Decimal(r["cycleSec"]) == slowest
        expected = (
            r["workDays"] * 9.0 * 3600 * r["equipmentCount"] / float(r["cycleSec"])
        )
        assert r["capacityQty"] == str(int(expected))


def test_g_capacity_is_unknown_without_equipment(scoped):
    """설비가 배정되지 않은 병목은 0을 못 만드는 게 아니라 모르는 것이다."""
    engine, context = scoped
    with engine.begin() as connection:
        _insert(
            connection,
            context,
            "mes.shift",
            code="D",
            name="주간",
            start_time="08:00",
            end_time="17:00",
            is_active=True,
        )
        connection.execute(
            text(
                "UPDATE mes.route_step SET standard_cycle_sec = 30 "
                "WHERE workspace_id=:w AND generation_id=:g"
            ),
            _scope(context),
        )
        connection.execute(
            text(
                "DELETE FROM mes.process_equipment WHERE workspace_id=:w AND generation_id=:g"
            ),
            _scope(context),
        )
        rows = mes.capacity(connection, context, MONTH)
    assert rows and all(
        r["capacityQty"] is None and r["equipmentCount"] == 0 for r in rows
    )


def test_h_production_plan_counts_confirmed_only(scoped):
    """작성 중인 계획을 S&OP가 실적처럼 읽으면 숫자가 조용히 바뀐다."""
    engine, context = scoped
    with engine.begin() as connection:
        month = _plan_month(connection, context)
        before = mes.production_plan(connection, context, month)
        assert before and all(Decimal(r["planQty"]) > 0 for r in before)
        connection.execute(
            text(
                "UPDATE mes.production_plan SET status='draft' "
                "WHERE workspace_id=:w AND generation_id=:g AND target_month=:m"
            ),
            {**_scope(context), "m": month},
        )
        assert mes.production_plan(connection, context, month) == []


def test_i_scm_gives_confirmed_versions_only(scoped):
    """작성 중·물러난 버전은 밖으로 나가지 않는다 — 가져간 숫자가 조용히 바뀌면 안 된다."""
    engine, context = scoped
    with engine.begin() as connection:
        draft = _run(connection, context, status="draft", version=2)
        _insert(
            connection,
            context,
            "scm.forecast_line",
            forecast_run_id=draft,
            item_code="FG-C200",
            target_month="2027-01",
            method="MA",
            stat_qty=Decimal(100),
            adjusted_qty=Decimal(100),
        )
        assert scm.demand_forecast(connection, context, MONTH) == []

        run = _run(connection, context)
        _insert(
            connection,
            context,
            "scm.forecast_line",
            forecast_run_id=run,
            item_code="FG-C200",
            target_month="2027-01",
            method="SES",
            stat_qty=Decimal(100),
            adjusted_qty=Decimal(120),
            adjust_reason="전시회 수요",
        )
        rows = scm.demand_forecast(connection, context, MONTH)
    assert len(rows) == 1
    assert rows[0]["qty"] == "120.000" and rows[0]["statQty"] == "100.000"
    assert rows[0]["month"] == "2027-01" and rows[0]["baseMonth"] == MONTH


def test_j_sop_tells_shortage_without_blocking(scoped):
    """계획 생산이 능력을 넘으면 알리기만 한다 — 능력은 개략값이다."""
    engine, context = scoped
    with engine.begin() as connection:
        run = _run(connection, context)
        plan = _insert(
            connection,
            context,
            "scm.sop_plan",
            sop_month=MONTH,
            forecast_run_id=run,
            version=1,
            status="confirmed",
            confirmed_at=CONFIRMED,
        )
        for code, production, capacity in (("A", "900", "1000"), ("B", "1200", "1000")):
            _insert(
                connection,
                context,
                "scm.sop_line",
                sop_plan_id=plan,
                item_code=code,
                target_month=MONTH,
                demand_qty=Decimal(900),
                capacity_qty=Decimal(capacity),
                production_qty=Decimal(production),
                target_days=Decimal(15),
                projected_inventory=Decimal(450),
            )
        rows = scm.sop_plan(connection, context, MONTH)
    assert [r["short"] for r in rows] == [False, True]


def test_k_policies_hand_over_the_proposal_only(scoped):
    """물러난 산정은 WMS가 볼 일이 없다 — 품목당 제안 한 건이다."""
    engine, context = scoped
    with engine.begin() as connection:
        for status in ("superseded", "proposed"):
            _insert(
                connection,
                context,
                "scm.inventory_policy",
                item_code="FG-C200",
                calc_month=MONTH,
                avg_monthly_demand=Decimal(3000),
                demand_std=Decimal(300),
                lead_time_days=30,
                service_level=Decimal("0.95"),
                z_value=Decimal("1.645"),
                safety_stock=Decimal(494),
                reorder_point=Decimal(3494),
                status=status,
            )
        rows = scm.inventory_policies(connection, context)
    assert len(rows) == 1 and rows[0]["safetyStock"] == "494.000"


def test_l_supplier_scores_may_lack_a_quality_grade(scoped):
    """QMS가 꺼져 있었으면 품질 등급이 없다 — 없는 것을 D로 만들지 않는다."""
    engine, context = scoped
    with engine.begin() as connection:
        _insert(
            connection,
            context,
            "scm.supplier_score",
            score_month=MONTH,
            partner_code="S-001",
            po_line_count=4,
            on_time_rate=Decimal("0.75"),
            avg_lead_time_days=Decimal("12.5"),
            quality_grade=None,
            score=Decimal("66.5"),
            grade="B",
        )
        rows = scm.supplier_scores(connection, context, MONTH)
    assert rows[0]["qualityGrade"] is None and rows[0]["grade"] == "B"


def test_m_monthly_summary_says_none_not_zero(scoped):
    """맞대 볼 것이 없으면 0%가 아니라 '없음'이다."""
    engine, context = scoped
    with engine.begin() as connection:
        empty = scm.monthly_summary(connection, context, MONTH)
        assert empty["forecastMape"] is None
        assert empty["inventoryDays"] is None
        assert empty["onTimeRate"] is None
        assert empty["shortageItems"] == 0

        run = _run(connection, context, base_month="2026-11")
        _insert(
            connection,
            context,
            "scm.forecast_line",
            forecast_run_id=run,
            item_code="FG-C200",
            target_month=MONTH,
            method="MA",
            stat_qty=Decimal(1000),
            adjusted_qty=Decimal(1000),
        )
        # 실적이 들어와야 비로소 정확도가 생긴다.
        assert scm.monthly_summary(connection, context, MONTH)["forecastMape"] is None
        _insert(
            connection,
            context,
            "scm.demand_history",
            item_code="FG-C200",
            history_month=MONTH,
            qty=Decimal(800),
            captured_at=CONFIRMED,
        )
        summary = scm.monthly_summary(connection, context, MONTH)
    assert summary["forecastMape"] == "25.0"  # |1000-800| / 800
    assert summary["forecastBias"] == "200.000"
