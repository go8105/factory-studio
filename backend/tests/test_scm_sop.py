"""SCM-1e: S&OP·재고 정책·공급처 성과 (DSN-26 F21~F23·F31~F33, 화면 SC-06·SC-07·SC-08).

셈 자체는 `test_scm_statistics.py`가 DB 없이 본다. 여기서는 **읽어 온 숫자를 어떻게 다루는지**를
본다 — 능력을 모를 때, 이력이 모자랄 때, 입고가 없을 때 0이라 말하지 않는지.
"""

from decimal import Decimal
from uuid import uuid4

import pytest
from sqlalchemy import text

SEEDS = ("mes", "erp", "wms", "qms")
EMPTY_MODULES = ("scm",)

BASE = "/api/v1/scm"


@pytest.fixture
def space(guest_space):
    return guest_space[0], guest_space[1]


def _headers(created):
    return {"X-CSRF-Token": created["csrfToken"], "Idempotency-Key": uuid4().hex}


def _post(client, created, path, body=None):
    return client.post(f"{BASE}{path}", json=body, headers=_headers(created))


def _made(client, created, path, body=None, status=201):
    answer = _post(client, created, path, body)
    assert answer.status_code == status, answer.text
    return answer.json()["data"]


def _rows(client, path):
    return client.get(f"{BASE}{path}").json()["data"]


def _scope(created):
    return {"w": created["workspaceId"], "g": created["generationId"]}


@pytest.fixture
def planned(space):
    """팔리는 완제품 하나를 계획 품목으로. 이력·예측·정책은 여기 걸린 품목만 본다."""
    client, created = space
    item = next(
        row
        for row in _rows(client, "/item-candidates")["rows"]
        if row["itemCode"].startswith("FG-")
    )
    _made(
        client,
        created,
        "/plan-items",
        {
            "itemCode": item["itemCode"],
            "itemName": item["name"],
            "unit": item["baseUnit"],
            "leadTimeDays": 30,
            "serviceLevel": "0.95",
        },
    )
    return client, created, item["itemCode"]


@pytest.fixture
def confirmed(planned):
    """확정 예측 한 벌과 그 기준 월. S&OP는 여기서 출발한다."""
    client, created, code = planned
    result = _made(
        client,
        created,
        "/demand-history/capture",
        {"dateFrom": "2026-01-01", "dateTo": "2026-12-31"},
        status=200,
    )
    assert result["months"], "시드에 그 품목의 출하가 있어야 한다"
    base = result["months"][-1]
    run = _made(
        client, created, "/forecast-runs", {"baseMonth": base, "horizonMonths": 3}
    )
    _made(client, created, f"/forecast-runs/{run['id']}/confirm", status=200)
    return client, created, code, base


def test_a_sop_needs_a_confirmed_forecast(planned):
    """S&OP는 수요에서 출발한다 — 확정한 예측이 없으면 펼 것이 없다."""
    client, created, _ = planned
    answer = _post(client, created, "/sop-plans", {"sopMonth": "2026-08"})
    assert answer.status_code == 409, answer.text
    assert answer.json()["error"]["details"]["reason"] == "NO_FORECAST"


def test_b_sop_spreads_demand_over_the_forecast_months(confirmed):
    """품목 × 월로 편다. 계획 생산 = 수요 + 목표 재고 − 기초 재고."""
    client, created, code, base = confirmed
    plan = _made(client, created, "/sop-plans", {"sopMonth": base, "targetDays": "30"})
    assert plan["status"] == "draft" and plan["version"] == 1
    assert plan["itemCount"] == 1 and plan["lineCount"] == len(plan["months"]) == 3
    assert plan["stockOff"] is False, "WMS를 켠 공간이라 기초 재고를 읽는다"
    lines = _rows(client, f"/sop-plans/{plan['id']}/lines")
    assert {line["itemCode"] for line in lines} == {code}
    first = lines[0]
    # 예상 기말 = 기초 + 생산 − 수요. 목표 일수가 30이면 한 달치를 남긴다.
    assert Decimal(first["projectedInventory"]) >= 0
    assert Decimal(first["targetInventory"]) == Decimal(first["demandQty"])


def test_c_unknown_capacity_is_not_a_shortage(confirmed):
    """시드에는 표준 사이클이 하나도 없다 — 능력은 **모름**이지 0이 아니다(1b)."""
    client, created, _, base = confirmed
    plan = _made(client, created, "/sop-plans", {"sopMonth": base})
    assert plan["unknownCapacity"] == plan["lineCount"]
    lines = _rows(client, f"/sop-plans/{plan['id']}/lines")
    assert all(line["capacityKnown"] is False for line in lines)
    assert all(line["short"] is False for line in lines), "모르는 것은 부족이 아니다"


def test_d_confirming_supersedes_the_old_version(confirmed):
    """기준 월마다 확정은 하나다 — MES가 확정본 하나만 읽어 간다(Q4)."""
    client, created, _, base = confirmed
    first = _made(client, created, "/sop-plans", {"sopMonth": base})
    _made(client, created, f"/sop-plans/{first['id']}/confirm", status=200)
    again = _post(client, created, f"/sop-plans/{first['id']}/confirm")
    assert again.status_code == 409
    assert again.json()["error"]["details"]["reason"] == "NOT_DRAFT"

    second = _made(client, created, "/sop-plans", {"sopMonth": base})
    assert second["version"] == 2
    _made(client, created, f"/sop-plans/{second['id']}/confirm", status=200)
    plans = {plan["id"]: plan["status"] for plan in _rows(client, "/sop-plans")}
    assert plans[first["id"]] == "superseded" and plans[second["id"]] == "confirmed"


def test_e_policy_skips_an_item_without_variation(planned):
    """한 달 이력으로 안전재고 0을 적으면 "변동이 없다"는 거짓말이 된다 — 건너뛴다."""
    client, created, code = planned
    _made(
        client,
        created,
        "/demand-history/capture",
        {"dateFrom": "2026-01-01", "dateTo": "2026-12-31"},
        status=200,
    )
    result = _made(
        client, created, "/inventory-policies/calculate", {"month": "2026-12"}, 200
    )
    assert result["proposed"] == 0 and result["skipped"] == [code]
    assert _rows(client, "/inventory-policies") == []


def test_f_policy_proposes_one_row_per_item(guest_space, planned):
    """품목마다 제안은 하나다 — 다시 산정하면 옛 제안이 물러난다."""
    client, created, code = planned
    engine = guest_space[2]
    with engine.begin() as connection:
        for month, qty in (("2026-10", 100), ("2026-11", 140), ("2026-12", 120)):
            connection.execute(
                text(
                    "INSERT INTO scm.demand_history (workspace_id, generation_id, "
                    "item_code, history_month, qty, captured_at) "
                    "VALUES (:w, :g, :code, :month, :qty, now())"
                ),
                {**_scope(created), "code": code, "month": month, "qty": qty},
            )
    result = _made(
        client, created, "/inventory-policies/calculate", {"month": "2026-12"}, 200
    )
    assert result["proposed"] == 1 and result["skipped"] == []
    row = _rows(client, "/inventory-policies")[0]
    assert row["itemCode"] == code and row["status"] == "proposed"
    assert row["zValue"] == "1.645" and row["leadTimeDays"] == 30
    assert Decimal(row["safetyStock"]) > 0
    assert Decimal(row["reorderPoint"]) >= Decimal(row["safetyStock"])

    _made(client, created, "/inventory-policies/calculate", {"month": "2026-12"}, 200)
    assert len(_rows(client, "/inventory-policies")) == 1
    assert len(_rows(client, "/inventory-policies?status=superseded")) == 1


def test_g_supplier_scores_only_what_arrived(space, guest_space):
    """입고가 없는 공급처는 0%가 아니라 **점수가 없다** — 본 것만 말한다."""
    client, created = space
    engine = guest_space[2]
    with engine.begin() as connection:
        month = connection.execute(
            text(
                "SELECT to_char(inspected_at AT TIME ZONE 'Asia/Seoul', 'YYYY-MM') "
                "FROM wms.inbound_notice WHERE workspace_id=:w AND generation_id=:g "
                "AND status='INSPECTED' ORDER BY inspected_at LIMIT 1"
            ),
            _scope(created),
        ).scalar_one()
    result = _made(client, created, "/supplier-scores/evaluate", {"month": month}, 200)
    assert result["scored"] >= 1, "시드 입고는 발주번호를 달고 있다"
    rows = _rows(client, f"/supplier-scores?month={month}")
    assert len(rows) == result["scored"]
    scored = rows[0]
    assert scored["partnerCode"] not in result["noReceipt"]
    # 발주도 입고도 없던 거래처는 **줄이 없다** — 0%가 아니라 잰 적이 없는 것이다.
    partners = {
        row["partnerCode"] for row in _rows(client, "/partner-candidates")["rows"]
    }
    assert partners - {row["partnerCode"] for row in rows}
    assert scored["grade"] in ("A", "B", "C", "D")
    assert Decimal(scored["onTimeRate"]) <= 1


def test_h_evaluating_again_overwrites_the_month(space, guest_space):
    """월·공급처마다 한 줄이다 — 다시 재면 덮어쓴다(스냅샷이지 전표가 아니다)."""
    client, created = space
    engine = guest_space[2]
    with engine.begin() as connection:
        month = connection.execute(
            text(
                "SELECT to_char(inspected_at AT TIME ZONE 'Asia/Seoul', 'YYYY-MM') "
                "FROM wms.inbound_notice WHERE workspace_id=:w AND generation_id=:g "
                "AND status='INSPECTED' ORDER BY inspected_at LIMIT 1"
            ),
            _scope(created),
        ).scalar_one()
    first = _made(client, created, "/supplier-scores/evaluate", {"month": month}, 200)
    again = _made(client, created, "/supplier-scores/evaluate", {"month": month}, 200)
    assert again["scored"] == first["scored"]
    assert len(_rows(client, f"/supplier-scores?month={month}")) == first["scored"]
