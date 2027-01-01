"""SCM-1d: 수요 이력·예측·정확도 (DSN-26 F11~F15, 화면 SC-03·SC-04·SC-05).

**확정한 예측은 고치지 않는다**(Q3) — ERP가 판매계획 초안으로 가져가기 때문이다.
다시 세우려면 새 버전을 확정하고, 옛 확정본은 물러난다.
"""

from uuid import uuid4

import pytest
from sqlalchemy import text

SEEDS = ("mes", "erp")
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


def _patch(client, created, path, body):
    return client.patch(f"{BASE}{path}", json=body, headers=_headers(created))


def _rows(client, path):
    return client.get(f"{BASE}{path}").json()["data"]


def _item(client):
    return _rows(client, "/item-candidates")["rows"][0]


@pytest.fixture
def planned(space):
    """계획 품목 하나. 이력·예측은 여기 걸린 품목만 본다."""
    client, created = space
    item = _item(client)
    _made(
        client,
        created,
        "/plan-items",
        {
            "itemCode": item["itemCode"],
            "itemName": item["name"],
            "unit": item["baseUnit"],
            "leadTimeDays": 30,
        },
    )
    return client, created, item["itemCode"]


def test_a_capture_needs_a_plan_item_and_erp(space):
    """계획 품목이 없으면 무엇을 쌓을지 모른다."""
    client, created = space
    answer = _post(
        client,
        created,
        "/demand-history/capture",
        {"dateFrom": "2026-01-01", "dateTo": "2026-12-31"},
    )
    assert answer.status_code == 409, answer.text
    assert answer.json()["error"]["details"]["reason"] == "NO_PLAN_ITEM"


def test_b_capture_takes_only_planned_items(planned):
    """팔리는 것 전부를 쌓으면 예측 대상이 흐려진다 — 등록한 품목만 받는다."""
    client, created, code = planned
    result = _made(
        client,
        created,
        "/demand-history/capture",
        {"dateFrom": "2026-01-01", "dateTo": "2027-12-31"},
        status=200,
    )
    assert result["skipped"] > 0, "시드에는 계획하지 않은 품목의 출하도 있다"
    rows = _rows(client, "/demand-history")
    assert rows and {r["itemCode"] for r in rows} == {code}
    assert result["added"] == len(rows)
    # 다시 가져와도 늘지 않는다 — 스냅샷이라 덮어쓴다.
    again = _made(
        client,
        created,
        "/demand-history/capture",
        {"dateFrom": "2026-01-01", "dateTo": "2027-12-31"},
        status=200,
    )
    assert again["added"] == 0 and again["unchanged"] == len(rows)
    assert len(_rows(client, "/demand-history")) == len(rows)


def test_c_capture_clamps_a_negative_month_and_says_so(guest_space, planned):
    """반품이 출하보다 많은 달은 음수로 온다(1b). 0으로 깎되 **몇 건인지 말한다.**"""
    client, created, code = planned
    engine = guest_space[2]
    scope = {"w": created["workspaceId"], "g": created["generationId"], "code": code}
    with engine.begin() as connection:
        # 시드 반품을 그 품목·출하가 없는 달로 옮긴다 — 그 달은 '판 적 없는데 돌아왔다'가 된다.
        connection.execute(
            text(
                "UPDATE erp.sales_return_line SET item_id=(SELECT id FROM erp.item "
                " WHERE workspace_id=:w AND generation_id=:g AND item_code=:code) "
                "WHERE workspace_id=:w AND generation_id=:g"
            ),
            scope,
        )
        connection.execute(
            text(
                "UPDATE erp.sales_return SET returned_on='2027-06-15' "
                "WHERE workspace_id=:w AND generation_id=:g"
            ),
            scope,
        )
    result = _made(
        client,
        created,
        "/demand-history/capture",
        {"dateFrom": "2026-01-01", "dateTo": "2027-12-31"},
        status=200,
    )
    assert result["clamped"] == 1
    row = next(
        r for r in _rows(client, "/demand-history") if r["historyMonth"] == "2027-06"
    )
    assert row["qty"] == "0.000"


def test_d_a_run_skips_items_without_history(planned):
    """이력이 없으면 예측할 근거가 없다 — 줄을 만들지 않고 **누군지 말한다.**"""
    client, created, code = planned
    # 원자재는 팔지 않으니 출하 실적이 없다 — 계획은 해도 예측할 근거가 없는 품목이다.
    bare = next(
        r
        for r in _rows(client, "/item-candidates")["rows"]
        if r["itemCode"] == "RM-PBT"
    )
    _made(
        client,
        created,
        "/plan-items",
        {
            "itemCode": bare["itemCode"],
            "itemName": bare["name"],
            "unit": bare["baseUnit"],
            "leadTimeDays": 10,
        },
    )
    _made(
        client,
        created,
        "/demand-history/capture",
        {"dateFrom": "2026-01-01", "dateTo": "2027-12-31"},
        status=200,
    )
    run = _made(
        client, created, "/forecast-runs", {"baseMonth": "2026-12", "horizonMonths": 3}
    )
    assert run["withoutHistory"] == ["RM-PBT"]
    assert run["itemCount"] == 1 and run["lineCount"] == 3
    assert code not in run["withoutHistory"]
    assert run["status"] == "draft" and run["version"] == 1
    lines = _rows(client, f"/forecast-runs/{run['id']}/lines")
    assert {line["targetMonth"] for line in lines} == {"2027-01", "2027-02", "2027-03"}
    assert all(line["adjustedQty"] == line["statQty"] for line in lines)


def test_e_adjusting_needs_a_reason(planned):
    """통계값과 다르게 적을 때는 왜인지 남긴다."""
    client, created, _ = planned
    _made(
        client,
        created,
        "/demand-history/capture",
        {"dateFrom": "2026-01-01", "dateTo": "2027-12-31"},
        status=200,
    )
    run = _made(
        client, created, "/forecast-runs", {"baseMonth": "2026-12", "horizonMonths": 2}
    )
    line = _rows(client, f"/forecast-runs/{run['id']}/lines")[0]
    bare = _patch(client, created, f"/forecast-lines/{line['id']}", {"qty": "999"})
    assert bare.status_code == 400, bare.text
    assert "adjustReason" in bare.json()["error"]["details"]["fields"]
    with_reason = _patch(
        client,
        created,
        f"/forecast-lines/{line['id']}",
        {"qty": "999", "reason": "전시회 수요"},
    )
    assert with_reason.status_code == 200
    assert with_reason.json()["data"]["adjustedQty"] == "999.000"
    # 통계값으로 되돌리면 사유가 없어진다 — 조정이 아니기 때문이다.
    back = _patch(
        client,
        created,
        f"/forecast-lines/{line['id']}",
        {"qty": line["statQty"]},
    )
    assert back.status_code == 200 and back.json()["data"]["adjustReason"] is None


def test_f_confirmed_runs_are_frozen_and_only_one_per_month(planned):
    """기준 월마다 확정은 하나다. 새로 확정하면 옛 확정본이 물러난다."""
    client, created, _ = planned
    _made(
        client,
        created,
        "/demand-history/capture",
        {"dateFrom": "2026-01-01", "dateTo": "2027-12-31"},
        status=200,
    )
    first = _made(
        client, created, "/forecast-runs", {"baseMonth": "2026-12", "horizonMonths": 2}
    )
    _made(client, created, f"/forecast-runs/{first['id']}/confirm", None, status=200)
    line = _rows(client, f"/forecast-runs/{first['id']}/lines")[0]
    frozen = _patch(
        client, created, f"/forecast-lines/{line['id']}", {"qty": line["statQty"]}
    )
    assert frozen.status_code == 409
    assert frozen.json()["error"]["details"]["reason"] == "NOT_DRAFT"

    second = _made(
        client, created, "/forecast-runs", {"baseMonth": "2026-12", "horizonMonths": 2}
    )
    assert second["version"] == 2
    _made(client, created, f"/forecast-runs/{second['id']}/confirm", None, status=200)
    runs = {r["id"]: r["status"] for r in _rows(client, "/forecast-runs")}
    assert runs[first["id"]] == "superseded"
    assert runs[second["id"]] == "confirmed"


def test_g_changing_the_method_keeps_what_a_person_wrote(planned):
    """통계값만 다시 센다 — 사람이 고친 값을 덮지 않는다."""
    client, created, code = planned
    _made(
        client,
        created,
        "/demand-history/capture",
        {"dateFrom": "2026-01-01", "dateTo": "2027-12-31"},
        status=200,
    )
    run = _made(
        client, created, "/forecast-runs", {"baseMonth": "2026-12", "horizonMonths": 2}
    )
    lines = _rows(client, f"/forecast-runs/{run['id']}/lines")
    kept, plain = lines[0], lines[1]
    _patch(
        client,
        created,
        f"/forecast-lines/{kept['id']}",
        {"qty": "777", "reason": "영업 의견"},
    )
    result = _made(
        client,
        created,
        f"/forecast-runs/{run['id']}/method",
        {"itemCode": code, "method": "SES"},
        status=200,
    )
    assert result["changed"] == len(lines)
    after = {
        line["id"]: line for line in _rows(client, f"/forecast-runs/{run['id']}/lines")
    }
    assert after[kept["id"]]["adjustedQty"] == "777.000"
    assert all(line["method"] == "SES" for line in after.values())
    # 사람이 손대지 않은 줄은 새 통계값을 따라간다.
    assert after[plain["id"]]["adjustedQty"] == after[plain["id"]]["statQty"]


def test_h_accuracy_is_none_until_there_is_something_to_compare(guest_space, planned):
    """재 보지 않은 것과 틀리지 않은 것은 다르다.

    시드 출하는 **한 달뿐**이라(템플릿 기준일 2026-09-24) 맞대 볼 것이 생기지 않는다.
    정확도 셈을 보는 검사이므로 이력을 직접 넣는다.
    """
    client, created, code = planned
    engine = guest_space[2]
    scope = {"w": created["workspaceId"], "g": created["generationId"], "code": code}
    with engine.begin() as connection:
        for month, qty in (("2026-07", 100), ("2026-08", 110), ("2026-09", 120)):
            connection.execute(
                text(
                    "INSERT INTO scm.demand_history (workspace_id, generation_id, "
                    "item_code, history_month, qty, captured_at) "
                    "VALUES (:w, :g, :code, :month, :qty, now())"
                ),
                {**scope, "month": month, "qty": qty},
            )

    empty = _rows(client, "/accuracy?month_from=2026-07&month_to=2026-09")
    assert empty["summary"]["mape"] is None
    assert empty["summary"]["measured"] == 0
    assert all(row["forecast"] is None for row in empty["rows"])

    run = _made(
        client, created, "/forecast-runs", {"baseMonth": "2026-08", "horizonMonths": 3}
    )
    _made(client, created, f"/forecast-runs/{run['id']}/confirm", None, status=200)

    measured = _rows(client, "/accuracy?month_from=2026-09&month_to=2026-09")
    assert measured["summary"]["measured"] == 1
    assert measured["summary"]["mape"] is not None
    row = measured["rows"][0]
    assert row["forecast"] is not None and row["baseMonth"] == "2026-08"
    assert row["actual"] == "120.000"

    # 기준 월 자신과 그 앞은 예측 대상이 아니다 — 맞대 볼 것이 없다.
    own = _rows(client, "/accuracy?month_from=2026-07&month_to=2026-08")
    assert own["summary"]["mape"] is None
