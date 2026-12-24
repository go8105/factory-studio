"""FS-024b WMS API (AC-111~124). 검증 항목마다 테스트를 나눈다.

API 테스트는 `blank` fixture가 게스트의 WMS 시드(FS-024c)를 지운 빈 상태에서 시작하고,
기준정보(창고·위치·품목·단위)는 `wms` fixture가 API로 만든다. 시드 자체는 `test_seed_demo_flow`가 본다.
원천은 템플릿의 MES·ERP 시드를 읽기 전용 조회로 읽는다(D9): 입고 PL-0001~0006, 출하 SH-0001~0004
(PL-0001·0003·0005·0004), 매입 PI-0001~0004(확정)·PI-0006(확정 후 취소).
"""

from datetime import timedelta
from decimal import Decimal
from itertools import count
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from seed.copy import copy_module_seed
from sqlalchemy import text

W = "/api/v1/wms"
_keys = count()


def _call(client, created, method: str, path: str, body=None, key: str | None = None):
    return client.request(
        method,
        path if path.startswith("/api") else f"{W}{path}",
        json=body,
        headers={
            "X-CSRF-Token": created["csrfToken"],
            "Idempotency-Key": key or f"w{next(_keys)}",
        },
    )


def _ok(response, status=200):
    assert response.status_code == status, response.text
    return response.json()["data"]


def _reason(response) -> str:
    return response.json()["error"]["details"]["reason"]


def _setup(client, created, conversion=True) -> dict:
    ids = {}
    for code, name, purpose, locations in (
        ("WH-RAW", "원자재 창고", "RAW", ("R-A01", "R-A02")),
        ("WH-FG", "완제품 창고", "FG", ("F-A01", "F-A02")),
    ):
        house = _ok(
            _call(
                client,
                created,
                "POST",
                "/warehouses",
                {"code": code, "name": name, "purpose": purpose},
            ),
            201,
        )
        for loc in locations:
            ids[loc] = _ok(
                _call(
                    client,
                    created,
                    "POST",
                    f"/warehouses/{house['id']}/locations",
                    {"code": loc, "name": loc},
                ),
                201,
            )["id"]
    candidates = _ok(client.get(f"{W}/lookups/mes-items"))
    assert {c["itemCode"] for c in candidates} == {
        "FG-C100",
        "FG-C200",
        "FG-T300",
        "RM-PBT",
        "RM-PIN",
    }
    items = _ok(
        _call(
            client,
            created,
            "POST",
            "/items/import",
            {"itemCodes": [c["itemCode"] for c in candidates]},
        ),
        201,
    )
    ids.update({i["itemCode"]: i["id"] for i in items})
    if conversion:
        _ok(
            _call(
                client,
                created,
                "POST",
                f"/items/{ids['RM-PIN']}/conversions",
                {"fromUnit": "BOX", "factor": "10000"},
            ),
            201,
        )
    return ids


WMS_TABLES = (
    "stock_reservation_line",
    "stock_reservation",
    "source_claim",
    # 품목·위치를 붙잡는 줄은 그 앞에 지운다(POP-1g 시드가 열린 불출 요청을 깐다).
    "issue_request_line",
    "issue_request",
    "inbound_notice_line",
    "inbound_notice",
    "stock_move",
    "stock_document",
    "lot_hold",
    "lot",
    "item_unit_conversion",
    "item",
    "storage_location",
    "warehouse",
)


def _clear(engine, created) -> None:
    with engine.begin() as connection:
        for table in WMS_TABLES:
            connection.execute(
                text(
                    f"DELETE FROM wms.{table} WHERE workspace_id=:w AND generation_id=:g"
                ),
                {"w": created["workspaceId"], "g": created["generationId"]},
            )


@pytest.fixture
def blank(guest_space):
    client, created, engine = guest_space
    _clear(engine, created)
    return client, created


@pytest.fixture
def wms(blank):
    client, created = blank
    return client, created, _setup(client, created)


def _sync(client, created, kind: str, *keys: str) -> dict:
    return _ok(
        _call(
            client,
            created,
            "POST",
            "/sources/sync",
            {"kind": kind, "sourceKeys": list(keys)},
        )
    )


def _stock(client, **params) -> list[dict]:
    return _ok(client.get(f"{W}/stock", params=params))["rows"]


def test_guest_has_wms_module(guest_space):
    client, _, _ = guest_space
    modules = {
        m["moduleKey"]: m["enabled"]
        for m in client.get("/api/v1/core/workspace/modules").json()["data"]
    }
    assert modules["wms"] is True


def test_master_rules(blank):
    """용도별 활성 창고 1개, 첫 위치는 기본, 기본 위치는 지우지 못한다."""
    client, created = blank
    ids = _setup(client, created, conversion=False)
    second = _call(
        client,
        created,
        "POST",
        "/warehouses",
        {"code": "WH-RAW2", "name": "예비", "purpose": "RAW"},
    )
    assert (
        second.status_code == 400
        and "purpose" in second.json()["error"]["details"]["fields"]
    )
    locations = _ok(
        client.get(
            f"{W}/warehouses/{_ok(client.get(f'{W}/warehouses'))[0]['id']}/locations"
        )
    )
    # 목록은 코드순이라 WH-FG가 먼저다.
    assert [(x["code"], x["isDefault"]) for x in locations] == [
        ("F-A01", True),
        ("F-A02", False),
    ]
    deleted = _call(client, created, "DELETE", f"/locations/{ids['R-A01']}")
    assert deleted.status_code == 409 and _reason(deleted) == "DEFAULT_LOCATION"
    same = _call(
        client,
        created,
        "POST",
        f"/items/{ids['RM-PIN']}/conversions",
        {"fromUnit": "EA", "factor": "1"},
    )
    assert same.status_code == 400


def test_sync_is_idempotent(wms):
    """AC-111: 같은 원천을 두 번 반영해도 전표 1건, 두 번째는 같은 전표."""
    client, created, _ = wms
    first = _sync(
        client, created, "MES_RECEIPT", "MES:RECEIPT:PL-0001", "MES:RECEIPT:PL-0001"
    )
    again = _sync(client, created, "MES_RECEIPT", "MES:RECEIPT:PL-0001")
    assert first["synced"] == 1 and len(first["results"]) == 1
    assert again["results"][0]["documentId"] == first["results"][0]["documentId"]
    docs = _ok(client.get(f"{W}/documents", params={"type": "MES_RECEIPT"}))
    assert len(docs) == 1 and docs[0]["documentNo"].startswith("WD-20260924-")
    assert docs[0]["sourceRef"] == "PL-0001" and docs[0]["status"] == "posted"


def test_stock_is_sum_of_posted_moves_and_posted_is_immutable(wms):
    """AC-112·113"""
    client, created, _ = wms
    _sync(client, created, "MES_RECEIPT", "MES:RECEIPT:PL-0001")
    rows = _stock(client, itemCode="FG-C100")
    # PL-0001 = E01·E04(FG-C100, 최종 양품 1,940씩)
    assert sorted((r["lotNo"], r["onHand"]) for r in rows) == [
        ("LT-0001", "1940.000"),
        ("LT-0004", "1940.000"),
    ]
    moves = _ok(client.get(f"{W}/moves", params={"itemCode": "FG-C100"}))
    assert sum(Decimal(m["qtyDelta"]) for m in moves) == Decimal(3880)
    doc_id = _ok(client.get(f"{W}/documents"))[0]["id"]
    blocked = _call(client, created, "PATCH", f"/documents/{doc_id}", {"note": "x"})
    assert blocked.status_code == 409 and _reason(blocked) == "POSTED_IMMUTABLE"
    assert _call(client, created, "DELETE", f"/documents/{doc_id}").status_code == 409


def test_shipment_uses_reflected_pallet_lots(wms):
    """AC-114: 반영된 팔레트면 LOT별, 아니면 LOT 미지정으로 차감."""
    client, created, _ = wms
    _sync(client, created, "MES_RECEIPT", "MES:RECEIPT:PL-0001")
    _sync(
        client, created, "ERP_SHIPMENT", "ERP:SHIPMENT:SH-0001", "ERP:SHIPMENT:SH-0002"
    )
    assert _stock(client, itemCode="FG-C100") == []  # PL-0001 전량 출하 → 0(숨김)
    c200 = _stock(
        client, itemCode="FG-C200"
    )  # SH-0002 = PL-0003(미반영) → LOT 미지정 음수
    assert [
        (r["lotNo"], r["onHand"], r["lotUnassigned"], r["negative"]) for r in c200
    ] == [(None, "-3842.000", True, True)]


def test_unit_conversion_and_missing_conversion(blank):
    """AC-115: BOX → EA 환산·원천 수량 보존. 환산이 없으면 반영 불가 사유."""
    client, created = blank
    ids = _setup(client, created, conversion=False)
    listed = _ok(client.get(f"{W}/sources", params={"kind": "ERP_PURCHASE"}))
    pi1 = next(r for r in listed["rows"] if r["sourceRef"] == "PI-0001")
    assert pi1["state"] == "blocked" and pi1["reason"] == {
        "code": "UNIT_CONVERSION_MISSING",
        "itemCode": "RM-PIN",
        "unit": "BOX",
    }
    _ok(
        _call(
            client,
            created,
            "POST",
            f"/items/{ids['RM-PIN']}/conversions",
            {"fromUnit": "BOX", "factor": "10000"},
        ),
        201,
    )
    _sync(client, created, "ERP_PURCHASE", "ERP:PURCHASE:PI-0001")
    pin = next(m for m in _ok(client.get(f"{W}/moves", params={"itemCode": "RM-PIN"})))
    assert (pin["qtyDelta"], pin["sourceQty"], pin["sourceUnit"], pin["unit"]) == (
        "100000.000",
        "10.000",
        "BOX",
        "EA",
    )


def test_unregistered_item_blocks_only_that_source(wms, guest_space):
    """AC-116"""
    client, _, _ = wms
    # FG-C100만 등록한 새 공간: PL-0001(FG-C100)은 반영되고 PL-0005(FG-T300)는 품목 미등록.
    client2, created2 = _other_guest(client, guest_space[2])
    for code, name, purpose in (("WH-FG", "완제품", "FG"),):
        house = _ok(
            _call(
                client2,
                created2,
                "POST",
                "/warehouses",
                {"code": code, "name": name, "purpose": purpose},
            ),
            201,
        )
        _ok(
            _call(
                client2,
                created2,
                "POST",
                f"/warehouses/{house['id']}/locations",
                {"code": "F-A01", "name": "기본"},
            ),
            201,
        )
    _ok(
        _call(client2, created2, "POST", "/items/import", {"itemCodes": ["FG-C100"]}),
        201,
    )
    result = _sync(
        client2, created2, "MES_RECEIPT", "MES:RECEIPT:PL-0001", "MES:RECEIPT:PL-0005"
    )
    states = {r["sourceKey"]: (r["state"], r.get("reason")) for r in result["results"]}
    assert states["MES:RECEIPT:PL-0001"][0] == "synced"
    assert states["MES:RECEIPT:PL-0005"] == (
        "blocked",
        {"code": "ITEM_NOT_REGISTERED", "itemCode": "FG-T300"},
    )


def _other_guest(client, engine=None):
    """새 게스트 공간. engine을 주면 WMS 시드를 지운 빈 상태로 만든다."""
    other = TestClient(client.app, base_url="https://testserver")
    response = other.post(
        "/api/v1/core/guest-sessions",
        json={"nickname": "테스트 게스트"},
        headers={"Idempotency-Key": str(uuid4())},
    )
    assert response.status_code == 201
    created = response.json()["data"]
    if engine is not None:
        with engine.begin() as connection:  # W0-1: 지운 뒤 다시 복사되지 않게 먼저 연다
            for module in ("wms", "erp", "mes"):
                copy_module_seed(connection, created["workspaceId"], module)
        _clear(engine, created)
    return other, created


def test_negative_stock_is_allowed_and_flagged(wms):
    """AC-117"""
    client, created, _ = wms
    _sync(client, created, "ERP_SHIPMENT", "ERP:SHIPMENT:SH-0003")
    negatives = _stock(client, negativeOnly="true")
    assert [(r["itemCode"], r["onHand"]) for r in negatives] == [
        ("FG-T300", "-1964.000")
    ]
    assert _ok(client.get(f"{W}/dashboard"))["negativeCount"] == 1


def test_cancelled_purchase_is_reversed_once(wms):
    """AC-118: 반영 뒤 ERP에서 취소한 매입은 취소 미반영 → 되돌림 1건. 반영 전에 취소된 매입은 반영하지 않는다."""
    client, created, _ = wms
    before = {
        r["sourceRef"]: r["state"]
        for r in _ok(
            client.get(f"{W}/sources", params={"kind": "ERP_PURCHASE", "state": "all"})
        )["rows"]
    }
    assert before["PI-0006"] == "cancelled"
    assert (
        _sync(client, created, "ERP_PURCHASE", "ERP:PURCHASE:PI-0006")["results"][0][
            "reason"
        ]["code"]
        == "SOURCE_CANCELLED"
    )
    _sync(client, created, "ERP_PURCHASE", "ERP:PURCHASE:PI-0004")
    invoice = next(
        i
        for i in client.get("/api/v1/erp/purchase-invoices").json()["data"]
        if i["invoiceNo"] == "PI-0004"
    )
    _ok(
        _call(
            client,
            created,
            "POST",
            f"/api/v1/erp/purchase-invoices/{invoice['id']}/cancel",
            {"reason": "공급사 반품"},
        )
    )
    rows = {
        r["sourceRef"]: r
        for r in _ok(client.get(f"{W}/sources", params={"kind": "ERP_PURCHASE"}))[
            "rows"
        ]
    }
    assert rows["PI-0004"]["state"] == "cancel_pending"
    first = _sync(client, created, "ERP_PURCHASE", "ERP:PURCHASE:PI-0004")["results"][0]
    again = _sync(client, created, "ERP_PURCHASE", "ERP:PURCHASE:PI-0004")["results"][0]
    assert (
        first["state"] == again["state"] == "reversed"
        and first["documentId"] == again["documentId"]
    )
    assert _stock(client, itemCode="RM-PBT") == []  # +200 → −200
    reversal = _ok(client.get(f"{W}/documents/{first['documentId']}"))
    assert reversal["documentType"] == "REVERSAL" and reversal["reversesDocumentNo"]


def test_transfer_and_adjustment_rules(wms):
    """AC-119·120: 이동은 LOT·다른 위치, 합 0으로 저장. 조정은 사유 필수."""
    client, created, ids = wms
    _sync(client, created, "MES_RECEIPT", "MES:RECEIPT:PL-0001")
    no_lot = _call(
        client,
        created,
        "POST",
        "/documents",
        {
            "documentType": "TRANSFER",
            "lines": [
                {
                    "itemId": ids["FG-C100"],
                    "fromLocationId": ids["F-A01"],
                    "toLocationId": ids["F-A01"],
                    "qty": "10",
                }
            ],
        },
    )
    fields = no_lot.json()["error"]["details"]["fields"]
    assert no_lot.status_code == 400 and {
        "lines.0.lotNo",
        "lines.0.toLocationId",
    } <= set(fields)
    draft = _ok(
        _call(
            client,
            created,
            "POST",
            "/documents",
            {
                "documentType": "TRANSFER",
                "lines": [
                    {
                        "itemId": ids["FG-C100"],
                        "lotNo": "LT-0001",
                        "fromLocationId": ids["F-A01"],
                        "toLocationId": ids["F-A02"],
                        "qty": "500",
                    }
                ],
            },
        ),
        201,
    )
    assert [m["qtyDelta"] for m in draft["moves"]] == ["-500.000", "500.000"]
    _ok(_call(client, created, "POST", f"/documents/{draft['id']}/post"))
    lt1 = {r["locationCode"]: r["onHand"] for r in _stock(client, lotNo="LT-0001")}
    assert lt1 == {"F-A01": "1440.000", "F-A02": "500.000"}
    reasonless = _call(
        client,
        created,
        "POST",
        "/documents",
        {
            "documentType": "ADJUSTMENT",
            "lines": [
                {
                    "itemId": ids["FG-C100"],
                    "locationId": ids["F-A01"],
                    "lotNo": "LT-0004",
                    "qty": "-5",
                }
            ],
        },
    )
    assert (
        reasonless.status_code == 400
        and "reasonCode" in reasonless.json()["error"]["details"]["fields"]
    )
    other = _call(
        client,
        created,
        "POST",
        "/documents",
        {
            "documentType": "ADJUSTMENT",
            "reasonCode": "OTHER",
            "lines": [
                {
                    "itemId": ids["FG-C100"],
                    "locationId": ids["F-A01"],
                    "lotNo": "LT-0004",
                    "qty": "-5",
                }
            ],
        },
    )
    assert (
        other.status_code == 400
        and "note" in other.json()["error"]["details"]["fields"]
    )
    scrap = _ok(
        _call(
            client,
            created,
            "POST",
            "/documents",
            {
                "documentType": "ADJUSTMENT",
                "reasonCode": "SCRAP",
                "lines": [
                    {
                        "itemId": ids["FG-C100"],
                        "locationId": ids["F-A01"],
                        "lotNo": "LT-0004",
                        "qty": "-2000",
                    }
                ],
            },
        ),
        201,
    )
    posted = _ok(_call(client, created, "POST", f"/documents/{scrap['id']}/post"))
    assert posted["status"] == "posted" and [
        (n["lotNo"], n["onHand"]) for n in posted["negative"]
    ] == [("LT-0004", "-60.000")]


def test_running_execution_issues_are_not_sources(wms):
    """AC-121: W11(LT-0023) 조립은 실행 중 → 투입 원천이 아니다. 사출은 완료."""
    client, _, _ = wms
    keys = {
        r["sourceKey"]
        for r in _ok(
            client.get(f"{W}/sources", params={"kind": "MES_ISSUE", "state": "all"})
        )["rows"]
    }
    assert "MES:ISSUE:LT-0023:INJ" in keys and "MES:ISSUE:LT-0023:ASM" not in keys


def test_source_module_off_keeps_manual_documents(wms):
    """AC-122: MES를 끄면 MES 원천만 꺼짐, 수동 전표는 동작. WMS를 꺼도 MES API는 그대로."""
    client, created, ids = wms
    _ok(
        _call(
            client,
            created,
            "PATCH",
            "/api/v1/core/workspace/modules/mes",
            {"enabled": False},
        )
    )
    listed = _ok(client.get(f"{W}/sources", params={"kind": "MES_RECEIPT"}))
    assert listed["disabled"] is True and listed["sourceModule"] == "mes"
    assert (
        _ok(client.get(f"{W}/sources", params={"kind": "ERP_SHIPMENT"}))["disabled"]
        is False
    )
    opening = _ok(
        _call(
            client,
            created,
            "POST",
            "/documents",
            {
                "documentType": "OPENING",
                "lines": [
                    {"itemId": ids["RM-PBT"], "locationId": ids["R-A01"], "qty": "200"}
                ],
            },
        ),
        201,
    )
    _ok(_call(client, created, "POST", f"/documents/{opening['id']}/post"))
    assert _stock(client, itemCode="RM-PBT")[0]["onHand"] == "200.000"
    assert _ok(client.get(f"{W}/dashboard"))["pendingByKind"]["MES_RECEIPT"] is None
    _ok(
        _call(
            client,
            created,
            "PATCH",
            "/api/v1/core/workspace/modules/mes",
            {"enabled": True},
        )
    )
    _ok(
        _call(
            client,
            created,
            "PATCH",
            "/api/v1/core/workspace/modules/wms",
            {"enabled": False},
        )
    )
    assert client.get("/api/v1/mes/lots").status_code == 200
    assert client.get(f"{W}/stock").status_code == 409


def test_available_is_normal_stock_minus_reservations_even_without_erp(wms):
    """FS-026 AC-151 replaces AC-123: demand is separate, ERP-off preserves availability."""
    client, created, _ = wms
    for pallet in ("PL-0001", "PL-0003", "PL-0005", "PL-0002", "PL-0004", "PL-0006"):
        _sync(client, created, "MES_RECEIPT", f"MES:RECEIPT:{pallet}")
    totals = {t["itemCode"]: t for t in _ok(client.get(f"{W}/stock"))["totals"]}
    for t in totals.values():
        assert Decimal(t["available"]) == Decimal(t["normalOnHand"]) - Decimal(
            t["reservedQty"]
        )
        assert t["openShipmentQty"] is not None
    _ok(
        _call(
            client,
            created,
            "PATCH",
            "/api/v1/core/workspace/modules/erp",
            {"enabled": False},
        )
    )
    totals_off = _ok(client.get(f"{W}/stock"))["totals"]
    assert all(t["openShipmentQty"] is None for t in totals_off)
    assert all(
        Decimal(t["available"])
        == Decimal(t["normalOnHand"]) - Decimal(t["reservedQty"])
        for t in totals_off
    )


def test_other_workspace_cannot_see_documents(wms):
    """AC-124"""
    client, created, _ = wms
    doc_id = _sync(client, created, "MES_RECEIPT", "MES:RECEIPT:PL-0001")["results"][0][
        "documentId"
    ]
    other, _ = _other_guest(client)
    assert other.get(f"{W}/documents/{doc_id}").status_code == 404
    # 다른 공간에는 그 공간의 시드 전표만 보인다.
    assert doc_id not in {d["id"] for d in other.get(f"{W}/documents").json()["data"]}


def test_seed_demo_flow(guest_space):
    """FS-024c 시드: 미반영 원천·음수 없음·이동 초안이 보이고, 시드 상태에서 반영·확정할 수 있다."""
    client, created, _ = guest_space
    pending = {
        kind: {
            r["sourceRef"]
            for r in _ok(client.get(f"{W}/sources", params={"kind": kind}))["rows"]
        }
        for kind in ("MES_RECEIPT", "ERP_SHIPMENT", "ERP_PURCHASE", "MES_ISSUE")
    }
    assert pending["MES_RECEIPT"] == {"PL-0006"}
    assert pending["ERP_SHIPMENT"] == {"SH-0004"}
    assert pending["ERP_PURCHASE"] == {"PI-0004"}
    assert pending["MES_ISSUE"] and all(
        ref >= "LT-0013" for ref in pending["MES_ISSUE"]
    )
    assert _stock(client, negativeOnly="true") == []
    docs = _ok(client.get(f"{W}/documents"))
    assert len(docs) == 41 and all(
        d["documentNo"][3:11] == d["documentOn"].replace("-", "")
        and d["documentMonth"] == d["documentOn"][:7]
        for d in docs
    )
    reversal = next(d for d in docs if d["documentType"] == "REVERSAL")
    assert reversal["sourceRef"] == "PI-0006" and reversal["reversesDocumentNo"]
    draft = next(d for d in docs if d["status"] == "draft")
    assert draft["documentType"] == "TRANSFER"
    _ok(_call(client, created, "POST", f"/documents/{draft['id']}/post"))
    lt10 = {r["locationCode"]: r["onHand"] for r in _stock(client, lotNo="LT-0010")}
    assert lt10 == {"F-A01": "1440.000", "F-A02": "500.000"}
    assert _sync(client, created, "ERP_SHIPMENT", "ERP:SHIPMENT:SH-0004")["synced"] == 1
    assert _stock(client, itemCode="FG-C200", lotNo="LT-0008") == []


def test_item_extended_fields_and_rules(blank):
    """W-07: 품목 확장 필드 등록·수정과 비즈니스 규칙(PLM 쌍, 최대재고>=안전재고) 검증."""
    client, created = blank

    # 1. 정상 등록 (확장 필드 포함)
    item = _ok(
        _call(
            client,
            created,
            "POST",
            "/items",
            {
                "itemCode": "TEST-ITEM-01",
                "name": "테스트 품목",
                "baseUnit": "EA",
                "itemClass": "RAW",
                "lotTracked": True,
                "shelfLifeDays": 90,
                "storageCondition": "상온 보관 (15~25도)",
                "safetyStock": "50.000",
                "maxStock": "200.000",
                "abcClass": "A",
                "plmPartNo": "PART-999",
                "plmRevision": "R1",
            },
        ),
        201,
    )
    assert item["lotTracked"] is True
    assert item["shelfLifeDays"] == 90
    assert item["safetyStock"] == "50.000"
    assert item["maxStock"] == "200.000"
    assert item["abcClass"] == "A"
    assert item["plmPartNo"] == "PART-999"
    assert item["plmRevision"] == "R1"

    # 2. 수정 및 null 초기화
    updated = _ok(
        _call(
            client,
            created,
            "PATCH",
            f"/items/{item['id']}",
            {
                "name": "수정된 테스트 품목",
                "safetyStock": "80.000",
                "maxStock": "300.000",
                "plmPartNo": None,
                "plmRevision": None,
            },
        )
    )
    assert updated["name"] == "수정된 테스트 품목"
    assert updated["safetyStock"] == "80.000"
    assert updated["maxStock"] == "300.000"
    assert updated["plmPartNo"] is None
    assert updated["plmRevision"] is None

    # 3. 규칙 위반: PLM 품번만 입력하고 리비전 누락
    res_plm = _call(
        client,
        created,
        "POST",
        "/items",
        {
            "itemCode": "TEST-ITEM-02",
            "name": "PLM 단독",
            "baseUnit": "EA",
            "itemClass": "RAW",
            "plmPartNo": "PART-888",
        },
    )
    assert res_plm.status_code == 400
    assert "plmPartNo" in res_plm.json()["error"]["details"]["fields"]

    # 4. 규칙 위반: 최대재고 < 안전재고
    res_stock = _call(
        client,
        created,
        "POST",
        "/items",
        {
            "itemCode": "TEST-ITEM-03",
            "name": "재고 역전",
            "baseUnit": "EA",
            "itemClass": "RAW",
            "safetyStock": "500.000",
            "maxStock": "100.000",
        },
    )
    assert res_stock.status_code == 400
    assert "maxStock" in res_stock.json()["error"]["details"]["fields"]


def test_lot_registration_and_stock_aggregation(blank):
    """W-10: LOT 등록, 유효성 검증, 페이징, 원장 합계 집계(수량 비저장), 만료일 계산."""
    client, created = blank

    # 1. 창고 및 위치, 품목 생성
    wh = _ok(
        _call(
            client,
            created,
            "POST",
            "/warehouses",
            {"code": "WH-RAW", "name": "원자재 창고", "purpose": "RAW"},
        ),
        201,
    )
    loc = _ok(
        _call(
            client,
            created,
            "POST",
            f"/warehouses/{wh['id']}/locations",
            {"code": "R-01", "name": "기본 위치"},
        ),
        201,
    )
    item = _ok(
        _call(
            client,
            created,
            "POST",
            "/items",
            {
                "itemCode": "RAW-COIL",
                "name": "코일 자재",
                "baseUnit": "KG",
                "itemClass": "RAW",
                "lotTracked": True,
                "shelfLifeDays": 30,
            },
        ),
        201,
    )

    # 2. LOT 등록 유효성 검증
    # 2-1. expiry_date < received_on 인 경우 에러
    res_err1 = _call(
        client,
        created,
        "POST",
        "/lots",
        {
            "itemId": item["id"],
            "lotNo": "LT-ERR-01",
            "receivedOn": "2026-10-15",
            "expiryDate": "2026-10-10",
        },
    )
    assert res_err1.status_code == 400
    assert "expiryDate" in res_err1.json()["error"]["details"]["fields"]

    # 2-2. 정상 LOT 2건 등록 (LOT-001: 가용 / LOT-002: 과거 날짜 만료)
    lot1 = _ok(
        _call(
            client,
            created,
            "POST",
            "/lots",
            {
                "itemId": item["id"],
                "lotNo": "LT-20261015-01",
                "receivedOn": "2026-10-15",
                "expiryDate": "2026-11-15",
                "supplierLotNo": "SUP-9999",
                "origin": "RECEIPT",
            },
        ),
        201,
    )
    assert lot1["lotNo"] == "LT-20261015-01"
    assert lot1["status"] == "AVAILABLE"
    assert lot1["isExpired"] is False
    assert lot1["qtyOnHand"] == "0.000"

    # 중복 lotNo 등록 시도 -> 400
    res_dup = _call(
        client,
        created,
        "POST",
        "/lots",
        {
            "itemId": item["id"],
            "lotNo": "LT-20261015-01",
            "receivedOn": "2026-10-15",
        },
    )
    assert res_dup.status_code == 400
    assert "lotNo" in res_dup.json()["error"]["details"]["fields"]

    # 만료된 LOT (expiryDate = 2026-01-01)
    lot2 = _ok(
        _call(
            client,
            created,
            "POST",
            "/lots",
            {
                "itemId": item["id"],
                "lotNo": "LT-OLD-002",
                "receivedOn": "2025-12-01",
                "expiryDate": "2026-01-01",
                "origin": "OPENING",
            },
        ),
        201,
    )
    assert lot2["isExpired"] is True
    assert lot2["status"] == "EXPIRED"

    # 3. 목록 조회 및 페이징 확인
    res = client.get(f"{W}/lots")
    assert res.status_code == 200
    lots_body = res.json()
    assert lots_body["page"] == {"offset": 0, "limit": 50, "total": 2}
    assert len(lots_body["data"]) == 2

    # 4. 원장 수량 연동 확인: 입고 전표 등록 및 확정 후 LOT 수량 자동 산출 검증
    doc = _ok(
        _call(
            client,
            created,
            "POST",
            "/documents",
            {
                "documentType": "OPENING",
                "lines": [
                    {
                        "itemId": item["id"],
                        "locationId": loc["id"],
                        "lotNo": "LT-20261015-01",
                        "qty": "250.000",
                    }
                ],
            },
        ),
        201,
    )
    _ok(_call(client, created, "POST", f"/documents/{doc['id']}/post"))

    # LOT 목록 다시 조회 -> LOT-001의 qtyOnHand가 250.000으로 집계됨
    lots_after = client.get(f"{W}/lots").json()["data"]
    lt1_after = next(l for l in lots_after if l["lotNo"] == "LT-20261015-01")
    assert lt1_after["qtyOnHand"] == "250.000"

    # LOT 상세 조회 -> locations 목록에 해당 위치와 수량이 분해되어 나옴
    detail = _ok(client.get(f"{W}/lots/{lot1['id']}"))
    assert detail["qtyOnHand"] == "250.000"
    assert len(detail["locations"]) == 1
    assert detail["locations"][0]["locationCode"] == "R-01"
    assert detail["locations"][0]["qtyOnHand"] == "250.000"

    # 5. 필터링 검증
    # 5-1. status=EXPIRED 필터
    expired_res = client.get(f"{W}/lots", params={"status": "EXPIRED"}).json()
    assert expired_res["page"]["total"] == 1
    assert expired_res["data"][0]["lotNo"] == "LT-OLD-002"

    # 5-2. status=AVAILABLE 필터
    avail_res = client.get(f"{W}/lots", params={"status": "AVAILABLE"}).json()
    assert avail_res["page"]["total"] == 1
    assert avail_res["data"][0]["lotNo"] == "LT-20261015-01"

    # 5-3. keyword 필터
    kw_res = client.get(f"{W}/lots", params={"keyword": "SUP-9999"}).json()
    assert kw_res["page"]["total"] == 1
    assert kw_res["data"][0]["lotNo"] == "LT-20261015-01"


def test_lot_hold_and_release_cycle_and_qms(blank):
    """W-10 B-3: LOT 보류 등록, 해제, 재보류, 이력 보존, QMS 보류 조회 연동 검증."""
    client, created = blank

    # 1. 기초 품목 및 LOT 등록
    item = _ok(
        _call(
            client,
            created,
            "POST",
            "/items",
            {
                "itemCode": "IT-HOLD-01",
                "name": "보류 테스트 품목",
                "baseUnit": "EA",
                "itemClass": "RAW",
                "lotTracked": True,
            },
        ),
        201,
    )
    lot = _ok(
        _call(
            client,
            created,
            "POST",
            "/lots",
            {
                "itemId": item["id"],
                "lotNo": "LT-HOLD-999",
                "receivedOn": "2026-10-15",
                "origin": "RECEIPT",
            },
        ),
        201,
    )
    lot_id = lot["id"]
    assert lot["status"] == "AVAILABLE"
    assert lot["isHeld"] is False
    assert lot["holdCount"] == 0
    assert lot["activeHold"] is None

    # 2. 보류 입력값 유효성 검증
    # 2-1. 사유 2자 미만 -> 400
    res_short = _call(
        client,
        created,
        "POST",
        f"/lots/{lot_id}/hold",
        {"source": "MANUAL", "reason": "a"},
    )
    assert res_short.status_code == 400
    assert any("reason" in k for k in res_short.json()["error"]["details"]["fields"])

    # 2-2. QMS 출처인데 sourceRef 누락 -> 400
    res_qms_miss = _call(
        client,
        created,
        "POST",
        f"/lots/{lot_id}/hold",
        {"source": "QMS", "reason": "품질 보류"},
    )
    assert res_qms_miss.status_code == 400
    assert "sourceRef" in res_qms_miss.json()["error"]["details"]["fields"]

    # 3. 1차 보류 등록 (MANUAL)
    h1 = _ok(
        _call(
            client,
            created,
            "POST",
            f"/lots/{lot_id}/hold",
            {"source": "MANUAL", "reason": "1차 수입검사 불합격 의심"},
        ),
        201,
    )
    assert h1["status"] == "HOLD"
    assert h1["isHeld"] is True
    assert h1["holdCount"] == 1
    assert h1["activeHold"] is not None
    assert h1["activeHold"]["reason"] == "1차 수입검사 불합격 의심"
    assert len(h1["holds"]) == 1
    assert h1["holds"][0]["isActive"] is True
    assert h1["holds"][0]["status"] == "HELD"
    assert h1["holds"][0]["releasedAt"] is None

    # 4. 이미 보류 중인 LOT 재보류 시도 -> 409 Conflict
    res_double_hold = _call(
        client,
        created,
        "POST",
        f"/lots/{lot_id}/hold",
        {"source": "MANUAL", "reason": "중복 보류 시도"},
    )
    assert res_double_hold.status_code == 409
    assert res_double_hold.json()["error"]["details"]["reason"] == "LOT_ALREADY_HELD"

    # 5. 1차 보류 해제
    rel1 = _ok(
        _call(
            client,
            created,
            "POST",
            f"/lots/{lot_id}/release",
        )
    )
    assert rel1["status"] == "AVAILABLE"
    assert rel1["isHeld"] is False
    assert rel1["holdCount"] == 0
    assert rel1["activeHold"] is None
    # 이력은 여전히 1건 유지되며, releasedAt이 채워짐
    assert len(rel1["holds"]) == 1
    assert rel1["holds"][0]["isActive"] is False
    assert rel1["holds"][0]["status"] == "RELEASED"
    assert rel1["holds"][0]["releasedAt"] is not None

    # 6. 보류 중이 아닌데 해제 시도 -> 409 Conflict
    res_double_rel = _call(
        client,
        created,
        "POST",
        f"/lots/{lot_id}/release",
    )
    assert res_double_rel.status_code == 409
    assert res_double_rel.json()["error"]["code"] == "PRECONDITION_NOT_MET"
    assert res_double_rel.json()["error"]["details"]["reason"] == "LOT_NOT_HELD"

    # 7. 2차 보류 등록 (QMS 연동 보류)
    h2 = _ok(
        _call(
            client,
            created,
            "POST",
            f"/lots/{lot_id}/hold",
            {
                "source": "QMS",
                "sourceRef": "QH-20261017-001",
                "reason": "QMS 불합격 품질 보류 동기화",
            },
        ),
        201,
    )
    assert h2["status"] == "HOLD"
    assert h2["isHeld"] is True
    assert h2["activeHold"]["source"] == "QMS"
    assert h2["activeHold"]["sourceRef"] == "QH-20261017-001"
    # 이력은 이제 2건 (최신 보류 + 과거 해제 보류)
    assert len(h2["holds"]) == 2
    assert h2["holds"][0]["isActive"] is True
    assert h2["holds"][0]["status"] == "HELD"
    assert h2["holds"][1]["isActive"] is False
    assert h2["holds"][1]["status"] == "RELEASED"

    # 8. 2차 보류 해제
    rel2 = _ok(
        _call(
            client,
            created,
            "POST",
            f"/lots/{lot_id}/release",
        )
    )
    assert rel2["status"] == "AVAILABLE"
    assert rel2["isHeld"] is False
    # 이력은 2건 모두 보존되며 둘 다 해제됨
    assert len(rel2["holds"]) == 2
    assert rel2["holds"][0]["isActive"] is False
    assert rel2["holds"][0]["status"] == "RELEASED"
    assert rel2["holds"][1]["isActive"] is False
    assert rel2["holds"][1]["status"] == "RELEASED"

    # 9. QMS 보류 조회 연동 필드 확인
    detail = _ok(client.get(f"{W}/lots/{lot_id}"))
    assert "qmsHold" in detail
    if detail["qmsHold"] is not None:
        assert isinstance(detail["qmsHold"], dict)
        assert "active" in detail["qmsHold"]


def test_inbound_notice_kind_rules(wms):
    """W2b-1c C-1: notice_kind (PURCHASE, PO, SALES_RETURN, SUBCONTRACT) rules and filtering."""
    client, created, ids = wms
    houses = _ok(client.get(f"{W}/warehouses"))
    wh_id = next(w["id"] for w in houses if w["purpose"] == "RAW")
    item_id = ids["RM-PBT"]
    normal_loc = ids["R-A01"]

    # 1. notice_kind 생략 시 기본값 PURCHASE로 생성
    p1 = _ok(
        _call(
            client,
            created,
            "POST",
            "/inbound-notices",
            {
                "businessKey": f"BIZ-KIND-DEFAULT-{uuid4().hex[:6]}",
                "warehouseId": wh_id,
                "expectedOn": "2026-10-20",
                "lines": [
                    {
                        "itemId": item_id,
                        "expectedQty": "100.000",
                        "normalLocationId": normal_loc,
                    }
                ],
            },
        ),
        201,
    )
    assert p1["noticeKind"] == "PURCHASE"

    # 2. notice_kind="PO"로 명시적 등록
    p2 = _ok(
        _call(
            client,
            created,
            "POST",
            "/inbound-notices",
            {
                "businessKey": f"BIZ-KIND-PO-{uuid4().hex[:6]}",
                "warehouseId": wh_id,
                "noticeKind": "PO",
                "expectedOn": "2026-10-21",
                "lines": [
                    {
                        "itemId": item_id,
                        "expectedQty": "50.000",
                        "normalLocationId": normal_loc,
                    }
                ],
            },
        ),
        201,
    )
    assert p2["noticeKind"] == "PO"

    # 3. SALES_RETURN 등록
    p3 = _ok(
        _call(
            client,
            created,
            "POST",
            "/inbound-notices",
            {
                "businessKey": f"BIZ-KIND-RETURN-{uuid4().hex[:6]}",
                "warehouseId": wh_id,
                "noticeKind": "SALES_RETURN",
                "expectedOn": "2026-10-22",
                "lines": [
                    {
                        "itemId": item_id,
                        "expectedQty": "30.000",
                        "normalLocationId": normal_loc,
                    }
                ],
            },
        ),
        201,
    )
    assert p3["noticeKind"] == "SALES_RETURN"

    # 4. 유효하지 않은 notice_kind 전송 시 400 거부
    res_bad = _call(
        client,
        created,
        "POST",
        "/inbound-notices",
        {
            "businessKey": f"BIZ-KIND-BAD-{uuid4().hex[:6]}",
            "warehouseId": wh_id,
            "noticeKind": "INVALID_KIND",
            "expectedOn": "2026-10-23",
            "lines": [
                {
                    "itemId": item_id,
                    "expectedQty": "10.000",
                    "normalLocationId": normal_loc,
                }
            ],
        },
    )
    assert res_bad.status_code == 400

    # 5. PATCH로 notice_kind 수정 (PO -> SUBCONTRACT)
    p2_updated = _ok(
        _call(
            client,
            created,
            "PATCH",
            f"/inbound-notices/{p2['id']}",
            {
                "expectedVersion": p2["version"],
                "warehouseId": wh_id,
                "noticeKind": "SUBCONTRACT",
                "expectedOn": "2026-10-21",
                "lines": [
                    {
                        "itemId": item_id,
                        "expectedQty": "50.000",
                        "normalLocationId": normal_loc,
                    }
                ],
            },
        )
    )
    assert p2_updated["noticeKind"] == "SUBCONTRACT"

    # 6. 필터링 조회 (noticeKind=SALES_RETURN)
    listed = _ok(
        client.get(f"{W}/inbound-notices", params={"noticeKind": "SALES_RETURN"})
    )
    assert any(r["id"] == p3["id"] for r in listed["rows"])
    assert all(r["noticeKind"] == "SALES_RETURN" for r in listed["rows"])


def test_inbound_lot_tracked_rules_and_lot_creation(wms, guest_space):
    client, created, ids = wms
    _, _, engine = guest_space
    houses = _ok(client.get(f"{W}/warehouses"))
    wh_id = next(w["id"] for w in houses if w["purpose"] == "RAW")
    normal_loc = ids["R-A01"]
    quarantine_loc = _ok(
        _call(
            client,
            created,
            "POST",
            f"/warehouses/{wh_id}/locations",
            {"code": "R-Q01", "name": "원자재 격리", "locationType": "QUARANTINE"},
        ),
        201,
    )["id"]
    item_id = ids["RM-PBT"]

    # 1. lot_tracked=False인 품목에 lot_no를 넣으면 400 거부
    res_bad_lot = _call(
        client,
        created,
        "POST",
        "/inbound-notices",
        {
            "businessKey": uuid4().hex,
            "warehouseId": wh_id,
            "expectedOn": "2026-10-25",
            "lines": [
                {
                    "itemId": item_id,
                    "lotNo": "LOT-SHOULD-FAIL",
                    "expectedQty": "100.000",
                    "normalLocationId": normal_loc,
                }
            ],
        },
    )
    assert res_bad_lot.status_code == 400
    assert "LOT" in res_bad_lot.json()["error"]["message"] or "lotNo" in str(
        res_bad_lot.json()
    )

    # 2. 품목을 lot_tracked=True, shelf_life_days=45로 갱신
    _ok(
        _call(
            client,
            created,
            "PATCH",
            f"/items/{item_id}",
            {
                "lotTracked": True,
                "shelfLifeDays": 45,
            },
        )
    )

    # 3. lot_tracked=True 품목에 lot_no가 없으면 400 거부
    res_missing_lot = _call(
        client,
        created,
        "POST",
        "/inbound-notices",
        {
            "businessKey": uuid4().hex,
            "warehouseId": wh_id,
            "expectedOn": "2026-10-25",
            "lines": [
                {
                    "itemId": item_id,
                    "expectedQty": "100.000",
                    "normalLocationId": normal_loc,
                }
            ],
        },
    )
    assert res_missing_lot.status_code == 400

    # 4. lot_tracked=True 품목에 lot_no를 지정하여 입고 예정 등록 (201 성공)
    notice = _ok(
        _call(
            client,
            created,
            "POST",
            "/inbound-notices",
            {
                "businessKey": uuid4().hex,
                "warehouseId": wh_id,
                "partnerRef": "SUP-PO-20261025",
                "expectedOn": "2026-10-25",
                "lines": [
                    {
                        "itemId": item_id,
                        "lotNo": "LOT-RAW-20261025-01",
                        "expectedQty": "100.000",
                        "normalLocationId": normal_loc,
                        "quarantineLocationId": quarantine_loc,
                    }
                ],
            },
        ),
        201,
    )
    notice_id = notice["id"]
    line_id = notice["lines"][0]["id"]

    # 5. 도착 처리
    arrived = _ok(
        _call(
            client,
            created,
            "POST",
            f"/inbound-notices/{notice_id}/arrive",
            {"expectedVersion": notice["version"]},
        )
    )
    assert arrived["status"] == "ARRIVED"

    # 6. 검수 확정 (합격 80, 격리 15, 부족 5)
    inspected = _ok(
        _call(
            client,
            created,
            "POST",
            f"/inbound-notices/{notice_id}/inspect",
            {
                "expectedVersion": arrived["version"],
                "lines": [
                    {
                        "lineId": line_id,
                        "acceptedQty": "80.000",
                        "quarantinedQty": "15.000",
                        "shortageQty": "5.000",
                        "reason": "원자재 입고 검수 차이",
                    }
                ],
            },
        )
    )
    assert inspected["status"] == "INSPECTED"

    # 7. DB에서 wms.lot 생성 확인
    with engine.connect() as c:
        lot_row = (
            c.execute(
                text(
                    "SELECT * FROM wms.lot WHERE workspace_id=:w AND generation_id=:g AND item_id=:item_id AND lot_no=:lot_no"
                ),
                {
                    "w": created["workspaceId"],
                    "g": created["generationId"],
                    "item_id": item_id,
                    "lot_no": "LOT-RAW-20261025-01",
                },
            )
            .mappings()
            .first()
        )
        assert lot_row is not None
        assert lot_row["origin"] == "RECEIPT"
        assert lot_row["status"] == "AVAILABLE"
        assert lot_row["supplier_lot_no"] is None
        assert lot_row["expiry_date"] == lot_row["received_on"] + timedelta(days=45)

    # 8. /wms/lots 엔드포인트 조회 시 현재고 95.000 집계 확인
    lots = _ok(client.get(f"{W}/lots", params={"itemId": item_id}))
    assert len(lots) >= 1
    found_lot = next(l for l in lots if l["lotNo"] == "LOT-RAW-20261025-01")
    assert Decimal(found_lot["qtyOnHand"]) == Decimal("95.000")
    assert found_lot["origin"] == "RECEIPT"
    assert found_lot["status"] == "AVAILABLE"
    assert found_lot["supplierLotNo"] is None

    # 9. 멱등성: 동일 inspect 재호출 시 기존 데이터 반환
    re_inspected = _ok(
        _call(
            client,
            created,
            "POST",
            f"/inbound-notices/{notice_id}/inspect",
            {
                "expectedVersion": arrived["version"],
                "lines": [
                    {
                        "lineId": line_id,
                        "acceptedQty": "80.000",
                        "quarantinedQty": "15.000",
                        "shortageQty": "5.000",
                        "reason": "원자재 입고 검수 차이",
                    }
                ],
            },
        )
    )
    assert re_inspected["id"] == notice_id
