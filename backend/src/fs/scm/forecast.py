"""수요 예측 — SC-04 실행·조정·확정, SC-05 정확도 (DSN-26 F12~F15, Q2·Q3).

한 번의 **실행(run)** 은 기준 월까지의 이력으로 다음 달부터 수평선만큼을 예측한 한 벌이다.
세 방법을 모두 되짚어 보고 오차가 가장 작은 것을 추천하되, 사람이 방법도 값도 바꾼다.

**확정한 예측은 고치지 않는다**(Q3). ERP가 판매계획 초안으로 가져가므로, 가져간 숫자가
뒤에서 바뀌면 안 된다. 다시 세우려면 새 버전을 만들고 확정한다 — 옛 확정본은 물러난다.
"""

from __future__ import annotations

from decimal import Decimal
from typing import Any

from sqlalchemy import Connection, text

from fs.common.auth import AuthContext
from fs.common.engine import action, read
from fs.common.master import present
from fs.common.scope import read_scope
from fs.scm import statistics as st
from fs.scm.service import _S, MODULE, _conflict, _invalid, _missing, _on, _scope

_RUNS = f"""
SELECT r.id, r.run_no, r.base_month, r.horizon_months, r.version, r.status,
       r.confirmed_at, r.created_at,
       (SELECT count(*) FROM scm.forecast_line l
         WHERE l.workspace_id=r.workspace_id AND l.generation_id=r.generation_id
           AND l.forecast_run_id=r.id) line_count,
       (SELECT count(DISTINCT l.item_code) FROM scm.forecast_line l
         WHERE l.workspace_id=r.workspace_id AND l.generation_id=r.generation_id
           AND l.forecast_run_id=r.id) item_count
FROM scm.forecast_run r WHERE {_on("r")}
"""

_LINES = f"""
SELECT l.id, l.item_code, l.target_month, l.method, l.stat_qty, l.adjusted_qty,
       l.adjust_reason, l.method_mape, p.item_name, p.unit
FROM scm.forecast_line l
LEFT JOIN scm.plan_item p ON p.workspace_id=l.workspace_id
 AND p.generation_id=l.generation_id AND p.item_code=l.item_code
WHERE {_on("l")} AND l.forecast_run_id=:run
ORDER BY l.item_code, l.target_month
"""


def runs(
    context: AuthContext, *, offset: int = 0, limit: int = 20
) -> tuple[list[dict[str, Any]], int]:
    with read() as connection:
        scoped = read_scope(connection, context, MODULE)
        params = {**_scope(scoped), "offset": offset, "limit": limit}
        total = connection.execute(
            text(f"SELECT count(*) FROM scm.forecast_run r WHERE {_on('r')}"), params
        ).scalar_one()
        rows = connection.execute(
            text(
                _RUNS
                + " ORDER BY r.base_month DESC, r.version DESC OFFSET :offset LIMIT :limit"
            ),
            params,
        ).mappings()
        return [present(row) for row in rows], total


def lines(context: AuthContext, run_id: int) -> list[dict[str, Any]]:
    with read() as connection:
        scoped = read_scope(connection, context, MODULE)
        rows = connection.execute(
            text(_LINES), {**_scope(scoped), "run": run_id}
        ).mappings()
        return [present(row) for row in rows]


def _history(connection: Connection, scoped: AuthContext, base_month: str):
    """품목별 이력 `{코드: [(월, 수량)]}`. 기준 월까지만 본다 — 그 뒤는 아직 모르는 일이다."""
    found: dict[str, list[tuple[str, Decimal]]] = {}
    for row in connection.execute(
        text(
            f"SELECT item_code, history_month, qty FROM scm.demand_history "
            f"WHERE {_S} AND history_month <= :base ORDER BY item_code, history_month"
        ),
        {**_scope(scoped), "base": base_month},
    ):
        found.setdefault(row[0], []).append((row[1], row[2]))
    return found


def _fetch_run(connection: Connection, scoped: AuthContext, run_id: int):
    row = (
        connection.execute(
            text(f"SELECT * FROM scm.forecast_run WHERE {_S} AND id=:id"),
            {**_scope(scoped), "id": run_id},
        )
        .mappings()
        .one_or_none()
    )
    if row is None:
        raise _missing("예측 실행을 찾을 수 없습니다.")
    return row


def _plan_items(connection: Connection, scoped: AuthContext):
    return (
        connection.execute(
            text(
                f"SELECT item_code, method_pref FROM scm.plan_item "
                f"WHERE {_S} AND is_planned ORDER BY item_code"
            ),
            _scope(scoped),
        )
        .mappings()
        .all()
    )


def _item_lines(
    item_code: str, preference: str, history, targets: list[str]
) -> list[dict[str, Any]]:
    """품목 하나의 월별 줄. 고른 방법이 그 달을 못 내면 이동평균으로 내려앉는다."""
    if preference == "AUTO":
        method, error = st.choose(history)
    else:
        method, error = preference, st.backtest(preference, history)
    if st.predict(method, history, targets[0]) is None:
        method, error = "MA", st.backtest("MA", history)
    out = []
    for month in targets:
        guess = st.predict(method, history, month)
        if guess is None:
            continue
        out.append(
            {
                "item_code": item_code,
                "target_month": month,
                "method": method,
                "stat_qty": guess,
                "adjusted_qty": guess,
                "method_mape": error,
            }
        )
    return out


def create_run(
    context: AuthContext, base_month: str, horizon: int, key: str
) -> dict[str, Any]:
    """기준 월까지의 이력으로 새 예측 버전을 세운다. **이력이 없는 품목은 줄이 없다.**"""

    def run(connection: Connection, scoped: AuthContext):
        items = _plan_items(connection, scoped)
        if not items:
            raise _conflict(
                "계획 대상 품목이 없습니다. SC-09에서 먼저 고르세요.", "NO_PLAN_ITEM"
            )
        histories = _history(connection, scoped, base_month)
        targets = st.months_after(base_month, horizon)
        version = connection.execute(
            text(
                f"SELECT coalesce(max(version), 0) + 1 FROM scm.forecast_run "
                f"WHERE {_S} AND base_month=:base"
            ),
            {**_scope(scoped), "base": base_month},
        ).scalar_one()
        run_id = connection.execute(
            text(
                "INSERT INTO scm.forecast_run "
                "(workspace_id, generation_id, run_no, base_month, horizon_months, version, status) "
                "VALUES (:w, :g, :no, :base, :horizon, :version, 'draft') RETURNING id"
            ),
            {
                **_scope(scoped),
                "no": f"FC-{base_month}-{version:02d}",
                "base": base_month,
                "horizon": horizon,
                "version": version,
            },
        ).scalar_one()
        made = [
            line
            for item in items
            if histories.get(item["item_code"])
            for line in _item_lines(
                item["item_code"],
                item["method_pref"],
                histories[item["item_code"]],
                targets,
            )
        ]
        for line in made:
            connection.execute(
                text(
                    "INSERT INTO scm.forecast_line (workspace_id, generation_id, "
                    "forecast_run_id, item_code, target_month, method, stat_qty, "
                    "adjusted_qty, method_mape) VALUES (:w, :g, :run, :item_code, "
                    ":target_month, :method, :stat_qty, :adjusted_qty, :method_mape)"
                ),
                {**_scope(scoped), "run": run_id, **line},
            )
        result = present(_fetch_run(connection, scoped, run_id)) | {
            "lineCount": len(made),
            "itemCount": len({line["item_code"] for line in made}),
            # 이력이 없어 줄을 못 만든 품목. 0건이라고 말하지 않고 누군지 말한다.
            "withoutHistory": [
                item["item_code"]
                for item in items
                if not histories.get(item["item_code"])
            ],
        }
        return result, "forecast_run", run_id

    return action(
        MODULE,
        context,
        "scm.forecast_run.create",
        key,
        {"baseMonth": base_month, "horizon": horizon},
        run,
        201,
    )


def _draft(connection: Connection, scoped: AuthContext, run_id: int):
    found = _fetch_run(connection, scoped, run_id)
    if found["status"] != "draft":
        raise _conflict(
            "확정했거나 물러난 예측은 고치지 않습니다. 새 버전을 만드세요.",
            "NOT_DRAFT",
        )
    return found


def adjust(
    context: AuthContext, line_id: int, qty: Decimal, reason: str | None, key: str
) -> dict[str, Any]:
    """줄 하나의 수량을 고친다. **통계값과 다르면 사유를 적어야 한다**(DB CHECK와 같은 규칙)."""

    def run(connection: Connection, scoped: AuthContext):
        line = (
            connection.execute(
                text(f"SELECT * FROM scm.forecast_line WHERE {_S} AND id=:id"),
                {**_scope(scoped), "id": line_id},
            )
            .mappings()
            .one_or_none()
        )
        if line is None:
            raise _missing("예측 명세를 찾을 수 없습니다.")
        _draft(connection, scoped, line["forecast_run_id"])
        text_reason = (reason or "").strip() or None
        if qty != line["stat_qty"] and (text_reason is None or len(text_reason) < 2):
            raise _invalid(
                "adjust_reason", "통계값과 다르게 적을 때는 사유가 필요합니다."
            )
        updated = (
            connection.execute(
                text(
                    f"UPDATE scm.forecast_line SET adjusted_qty=:qty, adjust_reason=:reason "
                    f"WHERE {_S} AND id=:id RETURNING *"
                ),
                {
                    **_scope(scoped),
                    "id": line_id,
                    "qty": qty,
                    "reason": None if qty == line["stat_qty"] else text_reason,
                },
            )
            .mappings()
            .one()
        )
        return present(updated), "forecast_line", line_id

    return action(
        MODULE,
        context,
        "scm.forecast_line.adjust",
        key,
        {"id": line_id, "qty": str(qty), "reason": reason},
        run,
    )


def set_method(
    context: AuthContext, run_id: int, item_code: str, method: str, key: str
) -> dict[str, Any]:
    """한 품목의 예측 방법을 바꾸고 그 품목 줄을 다시 센다(Q2 — 사람이 방법도 고른다).

    **사람이 고친 값은 지우지 않는다** — 통계값만 다시 세고 조정값은 그대로 둔다.
    """

    def run(connection: Connection, scoped: AuthContext):
        found = _draft(connection, scoped, run_id)
        history = _history(connection, scoped, found["base_month"]).get(item_code)
        if not history:
            raise _conflict("그 품목은 이 실행에 줄이 없습니다.", "NO_LINE")
        error = st.backtest(method, history)
        changed = 0
        for line in connection.execute(
            text(
                f"SELECT * FROM scm.forecast_line WHERE {_S} AND forecast_run_id=:run "
                "AND item_code=:item"
            ),
            {**_scope(scoped), "run": run_id, "item": item_code},
        ).mappings():
            guess = st.predict(method, history, line["target_month"])
            if guess is None:
                raise _conflict(
                    "그 방법은 이력이 모자라 셈이 서지 않습니다.", "NOT_ENOUGH_HISTORY"
                )
            connection.execute(
                text(
                    f"UPDATE scm.forecast_line SET method=:method, stat_qty=:stat, "
                    f"method_mape=:mape, adjusted_qty=CASE WHEN adjust_reason IS NULL "
                    f"THEN :stat ELSE adjusted_qty END WHERE {_S} AND id=:id"
                ),
                {
                    **_scope(scoped),
                    "id": line["id"],
                    "method": method,
                    "stat": guess,
                    "mape": error,
                },
            )
            changed += 1
        return (
            {"itemCode": item_code, "method": method, "changed": changed},
            "forecast_run",
            run_id,
        )

    return action(
        MODULE,
        context,
        "scm.forecast_line.method",
        key,
        {"run": run_id, "itemCode": item_code, "method": method},
        run,
    )


def confirm(context: AuthContext, run_id: int, key: str) -> dict[str, Any]:
    """확정. 같은 기준 월의 옛 확정본은 **물러난다** — 기준 월마다 확정은 하나다."""

    def run(connection: Connection, scoped: AuthContext):
        found = _draft(connection, scoped, run_id)
        empty = connection.execute(
            text(
                f"SELECT count(*) FROM scm.forecast_line WHERE {_S} AND forecast_run_id=:run"
            ),
            {**_scope(scoped), "run": run_id},
        ).scalar_one()
        if not empty:
            raise _conflict("줄이 없는 예측은 확정하지 않습니다.", "EMPTY_RUN")
        connection.execute(
            text(
                f"UPDATE scm.forecast_run SET status='superseded' WHERE {_S} "
                f"AND base_month=:base AND status='confirmed'"
            ),
            {**_scope(scoped), "base": found["base_month"]},
        )
        updated = (
            connection.execute(
                text(
                    f"UPDATE scm.forecast_run SET status='confirmed', confirmed_at=now() "
                    f"WHERE {_S} AND id=:id RETURNING *"
                ),
                {**_scope(scoped), "id": run_id},
            )
            .mappings()
            .one()
        )
        return present(updated), "forecast_run", run_id

    return action(MODULE, context, "scm.forecast_run.confirm", key, {"id": run_id}, run)


# 한 달을 겨눈 확정 예측은 여럿일 수 있다(기준 월이 다른 실행들). 정확도는 **그 달 직전에
# 세운 것**으로 잰다 — 실제로 그 달을 맞히려던 마지막 예측이다.
_ACCURACY = f"""
SELECT h.item_code, h.history_month, h.qty actual, best.adjusted_qty, best.method,
       best.base_month, p.item_name
FROM scm.demand_history h
LEFT JOIN scm.plan_item p ON p.workspace_id=h.workspace_id
 AND p.generation_id=h.generation_id AND p.item_code=h.item_code
LEFT JOIN LATERAL (
  SELECT l.adjusted_qty, l.method, r.base_month
  FROM scm.forecast_line l
  JOIN scm.forecast_run r ON r.workspace_id=l.workspace_id
   AND r.generation_id=l.generation_id AND r.id=l.forecast_run_id
   AND r.status='confirmed'
  WHERE l.workspace_id=h.workspace_id AND l.generation_id=h.generation_id
    AND l.item_code=h.item_code AND l.target_month=h.history_month
    AND r.base_month < h.history_month
  ORDER BY r.base_month DESC LIMIT 1
) best ON true
WHERE {_on("h")} AND h.history_month BETWEEN :month_from AND :month_to
ORDER BY h.history_month DESC, h.item_code
"""


def accuracy(context: AuthContext, month_from: str, month_to: str) -> dict[str, Any]:
    """확정 예측 vs 실적 `{rows, summary}`. 맞대 볼 것이 없으면 **0%가 아니라 None**이다."""
    with read() as connection:
        scoped = read_scope(connection, context, MODULE)
        found = connection.execute(
            text(_ACCURACY),
            {**_scope(scoped), "month_from": month_from, "month_to": month_to},
        ).mappings()
        rows, errors, bias, by_method = [], [], Decimal(0), {}
        for r in found:
            guess = r["adjusted_qty"]
            ape = None
            if guess is not None and r["actual"]:
                ape = (abs(guess - r["actual"]) / r["actual"] * 100).quantize(
                    Decimal("0.1")
                )
                errors.append(ape)
                bias += guess - r["actual"]
                by_method.setdefault(r["method"], []).append(ape)
            rows.append(
                {
                    "itemCode": r["item_code"],
                    "itemName": r["item_name"],
                    "month": r["history_month"],
                    "actual": str(r["actual"]),
                    "forecast": None if guess is None else str(guess),
                    "method": r["method"],
                    "baseMonth": r["base_month"],
                    "ape": None if ape is None else str(ape),
                }
            )
        return {
            "rows": rows,
            "summary": {
                "measured": len(errors),
                "mape": None
                if not errors
                else str((sum(errors) / len(errors)).quantize(Decimal("0.1"))),
                "bias": None if not errors else str(bias),
                "byMethod": {
                    method: str((sum(values) / len(values)).quantize(Decimal("0.1")))
                    for method, values in sorted(by_method.items())
                },
            },
        }
