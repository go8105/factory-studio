"""SCM-1f: 연계와 가시성 (DSN-26 F34·F41·F42, Q3·Q4·Q5).

**SCM은 남의 전표를 만들지 않는다.** ERP가 판매계획 초안을, WMS가 안전재고를 자기 손으로
가져가고, MES는 확정 S&OP를 읽어 보기만 한다. 여기서 보는 것은 그 세 방향과, 저장하지 않고
읽을 때 세는 결품 위험·품목 수급 현황이다.
"""

from decimal import Decimal
from uuid import uuid4

import pytest
from sqlalchemy import text

SEEDS = ("mes", "erp", "wms", "qms")
EMPTY_MODULES = ("scm",)

SCM = "/api/v1/scm"
ERP = "/api/v1/erp"
WMS = "/api/v1/wms"
MES = "/api/v1/mes"


def _headers(created):
    return {"X-CSRF-Token": created["csrfToken"], "Idempotency-Key": uuid4().hex}


def _made(client, created, path, body=None, status=201):
    answer = client.post(path, json=body, headers=_headers(created))
    assert answer.status_code == status, answer.text
    return answer.json()["data"]


def _rows(client, path):
    answer = client.get(path)
    assert answer.status_code == 200, answer.text
    return answer.json()["data"]


def _scope(created):
    return {"w": created["workspaceId"], "g": created["generationId"]}


@pytest.fixture
def space(guest_space):
    return guest_space[0], guest_space[1], guest_space[2]


@pytest.fixture
def confirmed(space):
    """확정 예측 한 벌과 확정 S&OP 한 벌. 밖으로 나가는 것은 확정본뿐이다."""
    client, created, engine = space
    item = next(
        row
        for row in _rows(client, f"{SCM}/item-candidates")["rows"]
        if row["itemCode"].startswith("FG-")
    )
    code = item["itemCode"]
    _made(
        client,
        created,
        f"{SCM}/plan-items",
        {
            "itemCode": code,
            "itemName": item["name"],
            "unit": item["baseUnit"],
            "leadTimeDays": 30,
            "serviceLevel": "0.95",
        },
    )
    result = _made(
        client,
        created,
        f"{SCM}/demand-history/capture",
        {"dateFrom": "2026-01-01", "dateTo": "2026-12-31"},
        status=200,
    )
    base = result["months"][-1]
    run = _made(
        client, created, f"{SCM}/forecast-runs", {"baseMonth": base, "horizonMonths": 3}
    )
    _made(client, created, f"{SCM}/forecast-runs/{run['id']}/confirm", status=200)
    plan = _made(client, created, f"{SCM}/sop-plans", {"sopMonth": base})
    _made(client, created, f"{SCM}/sop-plans/{plan['id']}/confirm", status=200)
    return client, created, engine, code, base


def _policy(engine, created, code, safety="999999"):
    """제안 재고 정책 한 줄을 손으로 넣는다 — 시드 이력만으로는 산정이 건너뛴다."""
    with engine.begin() as connection:
        connection.execute(
            text(
                "INSERT INTO scm.inventory_policy (workspace_id, generation_id, "
                "item_code, calc_month, lead_time_days, service_level, z_value, "
                "avg_monthly_demand, demand_std, safety_stock, reorder_point, "
                "status, created_at) VALUES (:w, :g, :code, '2026-09', 30, 0.95, "
                "1.645, 100, 20, :safety, :safety, 'proposed', now())"
            ),
            {**_scope(created), "code": code, "safety": safety},
        )


# ---- SC-01 공급망 대시보드 (F34·F41) ----
def test_a_dashboard_without_a_confirmed_plan_says_it_does_not_know(space):
    """확정 S&OP가 없으면 '위험 없음'이 아니라 **아직 모른다**다."""
    client, _, _ = space
    view = _rows(client, f"{SCM}/dashboard?month=2026-09")
    assert view["plan"] is None
    assert view["risks"] == [] and view["shorts"] == []
    assert view["items"] == 0


def test_b_dashboard_names_the_first_month_stock_runs_short(confirmed):
    """결품 위험은 예상 재고가 안전재고 밑으로 **처음** 내려가는 달이다 — 품목마다 한 줄."""
    client, created, engine, code, _ = confirmed
    assert _rows(client, f"{SCM}/dashboard?month=2026-09")["risks"] == []
    _policy(engine, created, code)
    view = _rows(client, f"{SCM}/dashboard?month=2026-09")
    risks = view["risks"]
    assert len(risks) == 1 and risks[0]["itemCode"] == code
    assert Decimal(risks[0]["projectedInventory"]) < Decimal(risks[0]["safetyStock"])
    # 능력을 모르는 시드라 부족 경고는 켜지지 않는다(1e에서 정한 규칙).
    assert view["shorts"] == []


# ---- SC-02 품목 수급 현황 (F42) ----
def test_c_item_supply_keeps_actuals_and_forecast_apart(confirmed):
    """지난 달은 실적, 앞 달은 예측이다 — 한 칸에 섞으면 어느 쪽이 사실인지 말할 수 없다."""
    client, _, _, code, base = confirmed
    view = _rows(client, f"{SCM}/item-supply/{code}")
    assert view["itemCode"] == code and view["wmsOff"] is False
    rows = {row["month"]: row for row in view["rows"]}
    assert rows[base]["actualQty"] is not None
    assert rows[base]["forecastQty"] is None, "기준 월은 예측 대상이 아니다"
    future = [row for row in view["rows"] if row["forecastQty"] is not None]
    assert future and all(row["actualQty"] is None for row in future)
    assert all(row["capacityKnown"] is False for row in future), "시드는 능력을 모른다"


def test_d_item_supply_404s_on_an_item_that_is_not_planned(space):
    client, _, _ = space
    assert client.get(f"{SCM}/item-supply/NO-SUCH-ITEM").status_code == 404


# ---- ERP "SCM에서 가져오기" (Q3) ----
def test_e_erp_makes_one_draft_plan_per_month(confirmed):
    """확정 예측을 판매계획 **초안**으로 만든다. 확정은 ERP에서 사람이 한다."""
    client, created, _, _, _ = confirmed
    found = _rows(client, f"{ERP}/scm-forecasts")
    assert found["sourceOff"] is None
    ready = [row for row in found["rows"] if row["state"] == "NEW"]
    assert ready, "확정 예측이 있으면 가져올 달이 있다"
    month = ready[0]["ref"]
    done = _made(
        client, created, f"{ERP}/scm-forecast-imports", {"months": [month]}, 200
    )
    assert done == {"sourceOff": None, "created": 1, "same": 0, "blocked": 0}
    plan = next(
        row
        for row in _rows(client, f"{ERP}/sales-plans")
        if row["targetMonth"] == month
    )
    assert plan["status"] == "draft" and plan["lines"]

    # 같은 달을 다시 눌러도 늘지 않는다 — '그대로'로 센다.
    again = _made(
        client, created, f"{ERP}/scm-forecast-imports", {"months": [month]}, 200
    )
    assert again["created"] == 0 and again["same"] == 1
    assert [
        row
        for row in _rows(client, f"{ERP}/sales-plans")
        if row["targetMonth"] == month
    ] == [plan]


def test_f_erp_does_not_overwrite_a_plan_it_already_has(confirmed):
    """그 달 판매계획이 이미 있으면 받지 않는다 — 고치는 것은 ERP에서 한다."""
    client, created, _, _, _ = confirmed
    found = _rows(client, f"{ERP}/scm-forecasts")
    month = next(row["ref"] for row in found["rows"] if row["state"] == "NEW")
    _made(
        client,
        created,
        f"{ERP}/sales-plans",
        {"planCode": f"X-{month}", "targetMonth": month},
    )
    blocked = next(
        row
        for row in _rows(client, f"{ERP}/scm-forecasts")["rows"]
        if row["ref"] == month
    )
    assert blocked["state"] == "BLOCKED" and blocked["localCode"] == f"X-{month}"
    done = _made(
        client, created, f"{ERP}/scm-forecast-imports", {"months": [month]}, 200
    )
    assert done["blocked"] == 1 and done["created"] == 0


# ---- WMS "SCM에서 가져오기" (Q5) ----
def test_g_wms_takes_the_safety_stock_only(confirmed):
    """안전재고만 옮긴다 — 재주문점은 WMS에 칸이 없다."""
    client, created, engine, code, _ = confirmed
    _policy(engine, created, code, safety="123.456")
    found = _rows(client, f"{WMS}/scm-policies")
    assert found["sourceOff"] is None
    row = next(row for row in found["rows"] if row["ref"] == code)
    assert row["state"] == "NEW" and "재주문점" in row["note"]
    done = _made(client, created, f"{WMS}/scm-policy-imports", {"codes": [code]}, 200)
    assert done["created"] == 1
    with engine.begin() as connection:
        saved = connection.execute(
            text(
                "SELECT safety_stock FROM wms.item WHERE workspace_id=:w "
                "AND generation_id=:g AND item_code=:code"
            ),
            {**_scope(created), "code": code},
        ).scalar_one()
    assert saved == Decimal("123.456")

    # 같은 값을 다시 권하지 않는다.
    again = next(
        row
        for row in _rows(client, f"{WMS}/scm-policies")["rows"]
        if row["ref"] == code
    )
    assert again["state"] == "SAME"


def test_h_wms_cannot_take_an_item_it_does_not_have(space):
    """WMS에 없는 품목은 만들지 않는다 — 품목은 WMS가 소유한다."""
    client, created, engine = space
    _policy(engine, created, "NO-SUCH-ITEM")
    row = next(
        row
        for row in _rows(client, f"{WMS}/scm-policies")["rows"]
        if row["ref"] == "NO-SUCH-ITEM"
    )
    assert row["state"] == "BLOCKED" and "없습니다" in row["blockedReason"]


# ---- MES 확정 S&OP 참고 (Q4) ----
def test_i_mes_reads_the_confirmed_plan_without_copying_it(confirmed):
    """읽어 보여 주기만 한다 — S&OP는 월, 생산계획은 주다."""
    client, _, _, code, _ = confirmed
    view = _rows(client, f"{MES}/scm-sop")
    assert view["sourceOff"] is None
    assert view["rows"] and {row["itemCode"] for row in view["rows"]} == {code}
    assert all(row["capacityKnown"] is False for row in view["rows"])
    assert all(row["productionQty"] is not None for row in view["rows"])


# ---- 지연 복사 (W0-1) ----
def test_j_outside_screens_wake_scm(space):
    """한 번도 열지 않은 공간에서 "SCM을 꺼 뒀다"고 말하면 거짓말이다 — 여기서 깨운다."""
    client, created, engine = space
    with engine.begin() as connection:
        connection.execute(
            text(
                "UPDATE core.workspace_module SET seeded_generation_id=NULL "
                "WHERE workspace_id=:w AND module_key='scm'"
            ),
            {"w": created["workspaceId"]},
        )
    for path in (f"{ERP}/scm-forecasts", f"{WMS}/scm-policies", f"{MES}/scm-sop"):
        assert _rows(client, path)["sourceOff"] is None, path
