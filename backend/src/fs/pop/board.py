"""POP 조회 화면 — 내 작업 목록·작업 일보·라인 현황판 (DSN-22 F32·F33·F35, T-02·T-18·T-19).

세 화면 모두 **계산해서 보여 줄 뿐 아무것도 쓰지 않는다**. 목표는 MES 발행 지시와 WMS 열린
지시에서, 실적은 POP 확정 입력에서 온다 — 둘을 더해 저장해 두면 언젠가 갈라진다.

실적은 **반영된 것과 기다리는 것을 나눠** 센다. 현장이 찍었다고 MES·WMS에 들어간 것은
아니기 때문이다(Q1 지연 가져오기). 현황판이 그 둘을 뭉개면 아무도 숫자를 믿지 않는다.
"""

from __future__ import annotations

from collections import defaultdict
from datetime import date
from decimal import Decimal
from typing import Any

from sqlalchemy import Connection, text

from fs.common.auth import AuthContext
from fs.common.clock import real_today
from fs.common.engine import read
from fs.common.errors import ApiError
from fs.common.scope import read_scope
from fs.mes import interface as mes
from fs.pop.service import MODULE, _row, _scope
from fs.wms import interface as wms

# 확정 시각은 실제 시계다. 하루를 자를 때도 현장의 시계(KST)로 자른다.
_DAY = "(e.confirmed_at AT TIME ZONE 'Asia/Seoul')::date = :on"
_SUMMARY = f"""
SELECT e.terminal_code, e.operator_code, o.name operator_name, e.entry_kind,
       count(*) entries, sum(e.qty) qty, sum(e.good_qty) good_qty,
       sum(e.defect_qty) defect_qty, array_agg(e.entry_no) entry_nos,
       min(e.target_solution) target_solution
FROM pop.entry e
LEFT JOIN pop.operator o ON o.workspace_id=e.workspace_id
 AND o.generation_id=e.generation_id AND o.code=e.operator_code
WHERE e.workspace_id=:w AND e.generation_id=:g AND {_DAY}
"""


def _num(value: Any) -> str | None:
    return None if value is None else f"{Decimal(str(value)):.3f}"


def _terminal(connection: Connection, scoped: AuthContext, code: str):
    found = _row(connection, scoped, "terminal", code)
    if found is None:
        raise ApiError(404, "NOT_FOUND", "단말을 찾을 수 없습니다.")
    return found


def my_tasks(context: AuthContext, terminal_code: str) -> dict[str, Any]:
    """이 단말 자리에서 지금 할 일(T-02). 생산은 MES 발행 지시, 창고는 열린 창고 지시.

    `solutionOff`는 "할 일이 없다"와 "물어볼 솔루션이 꺼져 있다"를 가른다 — 빈 목록만
    보여 주면 현장은 쉬는 줄 안다.
    """
    with read() as connection:
        scoped = read_scope(connection, context, MODULE)
        terminal = _terminal(connection, scoped, terminal_code)
        where = terminal["location_code"]
        if terminal["mode"] == "PRODUCTION":
            tasks = mes.released_work_orders(connection, scoped, where)
        else:
            tasks = wms.pop_tasks(connection, scoped, where)
        return {
            "terminalCode": terminal["code"],
            "terminalName": terminal["name"],
            "mode": terminal["mode"],
            "locationCode": where,
            "solutionOff": tasks is None,
            "tasks": tasks or [],
        }


def _results(
    connection: Connection, scoped: AuthContext, rows: list[Any]
) -> dict[str, str]:
    """입력 번호 → 반영 결과. 목록에 없는 번호는 아직 대기다."""
    verdict: dict[str, str] = {}
    for solution, provider in (("MES", mes), ("WMS", wms)):
        numbers = [
            no
            for row in rows
            if row["target_solution"] == solution
            for no in row["entry_nos"]
        ]
        for number, found in (
            provider.pop_results(connection, scoped, numbers) or {}
        ).items():
            verdict[number] = found["result"]
    return verdict


def _tally(row: Any, verdict: dict[str, str]) -> dict[str, int]:
    counts = {"applied": 0, "rejected": 0, "pending": 0}
    for number in row["entry_nos"]:
        result = verdict.get(number)
        counts[
            "applied" if result == "APPLIED" else "rejected" if result else "pending"
        ] += 1
    return counts


def daily_report(
    context: AuthContext, terminal_code: str, on: date | None = None
) -> dict[str, Any]:
    """그 단말의 하루(T-18). 작업자·입력 종류별 건수와 수량, 그리고 반영 결과."""
    on = on or real_today()
    with read() as connection:
        scoped = read_scope(connection, context, MODULE)
        terminal = _terminal(connection, scoped, terminal_code)
        rows = list(
            connection.execute(
                text(
                    _SUMMARY + " AND e.terminal_code=:code"
                    " GROUP BY e.terminal_code, e.operator_code, o.name, e.entry_kind"
                    " ORDER BY e.operator_code, e.entry_kind"
                ),
                {**_scope(scoped), "code": terminal_code, "on": on},
            ).mappings()
        )
        verdict = _results(connection, scoped, rows)
        return {
            "terminalCode": terminal["code"],
            "terminalName": terminal["name"],
            "mode": terminal["mode"],
            "date": on.isoformat(),
            "rows": [
                {
                    "operatorCode": r["operator_code"],
                    "operatorName": r["operator_name"],
                    "entryKind": r["entry_kind"],
                    "entries": r["entries"],
                    "qty": _num(r["qty"]),
                    "goodQty": _num(r["good_qty"]),
                    "defectQty": _num(r["defect_qty"]),
                    **_tally(r, verdict),
                }
                for r in rows
            ],
        }


def line_board(context: AuthContext, on: date | None = None) -> dict[str, Any]:
    """라인 현황판(T-19). 공정마다 목표·실적·불량·비가동·호출 한 줄.

    목표는 **발행 지시의 수량**이고 실적은 **반영된 작업 완료**다. 아직 가져가지 않은 입력은
    따로 센다 — 큰 화면에 걸어 두는 숫자가 나중에 줄어들면 아무도 보지 않는다.
    """
    on = on or real_today()
    with read() as connection:
        scoped = read_scope(connection, context, MODULE)
        params = _scope(scoped)
        terminals = list(
            connection.execute(
                text(
                    "SELECT code, name, location_code FROM pop.terminal "
                    "WHERE workspace_id=:w AND generation_id=:g AND is_active "
                    "AND mode='PRODUCTION' ORDER BY location_code, code"
                ),
                params,
            ).mappings()
        )
        where_of = {t["code"]: t["location_code"] for t in terminals}
        orders = mes.released_work_orders(connection, scoped, None, limit=500) or []
        plan: dict[str, dict[str, Any]] = defaultdict(
            lambda: {"planQty": Decimal(0), "orders": set(), "lots": 0, "running": 0}
        )
        for one in orders:
            at = plan[one["processCode"]]
            if one["orderNo"] not in at["orders"]:
                at["orders"].add(one["orderNo"])
                at["planQty"] += Decimal(one["planQty"])
            at["lots"] += 1
            at["running"] += one["state"] == "RUNNING"
        # 현황판은 **입력 한 줄씩** 센다. 묶어서 센 뒤 반영 비율로 나누면 없는 숫자가 생긴다.
        rows = list(
            connection.execute(
                text(
                    "SELECT e.terminal_code, e.entry_kind, e.entry_no, e.good_qty, "
                    "e.defect_qty FROM pop.entry e WHERE e.workspace_id=:w "
                    f"AND e.generation_id=:g AND {_DAY} AND e.target_solution='MES' "
                    "AND e.entry_kind IN ('COMPLETE', 'DOWNTIME')"
                ),
                {**params, "on": on},
            ).mappings()
        )
        verdict = (
            mes.pop_results(connection, scoped, [r["entry_no"] for r in rows]) or {}
        )
        done: dict[str, dict[str, Any]] = defaultdict(
            lambda: {
                "goodQty": Decimal(0),
                "defectQty": Decimal(0),
                "pending": 0,
                "downtime": 0,
            }
        )
        for r in rows:
            at = done[where_of.get(r["terminal_code"], r["terminal_code"])]
            if r["entry_kind"] == "DOWNTIME":
                at["downtime"] += 1
                continue
            # 실적은 **반영된 것만** 센다. 거부·대기는 목표를 채우지 않았다.
            if (verdict.get(r["entry_no"]) or {}).get("result") == "APPLIED":
                at["goodQty"] += Decimal(str(r["good_qty"] or 0))
                at["defectQty"] += Decimal(str(r["defect_qty"] or 0))
            else:
                at["pending"] += 1
        calls: dict[str, int] = defaultdict(int)
        for c in connection.execute(
            text(
                "SELECT t.location_code, count(*) n FROM pop.call c "
                "JOIN pop.terminal t ON t.workspace_id=c.workspace_id "
                "AND t.generation_id=c.generation_id AND t.id=c.terminal_id "
                "WHERE c.workspace_id=:w AND c.generation_id=:g AND c.status <> 'DONE' "
                "GROUP BY t.location_code"
            ),
            params,
        ).mappings():
            calls[c["location_code"]] = c["n"]
        places = sorted({t["location_code"] for t in terminals} | set(done) | set(plan))
        return {
            "date": on.isoformat(),
            "lines": [
                {
                    "locationCode": place,
                    "planQty": _num(plan[place]["planQty"]) if place in plan else None,
                    "lots": plan[place]["lots"] if place in plan else 0,
                    "running": plan[place]["running"] if place in plan else 0,
                    "goodQty": _num(done[place]["goodQty"])
                    if place in done
                    else "0.000",
                    "defectQty": _num(done[place]["defectQty"])
                    if place in done
                    else "0.000",
                    "pending": done[place]["pending"] if place in done else 0,
                    "downtime": done[place]["downtime"] if place in done else 0,
                    "calls": calls.get(place, 0),
                }
                for place in places
            ],
        }
