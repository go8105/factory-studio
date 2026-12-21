"""DSN-11 1i 원가·예산·자산: 원가 계산·이익 분석·예산 실적·고정자산 상각."""

from decimal import Decimal
from uuid import uuid4

import pytest

BASE = "/api/v1/erp"
MONTH = "2026-08"  # conftest 기준일(2026-09-24) 직전 달. 수불·생산이 모두 있다.


def _headers(data):
    return {"X-CSRF-Token": data["csrfToken"], "Idempotency-Key": uuid4().hex}


def _call(client, data, method, path, body=None):
    return client.request(method, f"{BASE}{path}", json=body, headers=_headers(data))


def _get(client, path):
    return client.get(f"{BASE}{path}").json()["data"]


def _id(client, path, field, value):
    return next(r["id"] for r in _get(client, path) if r[field] == value)


@pytest.fixture
def erp(guest_space):
    return guest_space[0], guest_space[1]


def _run(client, data, month=MONTH):
    made = _call(client, data, "POST", "/cost-runs", {"month": month})
    assert made.status_code == 201, made.text
    return made.json()["data"]


# ---- E-27 원가 계산 ----
def test_a_cost_run_balances_every_item_row(erp):
    """기초 + 입고 − 출고가 기말이다. 단가는 (기초금액+입고금액)÷(기초수량+입고수량)이다."""
    client, data = erp
    run = _run(client, data)
    body = _get(client, f"/cost-runs/{run['id']}")
    assert body["status"] == "draft" and body["version"] == 1
    assert body["items"], body
    for row in body["items"]:
        opening, moved_in, out = (
            Decimal(row[k]) for k in ("openingQty", "inQty", "outQty")
        )
        assert Decimal(row["closingQty"]) == opening + moved_in - out
        assert Decimal(row["closingAmount"]) == (
            Decimal(row["openingAmount"])
            + Decimal(row["inAmount"])
            - Decimal(row["outAmount"])
        )
        if opening + moved_in > 0:
            expected = (Decimal(row["openingAmount"]) + Decimal(row["inAmount"])) / (
                opening + moved_in
            )
            assert abs(Decimal(row["unitCost"]) - expected) <= Decimal("0.0001")


def test_allocation_splits_the_month_cost_by_production(erp):
    """재료비·노무비·경비를 생산 수량 비율로 나눈다. 단위원가는 나눈 합 ÷ 생산 수량이다."""
    client, data = erp
    run = _run(client, data)
    body = _get(client, f"/cost-runs/{run['id']}")
    assert body["allocations"], body
    for row in body["allocations"]:
        produced = Decimal(row["producedQty"])
        assert produced > 0
        total = sum(
            Decimal(row[k]) for k in ("materialCost", "laborCost", "overheadCost")
        )
        assert Decimal(row["totalCost"]) == total
        assert abs(Decimal(row["unitCost"]) - total / produced) <= Decimal("0.0001")
    # 배부한 노무비 합은 그 달 노무비를 넘지 않는다(반올림으로 조금 모자랄 수는 있다).
    labour = sum(Decimal(r["laborCost"]) for r in body["allocations"])
    assert labour <= Decimal(body["laborCost"])


def test_recalculating_makes_a_new_version_and_keeps_the_old_one(erp):
    client, data = erp
    first = _run(client, data)
    second = _run(client, data)
    assert second["version"] == first["version"] + 1
    assert {r["id"] for r in _get(client, "/cost-runs")} >= {
        first["id"],
        second["id"],
    }


def test_confirming_supersedes_the_earlier_confirmed_run(erp):
    client, data = erp
    first = _run(client, data)
    assert (
        _call(client, data, "POST", f"/cost-runs/{first['id']}/confirm").status_code
        == 200
    )
    second = _run(client, data)
    assert (
        _call(client, data, "POST", f"/cost-runs/{second['id']}/confirm").status_code
        == 200
    )
    runs = {r["id"]: r["status"] for r in _get(client, "/cost-runs?year=2026")}
    assert runs[first["id"]] == "superseded"
    assert runs[second["id"]] == "confirmed"


def test_confirming_writes_the_cost_of_sales_entry(erp):
    client, data = erp
    run = _run(client, data)
    _call(client, data, "POST", f"/cost-runs/{run['id']}/confirm")
    entries = _get(client, "/journal-entries?limit=200")
    rows = entries["rows"] if isinstance(entries, dict) else entries
    made = [r for r in rows if r["entryKind"] == "COGS"]
    assert made, "확정한 원가에 매출원가 전표가 따라와야 한다."
    assert made[0]["sourceRef"] == f"CST-{MONTH}-v{run['version']}"


def test_a_confirmed_run_cannot_be_deleted_or_confirmed_twice(erp):
    client, data = erp
    run = _run(client, data)
    _call(client, data, "POST", f"/cost-runs/{run['id']}/confirm")
    again = _call(client, data, "POST", f"/cost-runs/{run['id']}/confirm")
    assert (
        again.status_code == 409
        and again.json()["error"]["details"]["reason"] == "NOT_DRAFT"
    )
    removed = _call(client, data, "DELETE", f"/cost-runs/{run['id']}")
    assert removed.status_code == 409


def test_a_draft_run_can_be_deleted_with_its_rows(erp):
    client, data = erp
    run = _run(client, data)
    assert _call(client, data, "DELETE", f"/cost-runs/{run['id']}").status_code == 204
    assert client.get(f"{BASE}/cost-runs/{run['id']}").status_code == 404


# ---- E-28 이익 분석 ----
def test_profit_reports_quantity_without_a_cost_instead_of_zero(erp):
    """원가를 모르는 수량을 0원으로 보지 않는다 — 몇 개인지 세어 알린다."""
    client, data = erp
    before = _get(client, "/profit?date_from=2026-08-01&date_to=2026-08-31")
    assert Decimal(before["qtyWithoutCost"]) > 0
    assert Decimal(before["costTotal"]) == 0
    run = _run(client, data)
    _call(client, data, "POST", f"/cost-runs/{run['id']}/confirm")
    after = _get(client, "/profit?date_from=2026-08-01&date_to=2026-08-31")
    assert Decimal(after["qtyWithoutCost"]) < Decimal(before["qtyWithoutCost"])
    assert Decimal(after["costTotal"]) > 0
    assert Decimal(after["profitTotal"]) == Decimal(after["salesTotal"]) - Decimal(
        after["costTotal"]
    )


# ---- E-42 예산·실적 ----
def test_the_seeded_budget_compares_plan_with_posted_entries(erp):
    client, _ = erp
    budgets = _get(client, "/budgets")
    confirmed = next(b for b in budgets if b["status"] == "confirmed")
    body = _get(client, f"/budgets/{confirmed['id']}")
    assert body["lines"], body
    for line in body["lines"]:
        assert Decimal(line["diff"]) == Decimal(line["amount"]) - Decimal(
            line["actualAmount"]
        )
    assert Decimal(body["actualTotal"]) > 0, "확정 전표가 실적으로 잡혀야 한다."


def test_a_new_version_copies_the_confirmed_lines(erp):
    client, data = erp
    year = _get(client, "/budgets")[0]["budgetYear"]
    made = _call(client, data, "POST", "/budgets", {"year": year})
    assert made.status_code == 201, made.text
    body = made.json()["data"]
    assert body["version"] >= 2 and body["copied"] > 0


def test_a_confirmed_budget_cannot_be_edited(erp):
    client, data = erp
    confirmed = next(b for b in _get(client, "/budgets") if b["status"] == "confirmed")
    blocked = _call(
        client, data, "PUT", f"/budgets/{confirmed['id']}/lines", {"lines": []}
    )
    assert blocked.status_code == 409
    assert blocked.json()["error"]["details"]["reason"] == "NOT_DRAFT"


def test_replacing_lines_rejects_a_duplicated_point(erp):
    client, data = erp
    year = _get(client, "/budgets")[0]["budgetYear"]
    draft = _call(client, data, "POST", "/budgets", {"year": year}).json()["data"]
    line = {
        "budgetMonth": f"{year}-01",
        "departmentId": _id(client, "/departments?limit=50", "code", "D-ADMIN"),
        "accountId": _id(
            client, "/accounts?limit=200", "accountCode", "WELFARE_EXPENSE"
        ),
        "amount": "100000",
    }
    twice = _call(
        client, data, "PUT", f"/budgets/{draft['id']}/lines", {"lines": [line, line]}
    )
    assert twice.status_code == 400
    once = _call(
        client, data, "PUT", f"/budgets/{draft['id']}/lines", {"lines": [line]}
    )
    assert once.status_code == 200 and once.json()["data"]["lineCount"] == 1


def test_a_budget_without_lines_cannot_be_confirmed(erp):
    client, data = erp
    year = _get(client, "/budgets")[0]["budgetYear"]
    draft = _call(client, data, "POST", "/budgets", {"year": year}).json()["data"]
    _call(client, data, "PUT", f"/budgets/{draft['id']}/lines", {"lines": []})
    blocked = _call(client, data, "POST", f"/budgets/{draft['id']}/confirm")
    assert blocked.status_code == 409
    assert blocked.json()["error"]["details"]["reason"] == "NO_LINES"


# ---- E-43 고정자산·감가상각 ----
def test_the_asset_list_shows_cost_minus_accumulated(erp):
    client, _ = erp
    rows = _get(client, "/asset-summary")
    assert rows, rows
    for row in rows:
        assert Decimal(row["bookValue"]) == Decimal(row["acquisitionCost"]) - Decimal(
            row["accumulated"]
        )


def test_running_a_month_depreciates_every_active_asset_once(erp):
    client, data = erp
    first = _call(client, data, "POST", "/depreciations/run", {"month": MONTH})
    assert first.status_code == 201, first.text
    made = first.json()["data"]
    assert made["created"] > 0 and Decimal(made["amount"]) > 0
    again = _call(client, data, "POST", "/depreciations/run", {"month": MONTH})
    assert again.json()["data"]["created"] == 0
    assert again.json()["data"]["skipped"] == made["created"]


def test_depreciation_carries_an_entry_and_shows_it(erp):
    client, data = erp
    _call(client, data, "POST", "/depreciations/run", {"month": MONTH})
    rows = _get(client, f"/depreciations?month={MONTH}")
    assert rows and all(r["entryNo"] for r in rows), rows


def test_straight_line_never_depreciates_past_the_salvage_amount(erp):
    """내용연수를 지나도록 돌려도 누계는 취득가 − 잔존가에서 멈춘다."""
    client, data = erp
    for month in (f"2026-{m:02d}" for m in range(1, 10)):
        _call(client, data, "POST", "/depreciations/run", {"month": month})
    for row in _get(client, "/asset-summary"):
        limit = Decimal(row["acquisitionCost"]) - Decimal(row["salvageAmount"])
        assert Decimal(row["accumulated"]) <= limit


def test_a_depreciated_asset_keeps_its_basis(erp):
    client, data = erp
    _call(client, data, "POST", "/depreciations/run", {"month": MONTH})
    asset = _get(client, "/fixed-assets?limit=50")[0]
    blocked = _call(
        client,
        data,
        "PATCH",
        f"/fixed-assets/{asset['id']}",
        {"usefulLifeMonths": 12},
    )
    assert blocked.status_code == 409
    assert blocked.json()["error"]["details"]["reason"] == "DEPRECIATED"
    # 이름은 바꿀 수 있다 — 상각의 바탕이 아니다.
    renamed = _call(
        client, data, "PATCH", f"/fixed-assets/{asset['id']}", {"name": "이름 바꿈"}
    )
    assert renamed.status_code == 200


def test_a_declining_rate_is_only_for_the_declining_method(erp):
    client, data = erp
    body = {
        "assetNo": "FA-TEST",
        "name": "검사용 자산",
        "acquiredOn": "2026-01-15",
        "acquisitionCost": "1000000",
        "salvageAmount": "100000",
        "usefulLifeMonths": 36,
        "method": "STRAIGHT",
        "decliningRate": "0.4",
        "assetAccountId": _id(
            client, "/accounts?limit=200", "accountCode", "FIXED_ASSET"
        ),
        "expenseAccountId": _id(
            client, "/accounts?limit=200", "accountCode", "DEPRECIATION_EXPENSE"
        ),
        "accumulatedAccountId": _id(
            client, "/accounts?limit=200", "accountCode", "ACC_DEPRECIATION"
        ),
    }
    bad = _call(client, data, "POST", "/fixed-assets", body)
    assert bad.status_code == 400
    good = _call(client, data, "POST", "/fixed-assets", {**body, "method": "DECLINING"})
    assert good.status_code == 201


def test_salvage_must_be_below_the_acquisition_cost(erp):
    client, data = erp
    asset = _get(client, "/fixed-assets?limit=50")[0]
    bad = _call(
        client,
        data,
        "PATCH",
        f"/fixed-assets/{asset['id']}",
        {"salvageAmount": asset["acquisitionCost"]},
    )
    assert bad.status_code in (400, 409)
