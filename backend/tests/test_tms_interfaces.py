"""TMS-1b: TMS가 소비·제공하는 교차 조회 함수 (DSN-23 §6).

TMS는 ERP 출하지시·WMS 피킹·MES 단위 중량을 읽어 배차하고, 상차·배송·조달 도착·정산을
내준다. **TMS는 ERP·WMS를 바꾸지 않는다**(Q1) — 여기서 보는 것은 그 계약이다.
꺼진 솔루션은 None이고, 어느 함수도 상대의 행을 건드리지 않는다(FS-013 §6).
"""

from datetime import UTC, date, datetime, timedelta

import pytest
from fs.common.auth import AuthContext
from fs.mes import interface as mes
from fs.tms import interface as tms
from fs.wms import interface as wms
from sqlalchemy import text

MONTH = "2026-12"
RUN_ON = date(2026, 12, 20)
# 운행일 한국 시간 낮. 정시 판정이 한국 날짜 기준이라 UTC로 적어도 같은 날이어야 한다.
NOON = datetime(2026, 12, 20, 3, 0, tzinfo=UTC)


@pytest.fixture
def scoped(guest_space):
    _, created, engine = guest_space
    context = AuthContext(
        actor_kind="GUEST",
        actor_key="test",
        workspace_id=created["workspaceId"],
        generation_id=created["generationId"],
        user_id=None,
        roles=("GUEST",),
        token=None,
    )
    return engine, context


def _scope(context):
    return {"w": context.workspace_id, "g": context.generation_id}


def _disable(connection, context, module: str) -> None:
    connection.execute(
        text(
            "UPDATE core.workspace_module SET enabled=false "
            "WHERE workspace_id=:w AND module_key=:m"
        ),
        {"w": context.workspace_id, "m": module},
    )


def _insert(connection, context, table: str, **values) -> int:
    columns = ", ".join(["workspace_id", "generation_id", *values])
    binds = ", ".join([":w", ":g", *(f":{k}" for k in values)])
    return connection.execute(
        text(f"INSERT INTO {table} ({columns}) VALUES ({binds}) RETURNING id"),
        {**_scope(context), **values},
    ).scalar_one()


def _fleet(connection, context) -> dict[str, int]:
    """차량·기사·권역·배송지·운송사 한 벌. TMS 시드는 1g에 생긴다 — 검사가 직접 깐다."""
    carrier = _insert(
        connection,
        context,
        "tms.carrier",
        code="CR-01",
        name="합성운수",
        erp_partner_code="P-TRANS",
    )
    zone = _insert(connection, context, "tms.zone", code="Z-01", name="수도권")
    return {
        "carrier": carrier,
        "zone": zone,
        "vehicle": _insert(
            connection,
            context,
            "tms.vehicle",
            vehicle_no="합성80가1234",
            ownership="HIRED",
            carrier_id=carrier,
            tonnage=5,
            max_weight_kg=5000,
            max_volume_m3=20,
        ),
        "driver": _insert(
            connection, context, "tms.driver", code="DR-01", name="기사 가"
        ),
        "point": _insert(
            connection,
            context,
            "tms.delivery_point",
            code="DP-01",
            partner_code="C-001",
            name="합성전자 1공장",
            address="합성시 1로 1",
            zone_id=zone,
        ),
    }


def _dispatch(connection, context, fleet, no, direction, status, **times) -> int:
    return _insert(
        connection,
        context,
        "tms.dispatch",
        dispatch_no=no,
        dispatch_on=RUN_ON,
        direction=direction,
        vehicle_id=fleet["vehicle"],
        driver_id=fleet["driver"],
        status=status,
        **times,
    )


def _stop(connection, context, dispatch, fleet, seq, kind, **values) -> int:
    return _insert(
        connection,
        context,
        "tms.dispatch_stop",
        dispatch_id=dispatch,
        seq=seq,
        kind=kind,
        delivery_point_id=fleet["point"],
        weight_kg=values.pop("weight_kg", 1000),
        **values,
    )


def test_a_tms_off_gives_none(scoped):
    """TMS를 끄면 다섯 함수 모두 None이다. 빈 목록('아직 없다')과 구분된다."""
    engine, context = scoped
    with engine.begin() as connection:
        assert tms.loaded_shipments(connection, context) == []
        assert tms.monthly_summary(connection, context, MONTH)["dispatchCount"] == 0
        _disable(connection, context, "tms")
        assert tms.enabled(connection, context) is False
        assert tms.loaded_shipments(connection, context) is None
        assert tms.deliveries(connection, context) is None
        assert tms.inbound_arrivals(connection, context) is None
        assert tms.carrier_settlements(connection, context, MONTH) is None
        assert tms.monthly_summary(connection, context, MONTH) is None


def test_b_loaded_shipments_waits_for_erp(scoped):
    """상차한 방문만 ERP에 보인다. 아직 안 실은 방문과 취소한 방문은 빠진다."""
    engine, context = scoped
    with engine.begin() as connection:
        fleet = _fleet(connection, context)
        dispatch = _dispatch(
            connection,
            context,
            fleet,
            "DP-20261220-001",
            "OUTBOUND",
            "LOADED",
            loaded_at=NOON,
        )
        _stop(
            connection,
            context,
            dispatch,
            fleet,
            1,
            "DELIVERY",
            shipment_order_no="SO-0001",
            status="LOADED",
            loaded_at=NOON,
        )
        _stop(
            connection,
            context,
            dispatch,
            fleet,
            2,
            "DELIVERY",
            shipment_order_no="SO-0002",
            status="PENDING",
        )
        _stop(
            connection,
            context,
            dispatch,
            fleet,
            3,
            "DELIVERY",
            shipment_order_no="SO-0003",
            status="CANCELLED",
            loaded_at=NOON,
        )
        rows = tms.loaded_shipments(connection, context)
        assert [r["shipmentOrderNo"] for r in rows] == ["SO-0001"]
        assert rows[0]["vehicleNo"] == "합성80가1234"
        assert rows[0]["dispatchNo"] == "DP-20261220-001"
        # since 뒤에 상차한 것만: 그 시각 이후가 없으면 빈 목록이다.
        assert tms.loaded_shipments(connection, context, since=NOON) == []
        before = NOON - timedelta(minutes=1)
        assert len(tms.loaded_shipments(connection, context, since=before)) == 1


def test_c_deliveries_tell_erp_what_happened(scoped):
    """끝난 배송만 준다. 인수·부분·실패와 그 사유가 그대로 넘어간다."""
    engine, context = scoped
    with engine.begin() as connection:
        fleet = _fleet(connection, context)
        dispatch = _dispatch(
            connection,
            context,
            fleet,
            "DP-20261220-001",
            "OUTBOUND",
            "COMPLETED",
            loaded_at=NOON,
            departed_at=NOON,
            completed_at=NOON + timedelta(hours=5),
        )
        _stop(
            connection,
            context,
            dispatch,
            fleet,
            1,
            "DELIVERY",
            shipment_order_no="SO-0001",
            status="DELIVERED",
            loaded_at=NOON,
            finished_at=NOON + timedelta(hours=2),
            receiver_name="받은이 가",
        )
        _stop(
            connection,
            context,
            dispatch,
            fleet,
            2,
            "DELIVERY",
            shipment_order_no="SO-0002",
            status="FAILED",
            loaded_at=NOON,
            finished_at=NOON + timedelta(hours=3),
            fail_reason="ABSENT",
            note="문 앞 부재",
        )
        _stop(
            connection,
            context,
            dispatch,
            fleet,
            3,
            "DELIVERY",
            shipment_order_no="SO-0003",
            status="ARRIVED",
            loaded_at=NOON,
            arrived_at=NOON + timedelta(hours=4),
        )
        rows = tms.deliveries(connection, context)
        assert [(r["shipmentOrderNo"], r["status"]) for r in rows] == [
            ("SO-0001", "DELIVERED"),
            ("SO-0002", "FAILED"),
        ]
        assert rows[0]["receiverName"] == "받은이 가"
        assert rows[1]["failReason"] == "ABSENT"
        assert rows[1]["note"] == "문 앞 부재"


def test_d_inbound_arrivals_are_the_finished_run(scoped):
    """조달 도착은 **운행 완료 시각**이다. 출하 방문은 섞이지 않는다."""
    engine, context = scoped
    with engine.begin() as connection:
        fleet = _fleet(connection, context)
        done = NOON + timedelta(hours=6)
        inbound = _dispatch(
            connection,
            context,
            fleet,
            "DP-20261220-002",
            "INBOUND",
            "COMPLETED",
            loaded_at=NOON,
            departed_at=NOON,
            completed_at=done,
        )
        _stop(
            connection,
            context,
            dispatch=inbound,
            fleet=fleet,
            seq=1,
            kind="PICKUP",
            inbound_notice_no="IN-0001",
            po_no="PO-0001",
            status="DELIVERED",
            finished_at=NOON + timedelta(hours=1),
            receiver_name="상차 담당",
        )
        running = _dispatch(
            connection,
            context,
            fleet,
            "DP-20261220-003",
            "INBOUND",
            "DEPARTED",
            loaded_at=NOON,
            departed_at=NOON,
        )
        _stop(
            connection,
            context,
            dispatch=running,
            fleet=fleet,
            seq=1,
            kind="PICKUP",
            inbound_notice_no="IN-0002",
            status="PENDING",
        )
        rows = tms.inbound_arrivals(connection, context)
        assert [r["inboundNoticeNo"] for r in rows] == ["IN-0001"]
        assert rows[0]["poNo"] == "PO-0001"
        assert rows[0]["arrivedAt"] == done.isoformat()
        assert tms.inbound_arrivals(connection, context, since=done) == []


def test_e_only_confirmed_settlements_reach_erp(scoped):
    """작성 중인 정산서는 ERP에 가지 않는다. 다른 달도 섞이지 않는다."""
    engine, context = scoped
    with engine.begin() as connection:
        fleet = _fleet(connection, context)
        _insert(
            connection,
            context,
            "tms.settlement",
            settlement_no="ST-202612-001",
            carrier_id=fleet["carrier"],
            settle_month=MONTH,
            total_amount=1500000,
            status="confirmed",
            confirmed_at=NOON,
        )
        _insert(
            connection,
            context,
            "tms.settlement",
            settlement_no="ST-202612-002",
            carrier_id=fleet["carrier"],
            settle_month=MONTH,
            total_amount=200000,
            status="draft",
        )
        _insert(
            connection,
            context,
            "tms.settlement",
            settlement_no="ST-202611-001",
            carrier_id=fleet["carrier"],
            settle_month="2026-11",
            total_amount=900000,
            status="confirmed",
            confirmed_at=NOON,
        )
        rows = tms.carrier_settlements(connection, context, MONTH)
        assert [r["settlementNo"] for r in rows] == ["ST-202612-001"]
        assert rows[0]["erpPartnerCode"] == "P-TRANS"
        assert rows[0]["totalAmount"] == "1500000.00"


def test_f_monthly_summary_counts_the_run_day(scoped):
    """정시 = 운행일 안에 인수. 끝난 방문이 없으면 정시율은 0%가 아니라 None이다."""
    engine, context = scoped
    with engine.begin() as connection:
        fleet = _fleet(connection, context)
        dispatch = _dispatch(
            connection,
            context,
            fleet,
            "DP-20261220-001",
            "OUTBOUND",
            "COMPLETED",
            loaded_at=NOON,
            departed_at=NOON,
            completed_at=NOON + timedelta(hours=8),
        )
        _stop(
            connection,
            context,
            dispatch,
            fleet,
            1,
            "DELIVERY",
            shipment_order_no="SO-0001",
            status="DELIVERED",
            finished_at=NOON + timedelta(hours=2),
            receiver_name="받은이 가",
        )
        # 다음 날 새벽 인수 — 운행일을 넘겼으니 정시가 아니다.
        _stop(
            connection,
            context,
            dispatch,
            fleet,
            2,
            "DELIVERY",
            shipment_order_no="SO-0002",
            status="DELIVERED",
            finished_at=NOON + timedelta(hours=20),
            receiver_name="받은이 나",
        )
        _stop(
            connection,
            context,
            dispatch,
            fleet,
            3,
            "DELIVERY",
            shipment_order_no="SO-0003",
            status="PENDING",
        )
        _insert(
            connection,
            context,
            "tms.dispatch_charge",
            dispatch_id=dispatch,
            kind="BASE",
            amount=120000,
        )
        _insert(
            connection,
            context,
            "tms.dispatch_charge",
            dispatch_id=dispatch,
            kind="TOLL",
            amount=8000,
        )
        summary = tms.monthly_summary(connection, context, MONTH)
        assert summary["dispatchCount"] == 1
        assert summary["finishedCount"] == 2
        assert summary["deliveredCount"] == 2
        assert summary["onTimeRate"] == "50.0"
        assert summary["freightAmount"] == "128000.00"
        assert tms.monthly_summary(connection, context, "2026-11")["onTimeRate"] is None


def test_g_wms_picked_shipments(scoped):
    """피킹을 마치고 ERP 출하지시를 가리키는 예약만 준다. WMS를 끄면 None."""
    engine, context = scoped
    with engine.begin() as connection:
        document = connection.execute(
            text(
                "SELECT min(id) FROM wms.stock_document "
                "WHERE workspace_id=:w AND generation_id=:g"
            ),
            _scope(context),
        ).scalar_one()
        picked = _insert(
            connection,
            context,
            "wms.stock_reservation",
            reservation_no="RSV-T-001",
            business_key="TEST-RSV-1",
            status="ACTIVE",
            shipment_order_ref="SO-0001",
        )
        open_one = _insert(
            connection,
            context,
            "wms.stock_reservation",
            reservation_no="RSV-T-002",
            business_key="TEST-RSV-2",
            status="ACTIVE",
            shipment_order_ref="SO-0002",
        )
        _insert(
            connection,
            context,
            "wms.pick_order",
            pick_no="PK-T-001",
            reservation_id=picked,
            status="PICKED",
            picked_at=NOON,
            stock_document_id=document,
        )
        _insert(
            connection,
            context,
            "wms.pick_order",
            pick_no="PK-T-002",
            reservation_id=open_one,
            status="OPEN",
        )
        rows = wms.picked_shipments(connection, context)
        assert [r["shipmentOrderNo"] for r in rows] == ["SO-0001"]
        assert rows[0]["pickNo"] == "PK-T-001"
        _disable(connection, context, "wms")
        assert wms.picked_shipments(connection, context) is None


def test_h_wms_inbound_notices(scoped):
    """기본은 아직 도착하지 않은 입고 예정만. 줄에 품목·예정 수량이 함께 온다."""
    engine, context = scoped
    with engine.begin() as connection:
        open_rows = wms.inbound_notices(connection, context)
        assert [r["status"] for r in open_rows] == ["PLANNED"]
        assert open_rows[0]["lines"][0]["itemCode"]
        assert open_rows[0]["lines"][0]["expectedQty"] == "100.000"
        every = wms.inbound_notices(connection, context, open_only=False)
        assert [r["status"] for r in every] == [
            "PLANNED",
            "ARRIVED",
            "INSPECTED",
            "INSPECTED",
        ]
        _disable(connection, context, "wms")
        assert wms.inbound_notices(connection, context) is None


def test_i_mes_items_carry_unit_weight(scoped):
    """단위 중량은 TMS 적재율의 유일한 원천이다. 없는 품목은 '0'이 아니라 None."""
    engine, context = scoped
    with engine.begin() as connection:
        code = connection.execute(
            text(
                "SELECT item_code FROM mes.item WHERE workspace_id=:w "
                "AND generation_id=:g AND is_active ORDER BY item_code LIMIT 1"
            ),
            _scope(context),
        ).scalar_one()
        items = {r["itemCode"]: r for r in mes.items(connection, context, None)}
        assert items[code]["unitWeightKg"] is None
        connection.execute(
            text(
                "UPDATE mes.item SET unit_weight_kg=2.5 WHERE workspace_id=:w "
                "AND generation_id=:g AND item_code=:c"
            ),
            {**_scope(context), "c": code},
        )
        items = {r["itemCode"]: r for r in mes.items(connection, context, None)}
        assert items[code]["unitWeightKg"] == "2.5000"
