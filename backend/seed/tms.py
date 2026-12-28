"""TMS 운송 예제 (DSN-23, TMS-1g).

**기준정보는 다 깔고, 운행은 세 가지 상태만 둔다.** 방문자가 처음 열었을 때 빈 화면이 없어야
하고, 동시에 **직접 해 볼 것이 남아 있어야** 한다.

- 출하지시 넷 중 **둘만** 배차에 넣는다. 나머지 둘은 R-02 배차 대상에 남아 방문자가 직접
  차에 싣고 보낼 수 있다.
- 운행 중(DEPARTED) 하나를 둔다 — 기사 화면(R-06·R-07)이 첫 방문에 빈 화면이 아니다.
- **정산서는 만들지 않는다.** 용차 완료 운행과 그 비용만 깔아 두면 R-09에서 직접 만들어
  확정해 볼 수 있다. 확정한 정산을 미리 넣으면 그 비용이 처음부터 잠긴다.

번호 속 날짜(`DP-YYYYMMDD-NNN`)와 입고 예정 번호 스냅샷은 복사할 때 함께 옮긴다
(`seed/copy.py`). 안 옮기면 게스트 공간에서 WMS 입고 예정과 이어지지 않는다.
"""

from __future__ import annotations

from decimal import Decimal
from typing import Any

from seed.common import PO_WITH_RECEIPT, at, calendar_date

# (코드, 이름, ERP 거래처 코드). 용차 운송사는 정산이 ERP 매입으로 간다.
CARRIERS = (
    ("CR-01", "합성운송", "V-001"),
    ("CR-02", "한빛로지스", None),
)
# (코드, 이름, 권역 설명)
ZONES = (
    ("Z-01", "수도권"),
    ("Z-02", "충청권"),
    ("Z-03", "영남권"),
)
# (코드, ERP 거래처 코드, 이름, 주소, 권역, 하차 조건)
POINTS = (
    ("DP-01", "C-001", "고객 가 본사 창고", "합성시 가로 10", "Z-01", "지게차 있음"),
    ("DP-02", "C-002", "고객 나 공장", "합성시 나로 22", "Z-02", "오전만 하차"),
    ("DP-03", "C-003", "고객 다 공장", "합성시 다로 31", "Z-03", None),
    ("SP-01", "V-001", "공급사 라 공장", "합성시 라로 4", "Z-01", "상차 전 연락"),
)
# (차량번호, 소유, 운송사, 톤수, 적재 중량kg, 용적m3)
VEHICLES = (
    ("합성80가1234", "OWN", None, "5", "5000", "20"),
    ("합성81나5678", "OWN", None, "2.5", "2500", "11"),
    ("합성82다9012", "HIRED", "CR-01", "5", "5000", "20"),
)
# (코드, 이름, 연락처, 소속 운송사)
DRIVERS = (
    ("DR-01", "기사 가", "010-0000-0001", None),
    ("DR-02", "기사 나", "010-0000-0002", None),
    ("DR-03", "기사 다", "010-0000-0003", "CR-01"),
)
# (권역, 톤수, 기본, 경유지, 대기 시간당)
RATES = (
    ("Z-01", "2.5", "90000", "20000", "15000"),
    ("Z-01", "5", "120000", "30000", "20000"),
    ("Z-02", "2.5", "140000", "25000", "15000"),
    ("Z-02", "5", "180000", "35000", "20000"),
    ("Z-03", "2.5", "210000", "30000", "15000"),
    ("Z-03", "5", "260000", "40000", "20000"),
)


def seed_tms(writer: Any) -> None:
    day = writer.seed_date
    zones = writer.add(
        "tms.zone",
        [{"code": code, "name": name, "is_active": True} for code, name in ZONES],
        "code",
    )
    carriers = writer.add(
        "tms.carrier",
        [
            {
                "code": code,
                "name": name,
                "erp_partner_code": partner,
                "phone": "02-000-0000",
                "is_active": True,
            }
            for code, name, partner in CARRIERS
        ],
        "code",
    )
    points = writer.add(
        "tms.delivery_point",
        [
            {
                "code": code,
                "partner_code": partner,
                "name": name,
                "address": address,
                "zone_id": zones[zone],
                "unload_note": note,
                "is_active": True,
            }
            for code, partner, name, address, zone, note in POINTS
        ],
        "code",
    )
    vehicles = writer.add(
        "tms.vehicle",
        [
            {
                "vehicle_no": no,
                "ownership": ownership,
                "carrier_id": None if carrier is None else carriers[carrier],
                "tonnage": Decimal(tonnage),
                "max_weight_kg": Decimal(weight),
                "max_volume_m3": Decimal(volume),
                "is_active": True,
            }
            for no, ownership, carrier, tonnage, weight, volume in VEHICLES
        ],
        "vehicle_no",
    )
    drivers = writer.add(
        "tms.driver",
        [
            {
                "code": code,
                "name": name,
                "phone": phone,
                "carrier_id": None if carrier is None else carriers[carrier],
                "is_active": True,
            }
            for code, name, phone, carrier in DRIVERS
        ],
        "code",
    )
    writer.add(
        "tms.freight_rate",
        [
            {
                "zone_id": zones[zone],
                "tonnage": Decimal(tonnage),
                "base_rate": Decimal(base),
                "extra_stop_rate": Decimal(extra),
                "waiting_rate_per_hour": Decimal(waiting),
                "currency": "KRW",
                # 적용일은 시드 기준일보다 앞선다 — 어제 운행도 운임이 계산된다.
                "valid_from": writer.seed_date.replace(day=1),
            }
            for zone, tonnage, base, extra, waiting in RATES
        ],
    )

    # ── 운행 셋 ───────────────────────────────────────────────────────────────
    # 1) 어제 끝난 출하(용차) — 운임이 붙어 있어 R-09에서 정산해 볼 수 있다.
    yesterday = calendar_date(day, -1)
    done_no = f"DP-{yesterday:%Y%m%d}-001"
    done = writer.add(
        "tms.dispatch",
        [
            {
                "dispatch_no": done_no,
                "dispatch_on": yesterday,
                "direction": "OUTBOUND",
                "vehicle_id": vehicles["합성82다9012"],
                "driver_id": drivers["DR-03"],
                "status": "COMPLETED",
                "loaded_at": at(day, -1, 8),
                "departed_at": at(day, -1, 9),
                "completed_at": at(day, -1, 15),
                "total_weight_kg": Decimal("174.6"),
                "total_volume_m3": None,
                "settlement_id": None,
                "cancel_reason": None,
            }
        ],
        "dispatch_no",
    )
    writer.add(
        "tms.dispatch_stop",
        [
            {
                "dispatch_id": done[done_no],
                "seq": 1,
                "kind": "DELIVERY",
                "delivery_point_id": points["DP-02"],
                "shipment_order_no": "SH-O-0005",
                "po_no": None,
                "inbound_notice_no": None,
                "weight_kg": Decimal("174.6"),
                "volume_m3": None,
                "status": "DELIVERED",
                "loaded_at": at(day, -1, 8),
                "arrived_at": at(day, -1, 13),
                "finished_at": at(day, -1, 13, 20),
                "receiver_name": "고객 나 자재팀",
                "fail_reason": None,
                "note": None,
            }
        ],
    )
    writer.add(
        "tms.dispatch_charge",
        [
            {
                "dispatch_id": done[done_no],
                "kind": "BASE",
                "amount": Decimal(180000),
                "currency": "KRW",
                "note": "기본 운임",
            },
            {
                "dispatch_id": done[done_no],
                "kind": "WAITING",
                "amount": Decimal(20000),
                "currency": "KRW",
                "note": "하차 대기 1시간",
            },
        ],
    )

    # 2) 오늘 나가 있는 출하(자차) — 기사 화면이 첫 방문에 빈 화면이 아니다.
    running_no = f"DP-{day:%Y%m%d}-001"
    running = writer.add(
        "tms.dispatch",
        [
            {
                "dispatch_no": running_no,
                "dispatch_on": day,
                "direction": "OUTBOUND",
                "vehicle_id": vehicles["합성80가1234"],
                "driver_id": drivers["DR-01"],
                "status": "DEPARTED",
                "loaded_at": at(day, 0, 8),
                "departed_at": at(day, 0, 9),
                "completed_at": None,
                "total_weight_kg": Decimal("363.3"),
                "total_volume_m3": None,
                "settlement_id": None,
                "cancel_reason": None,
            }
        ],
        "dispatch_no",
    )
    writer.add(
        "tms.dispatch_stop",
        [
            {
                "dispatch_id": running[running_no],
                "seq": 1,
                "kind": "DELIVERY",
                "delivery_point_id": points["DP-02"],
                "shipment_order_no": "SH-O-0006",
                "po_no": None,
                "inbound_notice_no": None,
                "weight_kg": Decimal("363.3"),
                "volume_m3": None,
                "status": "LOADED",
                "loaded_at": at(day, 0, 8),
                "arrived_at": None,
                "finished_at": None,
                "receiver_name": None,
                "fail_reason": None,
                "note": None,
            }
        ],
    )

    # 3) 어제 들어온 조달(자차) — WMS 입고 예정의 차량·도착이 이 운행에서 온다(Q6).
    inbound_no = f"DP-{yesterday:%Y%m%d}-002"
    inbound = writer.add(
        "tms.dispatch",
        [
            {
                "dispatch_no": inbound_no,
                "dispatch_on": yesterday,
                "direction": "INBOUND",
                "vehicle_id": vehicles["합성81나5678"],
                "driver_id": drivers["DR-02"],
                "status": "COMPLETED",
                "loaded_at": at(day, -1, 7),
                "departed_at": at(day, -1, 8),
                "completed_at": at(day, -1, 11),
                "total_weight_kg": Decimal(0),
                "total_volume_m3": None,
                "settlement_id": None,
                "cancel_reason": None,
            }
        ],
        "dispatch_no",
    )
    writer.add(
        "tms.dispatch_stop",
        [
            {
                "dispatch_id": inbound[inbound_no],
                "seq": 1,
                "kind": "PICKUP",
                "delivery_point_id": points["SP-01"],
                "shipment_order_no": None,
                "po_no": PO_WITH_RECEIPT,
                # 아직 도착하지 않은 입고 예정(W-08의 첫 줄)을 가리킨다.
                "inbound_notice_no": f"IN-{day:%Y%m%d}-001",
                "weight_kg": Decimal(0),
                "volume_m3": None,
                "status": "LOADED",
                "loaded_at": at(day, -1, 7),
                "arrived_at": None,
                "finished_at": None,
                "receiver_name": None,
                "fail_reason": None,
                "note": None,
            }
        ],
    )
    writer.add(
        "tms.dispatch_charge",
        [
            {
                "dispatch_id": inbound[inbound_no],
                "kind": "BASE",
                "amount": Decimal(90000),
                "currency": "KRW",
                "note": "기본 운임",
            },
            {
                "dispatch_id": inbound[inbound_no],
                "kind": "FUEL",
                "amount": Decimal(42000),
                "currency": "KRW",
                "note": "경유 30L",
            },
            {
                "dispatch_id": inbound[inbound_no],
                "kind": "TOLL",
                "amount": Decimal(8500),
                "currency": "KRW",
                "note": "고속도로",
            },
        ],
    )
