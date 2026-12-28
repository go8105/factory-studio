"""배차 — 대상·계획·상차 (DSN-23 F11~F14·F21·F22, 화면 R-02~R-04).

**TMS는 ERP·WMS를 바꾸지 않는다**(Q1). 배차 대상은 ERP 출하지시를 읽어 만들고, 거기서 가져오는
것은 번호·거래처 코드·수량뿐이다. 상차했다는 사실은 TMS가 적고, 출하 확정은 사람이 ERP에서 한다.

- **대상은 확정 출하지시(open)다.** 피킹 완료는 **배지**일 뿐 막지 않는다(D2) — 시드에 피킹
  지시가 없고, 현장도 피킹 전에 차를 잡는다. 피킹 전 배차는 화면이 경고만 한다.
- **적재 중량은 품목 단위 중량(MES) × 수량**이다. 단위 중량이 없는 품목은 **0이 아니라 '모름'**
  이라서, 한 줄이라도 모르면 그 방문은 `weightUnknown`이다(D1 — 부피 원천은 없다).
- **한 출하지시에 살아 있는 방문은 하나**다(부분 유니크 인덱스 c2256). 실패·취소한 방문은
  비켜 주므로 재배차할 수 있다.
"""

from __future__ import annotations

from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import Connection, text

from fs.common.auth import AuthContext
from fs.common.engine import action, read
from fs.common.master import present
from fs.common.scope import read_scope
from fs.erp import interface as erp
from fs.mes import interface as mes
from fs.tms.service import (
    _S,
    MODULE,
    _conflict,
    _invalid,
    _missing,
    _row,
    _scope,
)
from fs.wms import interface as wms

# 살아 있는 방문 — 실패·취소는 그 출하지시를 다시 배차할 수 있게 비켜 준다.
ALIVE = "s.status NOT IN ('FAILED', 'CANCELLED')"
# 이 운행이 실제로 다닌 방문. 실패도 간 것이고 실은 것이다 — 취소한 방문만 빠진다.
RAN = "s.status <> 'CANCELLED'"

_DISPATCH_SQL = f"""
SELECT d.id, d.dispatch_no, d.dispatch_on, d.direction, d.status,
       d.loaded_at, d.departed_at, d.completed_at, d.total_weight_kg,
       d.cancel_reason, v.vehicle_no, v.ownership, v.max_weight_kg,
       r.name driver_name, r.code driver_code,
       (SELECT count(*) FROM tms.dispatch_stop s
         WHERE s.workspace_id=d.workspace_id AND s.generation_id=d.generation_id
           AND s.dispatch_id=d.id AND {RAN}) stop_count,
       (SELECT count(*) FROM tms.dispatch_stop s
         WHERE s.workspace_id=d.workspace_id AND s.generation_id=d.generation_id
           AND s.dispatch_id=d.id AND s.status='PENDING') pending_count,
       (SELECT COALESCE(sum(s.weight_kg), 0) FROM tms.dispatch_stop s
         WHERE s.workspace_id=d.workspace_id AND s.generation_id=d.generation_id
           AND s.dispatch_id=d.id AND {RAN}) weight_kg
FROM tms.dispatch d
JOIN tms.vehicle v ON v.workspace_id=d.workspace_id
 AND v.generation_id=d.generation_id AND v.id=d.vehicle_id
JOIN tms.driver r ON r.workspace_id=d.workspace_id
 AND r.generation_id=d.generation_id AND r.id=d.driver_id
WHERE d.workspace_id=:w AND d.generation_id=:g
"""

_STOPS_SQL = """
SELECT s.seq, s.kind, s.shipment_order_no, s.po_no, s.inbound_notice_no,
       s.weight_kg, s.status, s.loaded_at, s.arrived_at, s.finished_at,
       s.receiver_name, s.fail_reason, s.note,
       p.code point_code, p.name point_name, p.address, p.unload_note,
       z.code zone_code, z.name zone_name
FROM tms.dispatch_stop s
JOIN tms.delivery_point p ON p.workspace_id=s.workspace_id
 AND p.generation_id=s.generation_id AND p.id=s.delivery_point_id
JOIN tms.zone z ON z.workspace_id=p.workspace_id
 AND z.generation_id=p.generation_id AND z.id=p.zone_id
WHERE s.workspace_id=:w AND s.generation_id=:g AND s.dispatch_id=:d
ORDER BY s.seq
"""


def _now() -> datetime:
    return datetime.now(UTC)


def _rate(weight: Any, limit: Any) -> str | None:
    """적재율(%). 실을 것이 0이면 0%가 아니라 **계산하지 않는다**(중량을 모르는 경우가 그렇다)."""
    total = Decimal(str(weight or 0))
    if total <= 0:
        return None
    return str(round(total / Decimal(str(limit)) * 100, 1))


def _weight_of(
    lines: list[dict[str, Any]], weights: dict[str, Any]
) -> tuple[Decimal, bool]:
    """줄의 (중량 합, 모르는 줄이 있는가). 모르는 줄은 0으로 세고 그 사실을 함께 돌려준다."""
    total = Decimal(0)
    unknown = False
    for line in lines:
        unit = weights.get(line["itemCode"])
        if unit is None:
            unknown = True
            continue
        total += Decimal(str(line["qty"])) * Decimal(str(unit))
    # DB 칸과 같은 자릿수로 맞춘다 — 화면이 보는 값과 적어 두는 값이 달라지면 안 된다.
    return total.quantize(Decimal("0.1")), unknown


def _item_weights(connection: Connection, scoped: AuthContext) -> dict[str, Any]:
    """품목 코드 → 단위 중량(kg). MES가 꺼져 있으면 빈 표 — 전부 '모름'이 된다."""
    rows = mes.items(connection, scoped, None)
    if rows is None:
        return {}
    return {r["itemCode"]: r["unitWeightKg"] for r in rows if r["unitWeightKg"]}


def _taken(connection: Connection, scoped: AuthContext) -> dict[str, str]:
    """이미 살아 있는 방문이 잡고 있는 출하지시 번호 → 배차 번호."""
    rows = connection.execute(
        text(
            f"SELECT s.shipment_order_no, d.dispatch_no FROM tms.dispatch_stop s "
            f"JOIN tms.dispatch d ON d.workspace_id=s.workspace_id "
            f" AND d.generation_id=s.generation_id AND d.id=s.dispatch_id "
            f"WHERE s.workspace_id=:w AND s.generation_id=:g "
            f" AND s.shipment_order_no IS NOT NULL AND {ALIVE}"
        ),
        _scope(scoped),
    ).mappings()
    return {r["shipment_order_no"]: r["dispatch_no"] for r in rows}


def candidates(context: AuthContext) -> dict[str, Any]:
    """R-02 배차 대상. ERP가 꺼져 있으면 `sourceOff`가 'erp'다 — 빈 목록과 구분된다."""
    with read() as connection:
        scoped = read_scope(connection, context, MODULE)
        orders = erp.shipment_orders(connection, scoped)
        if orders is None:
            return {"sourceOff": "erp", "rows": []}
        weights = _item_weights(connection, scoped)
        picked = wms.picked_shipments(connection, scoped)
        picked_at = (
            None
            if picked is None
            else {p["shipmentOrderNo"]: p["pickedAt"] for p in picked}
        )
        taken = _taken(connection, scoped)
        points = connection.execute(
            text(
                f"SELECT partner_code, code, name FROM tms.delivery_point "
                f"WHERE {_S} AND is_active ORDER BY code"
            ),
            _scope(scoped),
        ).mappings()
        by_partner: dict[str, dict[str, str]] = {}
        for point in points:
            by_partner.setdefault(point["partner_code"], dict(point))
        rows = []
        for order in orders:
            if order["status"] != "open":
                continue
            weight, unknown = _weight_of(order["lines"], weights)
            suggested = by_partner.get(order["partnerCode"])
            rows.append(
                {
                    "shipmentOrderNo": order["shipmentOrderNo"],
                    "partnerCode": order["partnerCode"],
                    "partnerName": order["partnerName"],
                    "dueOn": order["dueOn"],
                    "lines": order["lines"],
                    "weightKg": str(weight),
                    "weightUnknown": unknown,
                    # 피킹을 아직 모르는 것(WMS 꺼짐)과 '안 됐다'는 다르다.
                    "pickedAt": None
                    if picked_at is None
                    else picked_at.get(order["shipmentOrderNo"]),
                    "pickingKnown": picked_at is not None,
                    "dispatchNo": taken.get(order["shipmentOrderNo"]),
                    "deliveryPointCode": None
                    if suggested is None
                    else suggested["code"],
                    "deliveryPointName": None
                    if suggested is None
                    else suggested["name"],
                }
            )
        return {"sourceOff": None, "rows": rows}


def _header(connection: Connection, scoped: AuthContext, no: str) -> dict[str, Any]:
    found = _row(connection, scoped, _DISPATCH_SQL + " AND d.dispatch_no=:no", no=no)
    if found is None:
        raise _missing("배차를 찾을 수 없습니다.")
    return found


def _present(row: dict[str, Any]) -> dict[str, Any]:
    data = present({k: v for k, v in row.items() if k != "id"})
    data["loadRate"] = _rate(row["weight_kg"], row["max_weight_kg"])
    return data


def dispatches(
    context: AuthContext,
    on: date | None = None,
    status: str | None = None,
    direction: str | None = None,
) -> list[dict[str, Any]]:
    """배차 목록. 운행일 내림차순, 같은 날은 배차 번호 순.

    방향을 주지 않으면 출하·조달을 다 준다 — R-08 운행 비용이 그렇게 읽는다.
    R-04는 출하만 본다(조달은 R-05가 가진다).
    """
    where = ""
    params: dict[str, Any] = {}
    if on is not None:
        where += " AND d.dispatch_on=:on"
        params["on"] = on
    if status is not None:
        where += " AND d.status=:status"
        params["status"] = status
    if direction is not None:
        where += " AND d.direction=:direction"
        params["direction"] = direction
    with read() as connection:
        scoped = read_scope(connection, context, MODULE)
        rows = connection.execute(
            text(_DISPATCH_SQL + where + " ORDER BY d.dispatch_on DESC, d.dispatch_no"),
            {**_scope(scoped), **params},
        ).mappings()
        return [_present(dict(r)) for r in rows]


def detail(context: AuthContext, no: str) -> dict[str, Any]:
    with read() as connection:
        scoped = read_scope(connection, context, MODULE)
        head = _header(connection, scoped, no)
        stops = connection.execute(
            text(_STOPS_SQL), {**_scope(scoped), "d": head["id"]}
        ).mappings()
        data = _present(head)
        data["stops"] = [present(dict(s)) for s in stops]
        return data


def _next_no(connection: Connection, scoped: AuthContext, on: date) -> str:
    prefix = f"DP-{on:%Y%m%d}-"
    used = connection.execute(
        text(
            f"SELECT dispatch_no FROM tms.dispatch WHERE {_S} "
            "AND dispatch_no LIKE :prefix ORDER BY dispatch_no DESC LIMIT 1"
        ),
        {**_scope(scoped), "prefix": prefix + "%"},
    ).scalar_one_or_none()
    return f"{prefix}{(int(used[-3:]) + 1) if used else 1:03d}"


def _active(
    connection: Connection,
    scoped: AuthContext,
    table: str,
    row_id: int,
    field: str,
    what: str,
) -> dict[str, Any]:
    found = _row(
        connection,
        scoped,
        f"SELECT * FROM tms.{table} WHERE {_S} AND id=:id",
        id=row_id,
    )
    if found is None or not found["is_active"]:
        raise _invalid(field, f"현재 공간에서 쓰는 {what}을 고르세요.")
    return found


def plan(context: AuthContext, values: dict[str, Any], key: str) -> dict[str, Any]:
    """R-03 배차 계획 저장. 차량 1대의 하루 운행 1건과 그 방문들을 한 번에 만든다."""

    def run(connection: Connection, scoped: AuthContext):
        _active(
            connection, scoped, "vehicle", values["vehicle_id"], "vehicle_id", "차량"
        )
        _active(connection, scoped, "driver", values["driver_id"], "driver_id", "기사")
        orders = erp.shipment_orders(connection, scoped)
        if orders is None:
            raise _conflict(
                "ERP를 사용하지 않도록 설정했습니다. 출하지시를 읽을 수 없어 배차할 수 없습니다.",
                "SOURCE_MODULE_DISABLED",
            )
        by_no = {o["shipmentOrderNo"]: o for o in orders}
        weights = _item_weights(connection, scoped)
        taken = _taken(connection, scoped)
        seen: set[str] = set()
        prepared = []
        for index, stop in enumerate(values["stops"]):
            no = stop["shipment_order_no"]
            order = by_no.get(no)
            if order is None or order["status"] != "open":
                raise _invalid("stops", f"{no}은 배차할 수 있는 출하지시가 아닙니다.")
            if no in taken:
                raise _invalid(
                    "stops", f"{no}은 이미 {taken[no]} 배차에 들어 있습니다."
                )
            if no in seen:
                raise _invalid("stops", f"{no}이 두 번 들어 있습니다.")
            seen.add(no)
            point = _row(
                connection,
                scoped,
                f"SELECT * FROM tms.delivery_point WHERE {_S} AND code=:code",
                code=stop["delivery_point_code"],
            )
            if point is None or not point["is_active"]:
                raise _invalid("stops", f"{no}의 배송지를 고르세요.")
            weight, _unknown = _weight_of(order["lines"], weights)
            prepared.append((index + 1, point["id"], no, weight))
        dispatch_no = _next_no(connection, scoped, values["dispatch_on"])
        dispatch_id = connection.execute(
            text(
                "INSERT INTO tms.dispatch (workspace_id, generation_id, dispatch_no, "
                " dispatch_on, direction, vehicle_id, driver_id, status) "
                "VALUES (:w, :g, :no, :on, 'OUTBOUND', :vehicle, :driver, 'PLANNED') "
                "RETURNING id"
            ),
            {
                **_scope(scoped),
                "no": dispatch_no,
                "on": values["dispatch_on"],
                "vehicle": values["vehicle_id"],
                "driver": values["driver_id"],
            },
        ).scalar_one()
        for seq, point_id, no, weight in prepared:
            connection.execute(
                text(
                    "INSERT INTO tms.dispatch_stop (workspace_id, generation_id, "
                    " dispatch_id, seq, kind, delivery_point_id, shipment_order_no, "
                    " weight_kg) "
                    "VALUES (:w, :g, :d, :seq, 'DELIVERY', :point, :no, :weight)"
                ),
                {
                    **_scope(scoped),
                    "d": dispatch_id,
                    "seq": seq,
                    "point": point_id,
                    "no": no,
                    "weight": weight,
                },
            )
        head = _header(connection, scoped, dispatch_no)
        return _present(head), "dispatch", dispatch_id

    return action(MODULE, context, "tms.dispatch.plan", key, values, run, 201)


def load_stop(context: AuthContext, no: str, seq: int, key: str) -> dict[str, Any]:
    """방문 하나를 상차 완료로. **모든 방문이 실리면 배차가 LOADED**가 된다(ERP가 읽는 신호다)."""

    def run(connection: Connection, scoped: AuthContext):
        head = _header(connection, scoped, no)
        if head["status"] != "PLANNED":
            raise _conflict(
                "상차는 계획 상태의 배차에서만 합니다.", "DISPATCH_NOT_PLANNED"
            )
        stop = _row(
            connection,
            scoped,
            f"SELECT * FROM tms.dispatch_stop WHERE {_S} AND dispatch_id=:d AND seq=:seq",
            d=head["id"],
            seq=seq,
        )
        if stop is None:
            raise _missing("방문을 찾을 수 없습니다.")
        if stop["status"] != "PENDING":
            raise _conflict("이미 상차한 방문입니다.", "STOP_NOT_PENDING")
        now = _now()
        connection.execute(
            text(
                f"UPDATE tms.dispatch_stop SET status='LOADED', loaded_at=:at "
                f"WHERE {_S} AND id=:id"
            ),
            {**_scope(scoped), "id": stop["id"], "at": now},
        )
        left = connection.execute(
            text(
                f"SELECT count(*) FROM tms.dispatch_stop WHERE {_S} "
                "AND dispatch_id=:d AND status='PENDING'"
            ),
            {**_scope(scoped), "d": head["id"]},
        ).scalar_one()
        if not left:
            connection.execute(
                text(
                    f"UPDATE tms.dispatch SET status='LOADED', loaded_at=:at, "
                    f" total_weight_kg=(SELECT COALESCE(sum(s.weight_kg), 0) "
                    f"   FROM tms.dispatch_stop s WHERE s.workspace_id=:w "
                    f"    AND s.generation_id=:g AND s.dispatch_id=:d AND {ALIVE}) "
                    f"WHERE {_S} AND id=:d"
                ),
                {**_scope(scoped), "d": head["id"], "at": now},
            )
        return _present(_header(connection, scoped, no)), "dispatch", head["id"]

    return action(
        MODULE, context, "tms.dispatch.load", key, {"no": no, "seq": seq}, run
    )


def depart(context: AuthContext, no: str, key: str) -> dict[str, Any]:
    """출발. 상차가 끝난 배차만 떠난다 — 덜 실은 차를 보내면 방문 하나가 빈손이 된다."""

    def run(connection: Connection, scoped: AuthContext):
        head = _header(connection, scoped, no)
        if head["status"] != "LOADED":
            raise _conflict(
                "모든 방문을 상차해야 출발할 수 있습니다.", "DISPATCH_NOT_LOADED"
            )
        connection.execute(
            text(
                f"UPDATE tms.dispatch SET status='DEPARTED', departed_at=:at "
                f"WHERE {_S} AND id=:id"
            ),
            {**_scope(scoped), "id": head["id"], "at": _now()},
        )
        return _present(_header(connection, scoped, no)), "dispatch", head["id"]

    return action(MODULE, context, "tms.dispatch.depart", key, {"no": no}, run)


def cancel(context: AuthContext, no: str, reason: str, key: str) -> dict[str, Any]:
    """취소. 방문도 함께 취소해 **그 출하지시를 다시 배차할 수 있게** 비켜 준다."""

    def run(connection: Connection, scoped: AuthContext):
        head = _header(connection, scoped, no)
        if head["status"] not in ("PLANNED", "LOADED"):
            raise _conflict(
                "출발한 배차는 취소할 수 없습니다.", "DISPATCH_ALREADY_DEPARTED"
            )
        connection.execute(
            text(
                f"UPDATE tms.dispatch_stop SET status='CANCELLED' "
                f"WHERE {_S} AND dispatch_id=:d AND {ALIVE.replace('s.', '')}"
            ),
            {**_scope(scoped), "d": head["id"]},
        )
        connection.execute(
            text(
                f"UPDATE tms.dispatch SET status='CANCELLED', cancel_reason=:reason "
                f"WHERE {_S} AND id=:id"
            ),
            {**_scope(scoped), "id": head["id"], "reason": reason},
        )
        return _present(_header(connection, scoped, no)), "dispatch", head["id"]

    return action(
        MODULE, context, "tms.dispatch.cancel", key, {"no": no, "reason": reason}, run
    )
