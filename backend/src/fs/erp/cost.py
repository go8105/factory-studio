"""E-27 원가 계산 · E-28 이익 분석 (DSN-11 F35·F36·F37, Q5).

원가는 **한 달치를 통째로 계산해 스냅샷으로 남긴다.** 조회 계산인 장부(1f)와 다른 이유는,
원가가 바깥 솔루션(WMS 수불·MES 생산)을 읽어서 나오기 때문이다. 그 바깥 값은 나중에 바뀐다 —
나중에 다시 세면 이미 확정한 매출원가 전표와 어긋난다. 그래서 읽은 값을 그대로 박아 둔다.

계산 순서는 뒤집을 수 없다. 재료가 제품이 되는 순서 그대로다.
1. **수불**은 WMS가 준다(`stock_moves`). 수량만이다 — 금액은 ERP의 매입 금액이라 WMS가 모른다.
2. **원재료 단가** = (기초금액 + 매입금액) ÷ (기초수량 + 입고수량). 월 이동평균이다.
   기초금액은 **직전 확정 원가의 기말금액**이고, 없으면 품목 표준원가로 시작한다.
3. **재료비** = 그 달 원재료·반제품 출고금액. **노무비·경비**는 그 달 MFG_COST 계정의 확정 전표 합계다.
4. **배부**: 셋을 MES **완제품 입고 수량** 비율로 제품에 나눈다. 제품 단위원가 = 배부 합계 ÷ 생산 수량.
5. **제품 단가**도 같은 이동평균이다 — 입고금액 자리에 4번의 배부 합계가 들어간다.
6. **매출원가** = 제품 출고금액. 확정할 때 COGS 전표가 따라온다(E-18 규칙).

**재료비도 생산 수량 비율로 나눈다.** MES가 제품 단위 투입을 주지 않아서다(공정 단위로만 준다).
품목마다 재료 투입이 크게 다르면 이 배부는 틀린다 — 화면과 도움말에 그렇게 적었다.

확정한 원가는 고치지 않는다. 다시 계산하면 **새 버전**이 되고 이전 확정본은 superseded다.
"""

from __future__ import annotations

from datetime import date
from decimal import ROUND_HALF_UP, Decimal
from typing import Any

from sqlalchemy import text

from fs.common.scope import read_scope
from fs.erp import posting
from fs.erp.sales import _S, MODULE, _action, _locked, _rows, _s
from fs.erp.service import _read, not_found
from fs.mes import interface as mes
from fs.wms import interface as wms

ZERO = Decimal(0)
WON = Decimal(1)
UNIT = Decimal("0.0001")
RATE = Decimal("0.01")
# 재고 자산이 되는 품목만 센다. 무형·용역은 수불이 없다.
STOCK_TYPES = ("raw", "semi_finished", "finished", "merchandise")
MATERIAL_TYPES = ("raw", "semi_finished")
PRODUCT_TYPES = ("finished",)
# 제조원가 계정은 분류로 가른다. 계정 코드는 공간마다 더 늘 수 있다.
LABOR_CODES = ("LABOR_COST",)

RUN_SQL = f"""
SELECT r.id, r.cost_month, r.version, r.status, r.labor_cost, r.overhead_cost,
       r.currency, r.confirmed_at, r.created_at,
       (SELECT coalesce(sum(c.out_amount), 0) FROM erp.cost_item_result c
         WHERE c.workspace_id=r.workspace_id AND c.generation_id=r.generation_id
           AND c.cost_run_id=r.id) out_amount,
       (SELECT count(*) FROM erp.cost_allocation a
         WHERE a.workspace_id=r.workspace_id AND a.generation_id=r.generation_id
           AND a.cost_run_id=r.id) allocation_count,
       -- 배부한 원가 가운데 재고에 담지 못한 몫. MES가 만들었다는 수량과 WMS가 받았다는
       -- 수량이 다를 때 생긴다. 0이 아니면 화면이 그대로 말한다.
       (SELECT round(coalesce(sum(a.material_cost + a.labor_cost + a.overhead_cost
                           - a.unit_cost * coalesce(c.in_qty, 0)), 0), 2)
          FROM erp.cost_allocation a
          LEFT JOIN erp.cost_item_result c ON c.workspace_id=a.workspace_id
           AND c.generation_id=a.generation_id AND c.cost_run_id=a.cost_run_id
           AND c.item_id=a.item_id
         WHERE a.workspace_id=r.workspace_id AND a.generation_id=r.generation_id
           AND a.cost_run_id=r.id) wip_amount
FROM erp.cost_run r
WHERE {_S}"""
RESULT_SQL = """
SELECT c.id, c.item_id, i.item_code, i.name item_name, i.item_type, i.base_unit,
       c.opening_qty, c.opening_amount, c.in_qty, c.in_amount,
       c.out_qty, c.out_amount, c.unit_cost,
       c.opening_qty + c.in_qty - c.out_qty closing_qty,
       c.opening_amount + c.in_amount - c.out_amount closing_amount
FROM erp.cost_item_result c
JOIN erp.item i ON i.workspace_id=c.workspace_id AND i.generation_id=c.generation_id
 AND i.id=c.item_id
WHERE c.workspace_id=:w AND c.generation_id=:g AND c.cost_run_id=:run
ORDER BY i.item_type, i.item_code"""
ALLOCATION_SQL = """
SELECT a.id, a.item_id, i.item_code, i.name item_name, i.base_unit,
       a.produced_qty, a.material_cost, a.labor_cost, a.overhead_cost, a.unit_cost,
       a.material_cost + a.labor_cost + a.overhead_cost total_cost
FROM erp.cost_allocation a
JOIN erp.item i ON i.workspace_id=a.workspace_id AND i.generation_id=a.generation_id
 AND i.id=a.item_id
WHERE a.workspace_id=:w AND a.generation_id=:g AND a.cost_run_id=:run
ORDER BY i.item_code"""
# 그 달 제조원가 계정의 확정 전표 차변 순액. 역분개된 전표도 짝으로 남아 서로 지운다(1f와 같은 규칙).
MFG_SQL = """
SELECT a.account_code,
       sum(CASE WHEN l.side='DEBIT' THEN l.amount ELSE -l.amount END) amount
FROM erp.journal_line l
JOIN erp.journal_entry j ON j.workspace_id=l.workspace_id
 AND j.generation_id=l.generation_id AND j.id=l.journal_entry_id
 AND j.status IN ('confirmed', 'reversed')
JOIN erp.account a ON a.workspace_id=l.workspace_id
 AND a.generation_id=l.generation_id AND a.id=l.account_id
WHERE l.workspace_id=:w AND l.generation_id=:g AND a.account_class='MFG_COST'
  AND to_char(j.entry_date, 'YYYY-MM')=:month
GROUP BY a.account_code"""
# 그 달 확정 매입(−구매반품)의 품목별 공급가액. 외주는 제조경비라 재고 금액이 아니다.
PURCHASE_SQL = """
SELECT l.item_id, sum(l.supply_amount) amount
FROM erp.purchase_invoice p
JOIN erp.purchase_invoice_line l ON l.workspace_id=p.workspace_id
 AND l.generation_id=p.generation_id AND l.purchase_invoice_id=p.id
WHERE p.workspace_id=:w AND p.generation_id=:g AND p.status='confirmed'
  AND p.invoice_kind <> 'SUBCONTRACT'
  AND to_char(p.invoice_date, 'YYYY-MM')=:month
GROUP BY l.item_id"""
RETURN_SQL = """
SELECT l.item_id, sum(l.supply_amount) amount
FROM erp.purchase_return t
JOIN erp.purchase_return_line l ON l.workspace_id=t.workspace_id
 AND l.generation_id=t.generation_id AND l.purchase_return_id=t.id
WHERE t.workspace_id=:w AND t.generation_id=:g AND t.status='confirmed'
  AND to_char(t.returned_on, 'YYYY-MM')=:month
GROUP BY l.item_id"""
ITEM_SQL = """
SELECT i.id, i.item_code, i.name, i.item_type, i.base_unit, i.standard_cost
FROM erp.item i WHERE i.workspace_id=:w AND i.generation_id=:g AND i.item_type = ANY(:types)"""
# 직전 확정 원가의 기말금액. 같은 품목의 출발점이다.
PRIOR_SQL = """
SELECT c.item_id,
       c.opening_amount + c.in_amount - c.out_amount closing_amount,
       c.opening_qty + c.in_qty - c.out_qty closing_qty
FROM erp.cost_item_result c
JOIN erp.cost_run r ON r.workspace_id=c.workspace_id
 AND r.generation_id=c.generation_id AND r.id=c.cost_run_id
WHERE c.workspace_id=:w AND c.generation_id=:g AND r.status='confirmed'
  AND r.cost_month = :prior"""
# E-28 이익 분석. 매출원가 단가는 **그 달 확정 원가**에서 온다 — 없으면 0이 아니라 '모름'이다.
PROFIT_SQL = """
WITH priced AS (
  SELECT c.item_id, r.cost_month, c.unit_cost
  FROM erp.cost_item_result c
  JOIN erp.cost_run r ON r.workspace_id=c.workspace_id
   AND r.generation_id=c.generation_id AND r.id=c.cost_run_id
  WHERE c.workspace_id=:w AND c.generation_id=:g AND r.status='confirmed'
)
SELECT p.partner_code, p.partner_name, i.item_code, i.name item_name,
       sum(l.shipped_qty) shipped_qty,
       -- 원화는 원 단위다. 단가에 소수가 있어도 금액은 떨어뜨린다.
       round(sum(l.shipped_qty * ol.unit_price)) supply_amount,
       round(sum(l.shipped_qty * coalesce(pc.unit_cost, 0))) cost_amount,
       sum(CASE WHEN pc.unit_cost IS NULL THEN l.shipped_qty ELSE 0 END) qty_without_cost
FROM erp.sales_record r
JOIN erp.partner p ON p.workspace_id=r.workspace_id AND p.generation_id=r.generation_id
 AND p.id=r.partner_id
JOIN erp.shipment sh ON sh.workspace_id=r.workspace_id
 AND sh.generation_id=r.generation_id AND sh.id=r.shipment_id
JOIN erp.shipment_line l ON l.workspace_id=sh.workspace_id
 AND l.generation_id=sh.generation_id AND l.shipment_id=sh.id
JOIN erp.shipment_order_line sol ON sol.workspace_id=l.workspace_id
 AND sol.generation_id=l.generation_id AND sol.id=l.shipment_order_line_id
JOIN erp.sales_order_line ol ON ol.workspace_id=sol.workspace_id
 AND ol.generation_id=sol.generation_id AND ol.id=sol.sales_order_line_id
JOIN erp.item i ON i.workspace_id=l.workspace_id AND i.generation_id=l.generation_id
 AND i.id=l.item_id
LEFT JOIN priced pc ON pc.item_id=l.item_id
 AND pc.cost_month = to_char((r.recognized_at AT TIME ZONE 'Asia/Seoul')::date, 'YYYY-MM')
WHERE r.workspace_id=:w AND r.generation_id=:g AND r.cancelled_at IS NULL
  AND (r.recognized_at AT TIME ZONE 'Asia/Seoul')::date BETWEEN :date_from AND :date_to
GROUP BY p.partner_code, p.partner_name, i.item_code, i.name
ORDER BY p.partner_code, i.item_code"""


def _prior_month(month: str) -> str:
    year, part = int(month[:4]), int(month[5:])
    return f"{year - 1}-12" if part == 1 else f"{year}-{part - 1:02d}"


def _money(value: Decimal) -> Decimal:
    return value.quantize(WON, ROUND_HALF_UP)


def list_runs(context, year: str | None = None) -> list[dict[str, Any]]:
    where = " AND r.cost_month LIKE :like" if year else ""
    with _read() as connection:
        scoped = read_scope(connection, context, MODULE)
        return _rows(
            connection,
            RUN_SQL + where + " ORDER BY r.cost_month DESC, r.version DESC",
            {**_s(scoped), "like": f"{year}-%"} if year else _s(scoped),
        )


def get_run(context, run_id: int) -> dict[str, Any]:
    with _read() as connection:
        scoped = read_scope(connection, context, MODULE)
        found = _rows(
            connection, RUN_SQL + " AND r.id=:run", {**_s(scoped), "run": run_id}
        )
        if not found:
            raise not_found()
        params = {**_s(scoped), "run": run_id}
        run = found[0]
        run["items"] = _rows(connection, RESULT_SQL, params)
        run["allocations"] = _rows(connection, ALLOCATION_SQL, params)
    return run


def _moves(connection, scoped, month: str) -> dict[str, dict[str, Decimal]] | None:
    """WMS 수불. 꺼져 있으면 None — 수량을 모르는 채로 원가를 세지 않는다."""
    found = wms.stock_moves(connection, scoped, month)
    if found is None:
        return None
    return {
        row["itemCode"]: {
            "opening": Decimal(row["openingQty"]),
            "in": Decimal(row["inQty"]),
            "out": Decimal(row["outQty"]),
        }
        for row in found
    }


def _produced(connection, scoped, month: str) -> dict[str, Decimal]:
    """MES 완제품 입고 수량(품목별). 공정 실적을 더하면 한 LOT이 공정 수만큼 세어진다.

    꺼져 있거나 그 달 입고가 없으면 빈 dict다 — 배부할 바탕이 없다는 뜻이고, 0원으로 보지 않는다.
    """
    receipts = mes.finished_goods_receipts(connection, scoped)
    out: dict[str, Decimal] = {}
    for receipt in receipts or []:
        if receipt["receivedAt"][:7] != month:
            continue
        for line in receipt["lines"]:
            out[line["itemCode"]] = out.get(line["itemCode"], ZERO) + Decimal(
                line["qty"]
            )
    return out


def _sums(connection, scoped, sql: str, month: str) -> dict[int, Decimal]:
    return {
        row.item_id: Decimal(str(row.amount))
        for row in connection.execute(text(sql), {**_s(scoped), "month": month})
    }


def _unit(amount: Decimal, quantity: Decimal) -> Decimal:
    """단가는 금액 ÷ 수량. 수량이 0이면 0이다 — 나눌 것이 없지 그 품목이 공짜인 것이 아니다."""
    return ZERO if quantity <= 0 else (amount / quantity).quantize(UNIT, ROUND_HALF_UP)


def _share(total: Decimal, part: Decimal, whole: Decimal) -> Decimal:
    return ZERO if whole <= 0 else _money(total * part / whole)


def _calculate(connection, scoped, month: str) -> dict[str, Any]:
    """한 달 원가를 처음부터 끝까지 센다. 저장은 하지 않는다 — 부르는 쪽이 한다."""
    moves = _moves(connection, scoped, month)
    if moves is None:
        raise _locked(
            "WMS를 조회할 수 없습니다. 사용하지 않도록 설정했거나, 이 공간에서 아직 "
            "열지 않았습니다. 수량을 모르는 채로 원가를 세지 않습니다.",
            "WMS_OFF",
        )
    items = {
        row.id: row
        for row in connection.execute(
            text(ITEM_SQL), {**_s(scoped), "types": list(STOCK_TYPES)}
        )
    }
    prior = {
        row.item_id: (Decimal(str(row.closing_amount)), Decimal(str(row.closing_qty)))
        for row in connection.execute(
            text(PRIOR_SQL), {**_s(scoped), "prior": _prior_month(month)}
        )
    }
    bought = _sums(connection, scoped, PURCHASE_SQL, month)
    returned = _sums(connection, scoped, RETURN_SQL, month)
    produced = _produced(connection, scoped, month)

    def start(item) -> tuple[Decimal, Decimal]:
        """기초 수량·금액. 직전 확정 원가가 있으면 그것, 없으면 수불 수량 × 표준원가."""
        quantity = moves.get(item.item_code, {}).get("opening", ZERO)
        if item.id in prior:
            return prior[item.id][0], quantity
        standard = Decimal(str(item.standard_cost or 0))
        return _money(quantity * standard), quantity

    results: dict[int, dict[str, Decimal]] = {}
    for item in items.values():
        move = moves.get(item.item_code)
        opening_amount, opening_qty = start(item)
        results[item.id] = {
            "opening_qty": opening_qty,
            "opening_amount": opening_amount,
            "in_qty": move["in"] if move else ZERO,
            "in_amount": bought.get(item.id, ZERO) - returned.get(item.id, ZERO),
            "out_qty": move["out"] if move else ZERO,
        }

    def settle(item_id: int) -> None:
        row = results[item_id]
        row["unit_cost"] = _unit(
            row["opening_amount"] + row["in_amount"],
            row["opening_qty"] + row["in_qty"],
        )
        row["out_amount"] = _money(row["out_qty"] * row["unit_cost"])

    for item_id, item in items.items():
        if item.item_type in PRODUCT_TYPES:
            continue  # 제품 단가는 배부가 끝나야 나온다.
        settle(item_id)

    material = sum(
        (
            results[item_id]["out_amount"]
            for item_id, item in items.items()
            if item.item_type in MATERIAL_TYPES
        ),
        ZERO,
    )
    mfg = {
        row["accountCode"]: Decimal(row["amount"])
        for row in _rows(connection, MFG_SQL, {**_s(scoped), "month": month})
    }
    labor = sum((v for k, v in mfg.items() if k in LABOR_CODES), ZERO)
    overhead = sum((v for k, v in mfg.items() if k not in LABOR_CODES), ZERO)

    by_code = {item.item_code: item_id for item_id, item in items.items()}
    produced = {
        by_code[code]: quantity
        for code, quantity in produced.items()
        if code in by_code and quantity > 0
    }
    total_qty = sum(produced.values(), ZERO)
    allocations = []
    for item_id, quantity in sorted(
        produced.items(), key=lambda x: items[x[0]].item_code
    ):
        share = {
            key: _share(value, quantity, total_qty)
            for key, value in (
                ("material_cost", material),
                ("labor_cost", labor),
                ("overhead_cost", overhead),
            )
        }
        total = sum(share.values(), ZERO)
        allocations.append(
            {
                "item_id": item_id,
                "produced_qty": quantity,
                **share,
                "unit_cost": _unit(total, quantity),
            }
        )
        # 재고에 담는 금액은 **창고에 들어온 수량**만큼이다. MES가 만들었다고 한 수량과
        # WMS가 받았다고 한 수량이 다르면 그 차액은 아직 제품이 되지 못한 몫(재공)이고,
        # 그것까지 재고에 밀어 넣으면 들어온 수량의 단가가 부풀어 오른다. 차액은 화면이 말한다.
        if item_id in results:
            unit = allocations[-1]["unit_cost"]
            results[item_id]["in_amount"] += _money(unit * results[item_id]["in_qty"])

    for item_id, item in items.items():
        if item.item_type in PRODUCT_TYPES:
            settle(item_id)
    return {
        "labor_cost": labor,
        "overhead_cost": overhead,
        "material_cost": material,
        "results": results,
        "allocations": allocations,
    }


def create_run(context, month: str, key: str):
    """F35·F36. 그 달을 다시 센다. 확정본이 있어도 지우지 않고 **다음 버전**을 만든다."""

    def run(connection, scoped):
        version = (
            connection.execute(
                text(
                    f"SELECT max(version) FROM erp.cost_run WHERE {_S} AND cost_month=:m"
                ),
                {**_s(scoped), "m": month},
            ).scalar_one_or_none()
            or 0
        ) + 1
        computed = _calculate(connection, scoped, month)
        run_id = connection.execute(
            text(
                "INSERT INTO erp.cost_run (workspace_id, generation_id, cost_month, "
                "version, status, labor_cost, overhead_cost) VALUES (:w, :g, :m, "
                ":version, 'draft', :labor, :overhead) RETURNING id"
            ),
            {
                **_s(scoped),
                "m": month,
                "version": version,
                # 제조원가 계정이 대변으로 더 크면 음수가 된다. 제약이 0 이상이라 거기서 멈춘다.
                "labor": computed["labor_cost"],
                "overhead": computed["overhead_cost"],
            },
        ).scalar_one()
        for item_id, row in sorted(computed["results"].items()):
            if not any(row[k] for k in ("opening_qty", "in_qty", "out_qty")):
                continue  # 움직임도 기초도 없는 품목은 남기지 않는다.
            connection.execute(
                text(
                    "INSERT INTO erp.cost_item_result (workspace_id, generation_id, "
                    "cost_run_id, item_id, opening_qty, opening_amount, in_qty, "
                    "in_amount, out_qty, out_amount, unit_cost) VALUES (:w, :g, :run, "
                    ":item, :opening_qty, :opening_amount, :in_qty, :in_amount, "
                    ":out_qty, :out_amount, :unit_cost)"
                ),
                {**_s(scoped), "run": run_id, "item": item_id, **row},
            )
        for line in computed["allocations"]:
            connection.execute(
                text(
                    "INSERT INTO erp.cost_allocation (workspace_id, generation_id, "
                    "cost_run_id, item_id, produced_qty, material_cost, labor_cost, "
                    "overhead_cost, unit_cost) VALUES (:w, :g, :run, :item_id, "
                    ":produced_qty, :material_cost, :labor_cost, :overhead_cost, "
                    ":unit_cost)"
                ),
                {**_s(scoped), "run": run_id, **line},
            )
        return (
            {"id": run_id, "costMonth": month, "version": version},
            "cost_run",
            run_id,
        )

    return _action(context, "erp.cost_run.create", key, {"month": month}, run, 201)


def confirm_run(context, run_id: int, key: str):
    """확정하면 같은 달의 이전 확정본은 superseded가 되고 매출원가 전표가 따라온다."""

    def run(connection, scoped):
        found = connection.execute(
            text(f"SELECT cost_month, status FROM erp.cost_run WHERE {_S} AND id=:id"),
            {**_s(scoped), "id": run_id},
        ).first()
        if found is None:
            raise not_found()
        if found.status != "draft":
            raise _locked("작성 중인 원가만 확정할 수 있습니다.", "NOT_DRAFT")
        connection.execute(
            text(
                f"UPDATE erp.cost_run SET status='superseded' WHERE {_S} "
                "AND cost_month=:m AND status='confirmed'"
            ),
            {**_s(scoped), "m": found.cost_month},
        )
        connection.execute(
            text(
                f"UPDATE erp.cost_run SET status='confirmed', confirmed_at=clock_timestamp() "
                f"WHERE {_S} AND id=:id"
            ),
            {**_s(scoped), "id": run_id},
        )
        reason = posting.post(connection, scoped, posting.COGS, run_id)
        return (
            {"id": run_id, "status": "confirmed", "postingReason": reason},
            "cost_run",
            run_id,
        )

    return _action(context, "erp.cost_run.confirm", key, {"id": run_id}, run)


def delete_run(context, run_id: int, key: str):
    """작성 중인 원가만 지운다. 확정한 원가는 지우지 않는다 — 전표가 그것을 가리킨다."""

    def run(connection, scoped):
        status = connection.execute(
            text(f"SELECT status FROM erp.cost_run WHERE {_S} AND id=:id"),
            {**_s(scoped), "id": run_id},
        ).scalar_one_or_none()
        if status is None:
            raise not_found()
        if status != "draft":
            raise _locked("작성 중인 원가만 지울 수 있습니다.", "NOT_DRAFT")
        for table in ("cost_allocation", "cost_item_result", "cost_run"):
            column = "id" if table == "cost_run" else "cost_run_id"
            connection.execute(
                text(f"DELETE FROM erp.{table} WHERE {_S} AND {column}=:id"),
                {**_s(scoped), "id": run_id},
            )
        return {"id": run_id}, "cost_run", run_id

    return _action(context, "erp.cost_run.delete", key, {"id": run_id}, run)


def profit(context, date_from: date, date_to: date) -> dict[str, Any]:
    """F37 이익 분석. 매출 − 매출원가. **원가를 모르는 수량은 0으로 보지 않고 세어 알린다.**"""
    with _read() as connection:
        scoped = read_scope(connection, context, MODULE)
        rows = _rows(
            connection,
            PROFIT_SQL,
            {**_s(scoped), "date_from": date_from, "date_to": date_to},
        )
    for row in rows:
        row["profit"] = str(Decimal(row["supplyAmount"]) - Decimal(row["costAmount"]))
    sales = sum((Decimal(r["supplyAmount"]) for r in rows), ZERO)
    cost = sum((Decimal(r["costAmount"]) for r in rows), ZERO)
    unknown = sum((Decimal(r["qtyWithoutCost"]) for r in rows), ZERO)
    return {
        "from": date_from.isoformat(),
        "to": date_to.isoformat(),
        "rows": rows,
        "salesTotal": str(sales),
        "costTotal": str(cost),
        "profitTotal": str(sales - cost),
        "marginRate": None
        if sales <= 0
        else str(((sales - cost) * 100 / sales).quantize(RATE, ROUND_HALF_UP)),
        "qtyWithoutCost": str(unknown),
    }
