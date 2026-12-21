"""E-43 고정자산·감가상각 (DSN-11 F85).

- 자산 등록·수정은 기준정보 틀을 그대로 쓴다(`fixed-assets`). 여기 있는 것은 **상각**뿐이다.
- 상각은 **자산·월당 한 건**이다. 같은 달을 두 번 돌려도 이미 있는 자산은 건너뛴다(DB UK가 받친다).
- **달 단위로만 센다.** 취득한 달은 며칠을 썼든 한 달치를 상각한다. 일할 계산은 하지 않는다 —
  하려면 취득일·처분일·월중 변경을 모두 날짜로 받아야 하고, 그 정확도를 쓸 곳이 아직 없다.
- 누계는 **취득가 − 잔존가**를 넘지 못한다. 마지막 달은 남은 금액만 상각하고 거기서 멈춘다.
- 처분한 자산은 **처분한 달까지** 상각한다. 그 다음 달부터는 대상이 아니다.
- 전표는 자동 분개를 탄다(E-18 DEPRECIATION 규칙). 규칙이 없거나 그 달이 마감됐으면
  상각 기록만 남고 전표는 E-31에 사유와 함께 남는다 — 업무를 회계가 막지 않는다.
"""

from __future__ import annotations

from decimal import ROUND_HALF_UP, Decimal
from typing import Any

from sqlalchemy import text

from fs.common.scope import read_scope
from fs.erp import posting
from fs.erp.sales import _S, MODULE, _action, _locked, _rows, _s
from fs.erp.service import _read

ZERO = Decimal(0)
WON = Decimal(1)
MONTHS = Decimal(12)

ASSET_SQL = """
SELECT f.id, f.asset_no, f.name, f.acquired_on, f.acquisition_cost, f.salvage_amount,
       f.useful_life_months, f.method, f.declining_rate, f.currency, f.status,
       f.disposed_on, f.department_id, d.name department_name,
       ea.account_code expense_account_code, aa.account_code accumulated_account_code,
       coalesce((SELECT sum(p.amount) FROM erp.depreciation p
         WHERE p.workspace_id=f.workspace_id AND p.generation_id=f.generation_id
           AND p.fixed_asset_id=f.id), 0) accumulated
FROM erp.fixed_asset f
LEFT JOIN erp.department d ON d.workspace_id=f.workspace_id
 AND d.generation_id=f.generation_id AND d.id=f.department_id
JOIN erp.account ea ON ea.workspace_id=f.workspace_id
 AND ea.generation_id=f.generation_id AND ea.id=f.expense_account_id
JOIN erp.account aa ON aa.workspace_id=f.workspace_id
 AND aa.generation_id=f.generation_id AND aa.id=f.accumulated_account_id
WHERE f.workspace_id=:w AND f.generation_id=:g
ORDER BY f.asset_no"""
# 전표는 source_kind·source_id로 잇는다(다른 ERP 문서와 같은 방식). depreciation.journal_entry_id는
# 쓰지 않는다 — 고리를 두 벌 두면 역분개한 뒤 한쪽이 옛 전표를 가리킨 채 남는다.
DEPRECIATION_SQL = """
SELECT p.id, p.fixed_asset_id, f.asset_no, f.name asset_name, f.method,
       p.depreciation_month, p.amount, p.currency, p.created_at,
       j.entry_no, j.status entry_status
FROM erp.depreciation p
JOIN erp.fixed_asset f ON f.workspace_id=p.workspace_id
 AND f.generation_id=p.generation_id AND f.id=p.fixed_asset_id
LEFT JOIN erp.journal_entry j ON j.workspace_id=p.workspace_id
 AND j.generation_id=p.generation_id AND j.source_kind='depreciation'
 AND j.source_id=p.id AND j.status <> 'reversed'
WHERE p.workspace_id=:w AND p.generation_id=:g"""


def _month_index(acquired: str, month: str) -> int:
    """취득한 달을 1로 세는 경과 월수. 0 이하면 아직 쓰지 않은 자산이다."""
    a_year, a_month = int(acquired[:4]), int(acquired[5:7])
    year, part = int(month[:4]), int(month[5:7])
    return (year - a_year) * 12 + (part - a_month) + 1


def monthly_amount(asset: Any, month: str, accumulated: Decimal) -> Decimal:
    """그 달 상각액. 대상이 아니면 0이다."""
    index = _month_index(str(asset.acquired_on), month)
    if index < 1 or index > asset.useful_life_months:
        return ZERO
    if asset.disposed_on is not None and str(asset.disposed_on)[:7] < month:
        return ZERO
    cost = Decimal(str(asset.acquisition_cost))
    depreciable = cost - Decimal(str(asset.salvage_amount))
    left = depreciable - accumulated
    if left <= 0:
        return ZERO
    if asset.method == "STRAIGHT":
        amount = (depreciable / asset.useful_life_months).quantize(WON, ROUND_HALF_UP)
    else:
        # 정률은 **장부가**에 곱한다. 해마다 줄어드는 것이 정률법의 전부다.
        amount = (
            (cost - accumulated) * Decimal(str(asset.declining_rate)) / MONTHS
        ).quantize(WON, ROUND_HALF_UP)
    return min(amount, left)  # 마지막 달은 남은 금액까지만. 잔존가를 깎지 않는다.


def list_assets(context) -> list[dict[str, Any]]:
    with _read() as connection:
        scoped = read_scope(connection, context, MODULE)
        rows = _rows(connection, ASSET_SQL, _s(scoped))
    for row in rows:
        row["bookValue"] = str(
            Decimal(row["acquisitionCost"]) - Decimal(row["accumulated"])
        )
    return rows


def list_depreciations(context, month: str | None = None) -> list[dict[str, Any]]:
    where = " AND p.depreciation_month=:m" if month else ""
    with _read() as connection:
        scoped = read_scope(connection, context, MODULE)
        return _rows(
            connection,
            DEPRECIATION_SQL
            + where
            + " ORDER BY p.depreciation_month DESC, f.asset_no",
            {**_s(scoped), "m": month} if month else _s(scoped),
        )


def run_month(context, month: str, key: str):
    """F85. 그 달 상각을 모든 자산에 대해 한 번 돌린다. 이미 있는 자산은 건너뛴다."""

    def run(connection, scoped):
        assets = connection.execute(
            text(
                "SELECT f.id, f.asset_no, f.acquired_on, f.acquisition_cost, "
                "f.salvage_amount, f.useful_life_months, f.method, f.declining_rate, "
                "f.status, f.disposed_on, "
                "coalesce((SELECT sum(p.amount) FROM erp.depreciation p "
                "  WHERE p.workspace_id=f.workspace_id AND p.generation_id=f.generation_id "
                f"   AND p.fixed_asset_id=f.id AND p.depreciation_month < :m), 0) accumulated, "
                "EXISTS (SELECT 1 FROM erp.depreciation p "
                "  WHERE p.workspace_id=f.workspace_id AND p.generation_id=f.generation_id "
                "   AND p.fixed_asset_id=f.id AND p.depreciation_month = :m) done "
                f"FROM erp.fixed_asset f WHERE {_S} ORDER BY f.asset_no"
            ),
            {**_s(scoped), "m": month},
        ).all()
        made, skipped, total = 0, 0, ZERO
        for asset in assets:
            if asset.done:
                skipped += 1
                continue
            amount = monthly_amount(asset, month, Decimal(str(asset.accumulated)))
            if amount <= 0:
                continue
            row_id = connection.execute(
                text(
                    "INSERT INTO erp.depreciation (workspace_id, generation_id, "
                    "fixed_asset_id, depreciation_month, amount) "
                    "VALUES (:w, :g, :asset, :m, :amount) RETURNING id"
                ),
                {**_s(scoped), "asset": asset.id, "m": month, "amount": amount},
            ).scalar_one()
            posting.post(connection, scoped, posting.DEPRECIATION, row_id)
            made += 1
            total += amount
        if made == 0 and skipped == 0:
            raise _locked(
                f"{month}에 상각할 자산이 없습니다. 취득한 달부터 내용연수까지만 상각합니다.",
                "NOTHING_TO_RUN",
            )
        return (
            {
                "month": month,
                "created": made,
                "skipped": skipped,
                "amount": str(total),
            },
            "depreciation",
            0,
        )

    return _action(context, "erp.depreciation.run", key, {"month": month}, run, 201)
