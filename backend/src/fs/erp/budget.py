"""E-42 예산·실적 (DSN-11 F84).

- 예산은 **연 단위 한 묶음**이다. 부서·계정·월마다 한 줄이고, 그 셋이 같은 줄은 둘일 수 없다.
- **명세는 통째로 바꾼다**(`PUT .../lines`). 한 줄씩 고치게 두면 12달 중 몇 달만 들어간 중간
  상태가 생기고, 그 상태로 확정하면 나머지 달은 '예산 0'이 아니라 '예산을 안 세운 달'인데
  화면에서는 구분되지 않는다. 한 번에 받아 한 번에 바꾼다.
- **확정한 예산은 고치지 않는다.** 수정 예산은 새 버전이고, 이전 확정본은 superseded다.
  새 버전을 만들 때 직전 확정본의 명세를 복사해 준다 — 12달을 다시 적게 하지 않는다.
- 실적은 **확정 전표**에서 그때그때 센다(저장하지 않는다). 차변 양수다 — 비용·제조원가는
  차변이 정상이라 쓴 만큼 양수로 쌓인다. 환입·대체로 대변이 크면 음수가 나오고, 그대로 보여 준다.
"""

from __future__ import annotations

from decimal import Decimal
from typing import Any

from sqlalchemy import text

from fs.common.scope import read_scope
from fs.erp.sales import _S, MODULE, _action, _locked, _rows, _s
from fs.erp.service import _read, invalid, not_found

ZERO = Decimal(0)
MAX_LINES = 600  # 부서 10 × 계정 5 × 12달이면 넉넉하다. 한 번에 받는 양을 묶어 둔다.

BUDGET_SQL = f"""
SELECT b.id, b.budget_year, b.version, b.status, b.confirmed_at, b.created_at,
       (SELECT count(*) FROM erp.budget_line l WHERE l.workspace_id=b.workspace_id
         AND l.generation_id=b.generation_id AND l.budget_id=b.id) line_count,
       (SELECT coalesce(sum(l.amount), 0) FROM erp.budget_line l
         WHERE l.workspace_id=b.workspace_id AND l.generation_id=b.generation_id
           AND l.budget_id=b.id) total_amount
FROM erp.budget b
WHERE {_S}"""
# 예산 한 줄에 그 부서·계정·월의 확정 전표 합계를 붙인다.
LINE_SQL = """
SELECT l.id, l.budget_month, l.department_id, d.code department_code,
       d.name department_name, l.account_id, a.account_code, a.account_name,
       a.account_class, l.amount, l.currency,
       coalesce((
         SELECT sum(CASE WHEN jl.side='DEBIT' THEN jl.amount ELSE -jl.amount END)
         FROM erp.journal_line jl
         JOIN erp.journal_entry j ON j.workspace_id=jl.workspace_id
          AND j.generation_id=jl.generation_id AND j.id=jl.journal_entry_id
          AND j.status IN ('confirmed', 'reversed')
         WHERE jl.workspace_id=l.workspace_id AND jl.generation_id=l.generation_id
           AND jl.account_id=l.account_id AND jl.department_id=l.department_id
           AND to_char(j.entry_date, 'YYYY-MM')=l.budget_month
       ), 0) actual_amount
FROM erp.budget_line l
JOIN erp.department d ON d.workspace_id=l.workspace_id
 AND d.generation_id=l.generation_id AND d.id=l.department_id
JOIN erp.account a ON a.workspace_id=l.workspace_id
 AND a.generation_id=l.generation_id AND a.id=l.account_id
WHERE l.workspace_id=:w AND l.generation_id=:g AND l.budget_id=:budget
ORDER BY d.code, a.account_code, l.budget_month"""


def list_budgets(context, year: str | None = None) -> list[dict[str, Any]]:
    where = " AND b.budget_year=:year" if year else ""
    with _read() as connection:
        scoped = read_scope(connection, context, MODULE)
        return _rows(
            connection,
            BUDGET_SQL + where + " ORDER BY b.budget_year DESC, b.version DESC",
            {**_s(scoped), "year": year} if year else _s(scoped),
        )


def get_budget(context, budget_id: int) -> dict[str, Any]:
    with _read() as connection:
        scoped = read_scope(connection, context, MODULE)
        found = _rows(
            connection, BUDGET_SQL + " AND b.id=:id", {**_s(scoped), "id": budget_id}
        )
        if not found:
            raise not_found()
        budget = found[0]
        budget["lines"] = _rows(
            connection, LINE_SQL, {**_s(scoped), "budget": budget_id}
        )
    for line in budget["lines"]:
        line["diff"] = str(Decimal(line["amount"]) - Decimal(line["actualAmount"]))
    planned = sum((Decimal(x["amount"]) for x in budget["lines"]), ZERO)
    actual = sum((Decimal(x["actualAmount"]) for x in budget["lines"]), ZERO)
    budget["actualTotal"] = str(actual)
    budget["diffTotal"] = str(planned - actual)
    # 집행률은 예산이 있을 때만 말한다. 예산이 0인데 쓴 돈이 있으면 비율이 아니라 사실을 보여 준다.
    budget["useRate"] = (
        None
        if planned <= 0
        else str((actual * 100 / planned).quantize(Decimal("0.01")))
    )
    return budget


def _state(connection, scoped, budget_id: int) -> Any:
    found = connection.execute(
        text(f"SELECT budget_year, status FROM erp.budget WHERE {_S} AND id=:id"),
        {**_s(scoped), "id": budget_id},
    ).first()
    if found is None:
        raise not_found()
    return found


def _draft_only(status: str) -> None:
    if status != "draft":
        raise _locked(
            "확정한 예산은 고치지 않습니다. 수정 예산은 새 버전으로 만드세요.",
            "NOT_DRAFT",
        )


def create_budget(context, year: str, key: str):
    """새 버전. 직전 확정본이 있으면 명세를 복사한다 — 12달을 다시 적게 하지 않는다."""

    def run(connection, scoped):
        version = (
            connection.execute(
                text(
                    f"SELECT max(version) FROM erp.budget WHERE {_S} AND budget_year=:y"
                ),
                {**_s(scoped), "y": year},
            ).scalar_one_or_none()
            or 0
        ) + 1
        budget_id = connection.execute(
            text(
                "INSERT INTO erp.budget (workspace_id, generation_id, budget_year, "
                "version, status) VALUES (:w, :g, :y, :version, 'draft') RETURNING id"
            ),
            {**_s(scoped), "y": year, "version": version},
        ).scalar_one()
        copied = connection.execute(
            text(
                "INSERT INTO erp.budget_line (workspace_id, generation_id, budget_id, "
                "budget_month, department_id, account_id, amount, currency) "
                "SELECT :w, :g, :new, l.budget_month, l.department_id, l.account_id, "
                "       l.amount, l.currency "
                "FROM erp.budget_line l JOIN erp.budget b ON b.workspace_id=l.workspace_id "
                " AND b.generation_id=l.generation_id AND b.id=l.budget_id "
                "WHERE l.workspace_id=:w AND l.generation_id=:g AND b.budget_year=:y "
                "  AND b.status='confirmed'"
            ),
            {**_s(scoped), "new": budget_id, "y": year},
        ).rowcount
        return (
            {"id": budget_id, "budgetYear": year, "version": version, "copied": copied},
            "budget",
            budget_id,
        )

    return _action(context, "erp.budget.create", key, {"year": year}, run, 201)


def replace_lines(context, budget_id: int, lines: list[dict[str, Any]], key: str):
    """명세를 통째로 바꾼다. 부서·계정·월이 겹치면 저장하지 않고 어느 줄인지 말한다."""

    def run(connection, scoped):
        state = _state(connection, scoped, budget_id)
        _draft_only(state.status)
        if len(lines) > MAX_LINES:
            raise _locked(
                f"예산 명세는 {MAX_LINES}줄까지 넣을 수 있습니다.", "TOO_MANY_LINES"
            )
        seen: set[tuple[str, int, int]] = set()
        for index, line in enumerate(lines, 1):
            point = (line["budget_month"], line["department_id"], line["account_id"])
            if point in seen:
                raise invalid(
                    "lines", f"{index}번째 줄의 부서·계정·월이 앞 줄과 겹칩니다."
                )
            seen.add(point)
            if Decimal(line["amount"]) < 0:
                raise invalid("lines", f"{index}번째 줄의 금액이 음수입니다.")
            if not line["budget_month"].startswith(state.budget_year):
                raise invalid("lines", f"{index}번째 줄이 예산 연도의 달이 아닙니다.")
            for field, table in (
                ("department_id", "department"),
                ("account_id", "account"),
            ):
                if not connection.execute(
                    text(f"SELECT 1 FROM erp.{table} WHERE {_S} AND id=:id"),
                    {**_s(scoped), "id": line[field]},
                ).first():
                    raise invalid(
                        "lines", f"{index}번째 줄은 현재 공간의 대상이 아닙니다."
                    )
        connection.execute(
            text(f"DELETE FROM erp.budget_line WHERE {_S} AND budget_id=:id"),
            {**_s(scoped), "id": budget_id},
        )
        for line in lines:
            connection.execute(
                text(
                    "INSERT INTO erp.budget_line (workspace_id, generation_id, "
                    "budget_id, budget_month, department_id, account_id, amount) "
                    "VALUES (:w, :g, :budget, :budget_month, :department_id, "
                    ":account_id, :amount)"
                ),
                {**_s(scoped), "budget": budget_id, **line},
            )
        return {"id": budget_id, "lineCount": len(lines)}, "budget", budget_id

    return _action(
        context, "erp.budget.lines", key, {"id": budget_id, "lines": lines}, run
    )


def confirm_budget(context, budget_id: int, key: str):
    def run(connection, scoped):
        state = _state(connection, scoped, budget_id)
        _draft_only(state.status)
        if not connection.execute(
            text(f"SELECT 1 FROM erp.budget_line WHERE {_S} AND budget_id=:id"),
            {**_s(scoped), "id": budget_id},
        ).first():
            raise _locked("명세가 없는 예산은 확정할 수 없습니다.", "NO_LINES")
        connection.execute(
            text(
                f"UPDATE erp.budget SET status='superseded' WHERE {_S} "
                "AND budget_year=:y AND status='confirmed'"
            ),
            {**_s(scoped), "y": state.budget_year},
        )
        connection.execute(
            text(
                "UPDATE erp.budget SET status='confirmed', confirmed_at=clock_timestamp() "
                f"WHERE {_S} AND id=:id"
            ),
            {**_s(scoped), "id": budget_id},
        )
        return {"id": budget_id, "status": "confirmed"}, "budget", budget_id

    return _action(context, "erp.budget.confirm", key, {"id": budget_id}, run)


def delete_budget(context, budget_id: int, key: str):
    def run(connection, scoped):
        _draft_only(_state(connection, scoped, budget_id).status)
        for sql in (
            f"DELETE FROM erp.budget_line WHERE {_S} AND budget_id=:id",
            f"DELETE FROM erp.budget WHERE {_S} AND id=:id",
        ):
            connection.execute(text(sql), {**_s(scoped), "id": budget_id})
        return {"id": budget_id}, "budget", budget_id

    return _action(context, "erp.budget.delete", key, {"id": budget_id}, run)
