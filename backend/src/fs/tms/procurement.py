"""조달 운송 — INBOUND 배차 (DSN-23 F41·Q6, 화면 R-05).

공급처에서 싣고 **공장으로 들어오는** 운행이다. 출하와 반대 방향이지만 쓰는 표는 같다
(`tms.dispatch`의 `direction='INBOUND'`, 방문은 `kind='PICKUP'`).

- **방문지는 공급처 상차지**다. 배송지 표(`tms.delivery_point`)를 함께 쓴다 — 납품처든
  공급처든 "차가 서는 곳"이라는 점은 같다.
- **방문은 ERP 발주 번호나 WMS 입고 예정 번호를 쥔다**(CHECK c2254: 둘 중 하나는 있어야 한다).
  입고 예정 번호가 있어야 WMS가 그 줄의 차량·도착을 채울 수 있다.
- **공장 도착 = 운행 완료**다. 방문(상차)은 공급처에서 일어나므로, 차가 게이트에 들어온 때는
  그 운행이 끝난 때다. 그 시각을 `interface.inbound_arrivals()`가 WMS에 내준다.
"""

from __future__ import annotations

from typing import Any

from sqlalchemy import Connection, text

from fs.common.auth import AuthContext
from fs.common.engine import action, read
from fs.common.scope import read_scope
from fs.erp import interface as erp
from fs.tms import cost
from fs.tms.dispatch import _DISPATCH_SQL, _active, _header, _next_no, _now, _present
from fs.tms.service import _S, MODULE, _conflict, _invalid, _row, _scope
from fs.wms import interface as wms


def _taken(connection: Connection, scoped: AuthContext) -> dict[str, str]:
    """이미 조달 배차가 잡고 있는 발주·입고 예정 번호 → 배차 번호."""
    rows = connection.execute(
        text(
            "SELECT s.po_no, s.inbound_notice_no, d.dispatch_no "
            "FROM tms.dispatch_stop s "
            "JOIN tms.dispatch d ON d.workspace_id=s.workspace_id "
            " AND d.generation_id=s.generation_id AND d.id=s.dispatch_id "
            "WHERE s.workspace_id=:w AND s.generation_id=:g AND s.kind='PICKUP' "
            " AND s.status <> 'CANCELLED'"
        ),
        _scope(scoped),
    ).mappings()
    taken: dict[str, str] = {}
    for r in rows:
        for key in (r["po_no"], r["inbound_notice_no"]):
            if key:
                taken[key] = r["dispatch_no"]
    return taken


def candidates(context: AuthContext) -> dict[str, Any]:
    """R-05 조달 대상 — 확정 발주와 아직 도착하지 않은 입고 예정.

    ERP가 꺼져 있으면 발주가 비고, WMS가 꺼져 있으면 입고 예정이 **빈 목록이 아니라 '모름'**
    이다. 둘은 서로를 가리지 않는다 — 발주만 쥐고도 차는 보낼 수 있다.
    """
    with read() as connection:
        scoped = read_scope(connection, context, MODULE)
        orders = erp.purchase_orders(connection, scoped)
        notices = wms.inbound_notices(connection, scoped)
        taken = _taken(connection, scoped)
        points = connection.execute(
            text(
                f"SELECT partner_code, code, name FROM tms.delivery_point "
                f"WHERE {_S} AND is_active ORDER BY code"
            ),
            _scope(scoped),
        ).mappings()
        by_partner: dict[str, dict[str, Any]] = {}
        for point in points:
            by_partner.setdefault(point["partner_code"], dict(point))
        return {
            "sourceOff": None if orders is not None else "erp",
            "noticesKnown": notices is not None,
            "orders": [
                {
                    "poNo": o["poNo"],
                    "partnerCode": o["partnerCode"],
                    "partnerName": o["partnerName"],
                    "dueOn": o["dueOn"],
                    "lines": o["lines"],
                    "dispatchNo": taken.get(o["poNo"]),
                    "pickupPointCode": (by_partner.get(o["partnerCode"]) or {}).get(
                        "code"
                    ),
                    "pickupPointName": (by_partner.get(o["partnerCode"]) or {}).get(
                        "name"
                    ),
                }
                for o in (orders or [])
            ],
            "notices": [
                {
                    "noticeNo": n["noticeNo"],
                    "expectedOn": n["expectedOn"],
                    "partnerRef": n["partnerRef"],
                    "vehicleNo": n["vehicleNo"],
                    "lines": n["lines"],
                    "dispatchNo": taken.get(n["noticeNo"]),
                }
                for n in (notices or [])
            ],
        }


def dispatches(context: AuthContext) -> list[dict[str, Any]]:
    """R-05 조달 배차 목록. 출하(OUTBOUND)는 R-04가 보여 준다."""
    with read() as connection:
        scoped = read_scope(connection, context, MODULE)
        rows = connection.execute(
            text(
                _DISPATCH_SQL + " AND d.direction='INBOUND'"
                " ORDER BY d.dispatch_on DESC, d.dispatch_no"
            ),
            _scope(scoped),
        ).mappings()
        return [_present(dict(r)) for r in rows]


def plan(context: AuthContext, values: dict[str, Any], key: str) -> dict[str, Any]:
    """R-05 조달 배차 저장. 방문마다 상차지와 발주·입고 예정 번호를 쥔다."""

    def run(connection: Connection, scoped: AuthContext):
        _active(
            connection, scoped, "vehicle", values["vehicle_id"], "vehicle_id", "차량"
        )
        _active(connection, scoped, "driver", values["driver_id"], "driver_id", "기사")
        taken = _taken(connection, scoped)
        seen: set[str] = set()
        prepared = []
        for index, stop in enumerate(values["stops"]):
            po_no = stop.get("po_no") or None
            notice_no = stop.get("inbound_notice_no") or None
            if not po_no and not notice_no:
                raise _invalid(
                    "stops", "방문마다 발주 번호나 입고 예정 번호가 있어야 합니다."
                )
            for no in (po_no, notice_no):
                if no is None:
                    continue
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
                code=stop["pickup_point_code"],
            )
            if point is None or not point["is_active"]:
                raise _invalid("stops", "현재 공간에서 쓰는 상차지를 고르세요.")
            prepared.append((index + 1, point["id"], po_no, notice_no))
        dispatch_no = _next_no(connection, scoped, values["dispatch_on"])
        dispatch_id = connection.execute(
            text(
                "INSERT INTO tms.dispatch (workspace_id, generation_id, dispatch_no, "
                " dispatch_on, direction, vehicle_id, driver_id, status) "
                "VALUES (:w, :g, :no, :on, 'INBOUND', :vehicle, :driver, 'PLANNED') "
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
        for seq, point_id, po_no, notice_no in prepared:
            connection.execute(
                text(
                    "INSERT INTO tms.dispatch_stop (workspace_id, generation_id, "
                    " dispatch_id, seq, kind, delivery_point_id, po_no, "
                    " inbound_notice_no, weight_kg) "
                    "VALUES (:w, :g, :d, :seq, 'PICKUP', :point, :po, :notice, 0)"
                ),
                {
                    **_scope(scoped),
                    "d": dispatch_id,
                    "seq": seq,
                    "point": point_id,
                    "po": po_no,
                    "notice": notice_no,
                },
            )
        head = _header(connection, scoped, dispatch_no)
        return _present(head), "dispatch", dispatch_id

    return action(MODULE, context, "tms.inbound.plan", key, values, run, 201)


def arrive_at_plant(context: AuthContext, no: str, key: str) -> dict[str, Any]:
    """공장 게이트 도착 = **운행 완료**. 이 시각을 WMS가 입고 예정의 도착으로 읽는다(Q6).

    조달 운행에만 있다. 출하는 마지막 방문을 끝내면 저절로 완료된다(1e).
    """

    def run(connection: Connection, scoped: AuthContext):
        head = _header(connection, scoped, no)
        if head["direction"] != "INBOUND":
            raise _conflict(
                "출하 운행은 마지막 배송을 끝내면 저절로 완료됩니다.",
                "DISPATCH_NOT_INBOUND",
            )
        if head["status"] != "DEPARTED":
            raise _conflict("출발한 배차만 공장에 도착합니다.", "DISPATCH_NOT_DEPARTED")
        connection.execute(
            text(
                f"UPDATE tms.dispatch SET status='COMPLETED', completed_at=:at "
                f"WHERE {_S} AND id=:id"
            ),
            {**_scope(scoped), "id": head["id"], "at": _now()},
        )
        cost.make_freight(connection, scoped, head["id"])
        return _present(_header(connection, scoped, no)), "dispatch", head["id"]

    return action(MODULE, context, "tms.inbound.arrive", key, {"no": no}, run)
