# 주의: `from __future__ import annotations`를 쓰지 않는다. FastAPI가 본문 타입을 실제 클래스로 읽어야 한다.
"""WMS API (/api/v1/wms, FS-024 모듈 설계 8장). 변경 요청은 CSRF와 Idempotency-Key가 필요하다."""

from datetime import date
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, Header, Query
from pydantic import BaseModel

from fs.common.auth import AuthContext, resolve_auth
from fs.common.engine import mutation_key
from fs.common.errors import ApiError
from fs.common.page import Page
from fs.common.scope import seed_ready
from fs.wms import (
    analytics,
    counts,
    issues,
    labels,
    picks,
    plm_parts,
    pop_import,
    receiving,
    reservations,
    scm_policies,
    service,
)
from fs.wms.count_schema import (
    CountOrderCount,
    CountOrderCreate,
    CountStatus,
    PeriodClose,
)
from fs.wms.issue_schema import (
    IssueRequestCancel,
    IssueRequestConfirm,
    IssueRequestCreate,
    IssueRequestStatus,
)
from fs.wms.label_schema import LabelKind, LabelPrint, LabelStatus
from fs.wms.pick_schema import (
    PickOrderCancel,
    PickOrderConfirm,
    PickOrderCreate,
    PickOrderStatus,
)
from fs.wms.receiving_schema import (
    InspectionInput,
    NoticeCreate,
    NoticeKind,
    NoticeStatus,
    NoticeUpdate,
    PutawayComplete,
    ReasonInput,
    SourceLink,
    VersionInput,
)
from fs.wms.reservation_schema import (
    ConsumeShipment,
    ReservationCreate,
    ReservationStatus,
)
from fs.wms.schema import (
    ConversionCreate,
    DocumentCreate,
    DocumentUpdate,
    ItemCreate,
    ItemImport,
    ItemUpdate,
    LocationCreate,
    LocationType,
    LocationUpdate,
    LotCreate,
    LotHoldCreate,
    LotUpdate,
    ManualType,
    PlmImport,
    ScmPolicyImport,
    SourceKind,
    SourceSync,
    WarehouseCreate,
    WarehouseUpdate,
)

router = APIRouter()
Auth = Annotated[AuthContext, Depends(resolve_auth)]
IdempotencyKey = Annotated[str | None, Header(alias="Idempotency-Key")]
CsrfToken = Annotated[str | None, Header(alias="X-CSRF-Token")]
MONTH = r"^[0-9]{4}-(0[1-9]|1[0-2])$"
DocumentType = (
    ManualType
    | SourceKind
    | Literal["WMS_INSPECTION", "PUTAWAY", "PICK", "PRODUCTION_ISSUE", "CYCLE_COUNT"]
    | None
)


# 공통 엔진: CSRF·멱등 키 확인
_mutation = mutation_key


def _values(
    payload: BaseModel, nullable: frozenset[str] = frozenset()
) -> dict[str, Any]:
    values = payload.model_dump(mode="json", exclude_unset=True)
    if any(v is None for k, v in values.items() if k not in nullable):
        raise ApiError(400, "VALIDATION_FAILED", "필수 항목은 null로 비울 수 없습니다.")
    return values


def _data(value: Any) -> dict[str, Any]:
    return {"data": value}


# ---- 대시보드 (W-01) ----
@router.get("/dashboard")
def get_dashboard(
    context: Auth, month: Annotated[str | None, Query(pattern=MONTH)] = None
):
    return _data(service.dashboard(context, month))


# ---- 창고·위치 (W-06) ----
@router.get("/warehouses")
def list_warehouses(context: Auth):
    return _data(service.list_warehouses(context))


@router.post("/warehouses", status_code=201)
def create_warehouse(
    payload: WarehouseCreate,
    context: Auth,
    csrf: CsrfToken = None,
    key: IdempotencyKey = None,
):
    return _data(
        service.create_warehouse(
            context, payload.model_dump(), _mutation(context, csrf, key)
        )
    )


@router.patch("/warehouses/{row_id}")
def update_warehouse(
    row_id: int,
    payload: WarehouseUpdate,
    context: Auth,
    csrf: CsrfToken = None,
    key: IdempotencyKey = None,
):
    return _data(
        service.update_warehouse(
            context, row_id, _values(payload), _mutation(context, csrf, key)
        )
    )


@router.get("/warehouses/{warehouse_id}/locations")
def list_locations(warehouse_id: int, context: Auth):
    return _data(service.list_locations(context, warehouse_id))


@router.post("/warehouses/{warehouse_id}/locations", status_code=201)
def create_location(
    warehouse_id: int,
    payload: LocationCreate,
    context: Auth,
    csrf: CsrfToken = None,
    key: IdempotencyKey = None,
):
    return _data(
        service.create_location(
            context, warehouse_id, payload.model_dump(), _mutation(context, csrf, key)
        )
    )


@router.patch("/locations/{row_id}")
def update_location(
    row_id: int,
    payload: LocationUpdate,
    context: Auth,
    csrf: CsrfToken = None,
    key: IdempotencyKey = None,
):
    return _data(
        service.update_location(
            context, row_id, _values(payload), _mutation(context, csrf, key)
        )
    )


@router.delete("/locations/{row_id}")
def delete_location(
    row_id: int, context: Auth, csrf: CsrfToken = None, key: IdempotencyKey = None
):
    return _data(
        service.delete_location(context, row_id, _mutation(context, csrf, key))
    )


# ---- 품목·단위 (W-07) ----
@router.get("/items")
def list_items(context: Auth):
    return _data(service.list_items(context))


@router.post("/items", status_code=201)
def create_item(
    payload: ItemCreate,
    context: Auth,
    csrf: CsrfToken = None,
    key: IdempotencyKey = None,
):
    return _data(
        service.create_item(
            context, payload.model_dump(), _mutation(context, csrf, key)
        )
    )


NULLABLE_ITEM_FIELDS = frozenset(
    {
        "shelf_life_days",
        "storage_condition",
        "safety_stock",
        "max_stock",
        "abc_class",
        "plm_part_no",
        "plm_revision",
    }
)


@router.patch("/items/{row_id}")
def update_item(
    row_id: int,
    payload: ItemUpdate,
    context: Auth,
    csrf: CsrfToken = None,
    key: IdempotencyKey = None,
):
    return _data(
        service.update_item(
            context,
            row_id,
            _values(payload, nullable=NULLABLE_ITEM_FIELDS),
            _mutation(context, csrf, key),
        )
    )


@router.get("/lookups/mes-items")
def mes_items(context: Auth):
    return _data(service.mes_item_candidates(context))


@router.post("/items/import", status_code=201)
def import_items(
    payload: ItemImport,
    context: Auth,
    csrf: CsrfToken = None,
    key: IdempotencyKey = None,
):
    return _data(
        service.import_items(context, payload.item_codes, _mutation(context, csrf, key))
    )


@router.post("/items/{item_id}/conversions", status_code=201)
def add_conversion(
    item_id: int,
    payload: ConversionCreate,
    context: Auth,
    csrf: CsrfToken = None,
    key: IdempotencyKey = None,
):
    return _data(
        service.add_conversion(
            context, item_id, payload.model_dump(), _mutation(context, csrf, key)
        )
    )


@router.delete("/items/{item_id}/conversions/{conversion_id}")
def delete_conversion(
    item_id: int,
    conversion_id: int,
    context: Auth,
    csrf: CsrfToken = None,
    key: IdempotencyKey = None,
):
    return _data(
        service.delete_conversion(
            context, item_id, conversion_id, _mutation(context, csrf, key)
        )
    )


# ---- LOT·보류 (W-10) ----
@router.get("/lots")
def list_lots(
    context: Auth,
    offset: int = Query(0, ge=0),
    limit: int = Query(50, ge=1, le=200),
    item_id: Annotated[int | None, Query(alias="itemId")] = None,
    lot_no: Annotated[str | None, Query(alias="lotNo", max_length=50)] = None,
    supplier_lot_no: Annotated[
        str | None, Query(alias="supplierLotNo", max_length=50)
    ] = None,
    status: Annotated[str | None, Query()] = None,
    keyword: Annotated[str | None, Query()] = None,
    expired_only: Annotated[bool, Query(alias="expiredOnly")] = False,
):
    page = Page(offset, limit).checked()
    rows, total = service.list_lots(
        context,
        page.offset,
        page.limit,
        {
            "item_id": item_id,
            "lot_no": lot_no,
            "supplier_lot_no": supplier_lot_no,
            "status": status,
            "keyword": keyword,
            "expired_only": expired_only,
        },
    )
    return {
        "data": rows,
        "page": {"offset": page.offset, "limit": page.limit, "total": total},
    }


@router.get("/lots/{row_id}")
def get_lot(row_id: int, context: Auth):
    return _data(service.get_lot(context, row_id))


@router.post("/lots", status_code=201)
def create_lot(
    payload: LotCreate,
    context: Auth,
    csrf: CsrfToken = None,
    key: IdempotencyKey = None,
):
    return _data(
        service.create_lot(context, payload.model_dump(), _mutation(context, csrf, key))
    )


@router.patch("/lots/{row_id}")
def update_lot(
    row_id: int,
    payload: LotUpdate,
    context: Auth,
    csrf: CsrfToken = None,
    key: IdempotencyKey = None,
):
    return _data(
        service.update_lot(
            context,
            row_id,
            _values(payload, nullable=service.NULLABLE_LOT_FIELDS),
            _mutation(context, csrf, key),
        )
    )


@router.post("/lots/{row_id}/hold", status_code=201)
def hold_lot(
    row_id: int,
    payload: LotHoldCreate,
    context: Auth,
    csrf: CsrfToken = None,
    key: IdempotencyKey = None,
):
    return _data(
        service.hold_lot(
            context,
            row_id,
            payload.model_dump(),
            _mutation(context, csrf, key),
        )
    )


@router.post("/lots/{row_id}/release")
def release_lot(
    row_id: int,
    context: Auth,
    csrf: CsrfToken = None,
    key: IdempotencyKey = None,
):
    return _data(
        service.release_lot(
            context,
            row_id,
            _mutation(context, csrf, key),
        )
    )


# ---- 재고 현황·원장 (W-02·W-05) ----
@router.get("/stock")
def get_stock(
    context: Auth,
    item_code: Annotated[str | None, Query(alias="itemCode", max_length=40)] = None,
    warehouse_id: Annotated[int | None, Query(alias="warehouseId")] = None,
    lot_no: Annotated[str | None, Query(alias="lotNo", max_length=50)] = None,
    location_id: Annotated[int | None, Query(alias="locationId", gt=0)] = None,
    location_type: Annotated[LocationType | None, Query(alias="locationType")] = None,
    negative_only: Annotated[bool, Query(alias="negativeOnly")] = False,
    unassigned_only: Annotated[bool, Query(alias="unassignedOnly")] = False,
):
    return _data(
        service.stock(
            context,
            {
                "itemCode": item_code,
                "warehouseId": warehouse_id,
                "lotNo": lot_no,
                "locationId": location_id,
                "locationType": location_type,
                "negativeOnly": negative_only,
                "unassignedOnly": unassigned_only,
            },
        )
    )


@router.get("/moves")
def list_moves(
    context: Auth,
    item_code: Annotated[str | None, Query(alias="itemCode", max_length=40)] = None,
    lot_no: Annotated[str | None, Query(alias="lotNo", max_length=50)] = None,
    warehouse_id: Annotated[int | None, Query(alias="warehouseId")] = None,
    document_type: Annotated[DocumentType, Query(alias="type")] = None,
    from_: Annotated[date | None, Query(alias="from")] = None,
    to: Annotated[date | None, Query()] = None,
):
    return _data(
        service.moves(
            context,
            {
                "itemCode": item_code,
                "lotNo": lot_no,
                "warehouseId": warehouse_id,
                "type": document_type,
                "from": from_,
                "to": to,
            },
        )
    )


# ---- 원천 반영 (W-03) ----
@router.get("/sources")
def list_sources(
    context: Auth,
    kind: SourceKind,
    state: Annotated[str | None, Query(pattern="^(pending|synced|all)$")] = "pending",
):
    return _data(service.list_sources(context, kind, None if state == "all" else state))


@router.post("/sources/sync")
def sync_sources(
    payload: SourceSync,
    context: Auth,
    csrf: CsrfToken = None,
    key: IdempotencyKey = None,
):
    return _data(
        service.sync_sources(
            context, payload.kind, payload.source_keys, _mutation(context, csrf, key)
        )
    )


# ---- 재고 전표 (W-04) ----
@router.get("/documents")
def list_documents(
    context: Auth,
    document_type: Annotated[DocumentType | None, Query(alias="type")] = None,
    status: Annotated[str | None, Query(pattern="^(draft|posted)$")] = None,
    month: Annotated[str | None, Query(pattern=MONTH)] = None,
):
    return _data(
        service.list_documents(
            context, {"type": document_type, "status": status, "month": month}
        )
    )


@router.get("/documents/{doc_id}")
def get_document(doc_id: int, context: Auth):
    return _data(service.get_document(context, doc_id))


@router.post("/documents", status_code=201)
def create_document(
    payload: DocumentCreate,
    context: Auth,
    csrf: CsrfToken = None,
    key: IdempotencyKey = None,
):
    return _data(
        service.create_document(
            context, payload.model_dump(mode="json"), _mutation(context, csrf, key)
        )
    )


@router.patch("/documents/{doc_id}")
def update_document(
    doc_id: int,
    payload: DocumentUpdate,
    context: Auth,
    csrf: CsrfToken = None,
    key: IdempotencyKey = None,
):
    values = _values(payload, frozenset({"reason_code", "note", "document_on"}))
    return _data(
        service.update_document(context, doc_id, values, _mutation(context, csrf, key))
    )


@router.delete("/documents/{doc_id}")
def delete_document(
    doc_id: int, context: Auth, csrf: CsrfToken = None, key: IdempotencyKey = None
):
    return _data(
        service.delete_document(context, doc_id, _mutation(context, csrf, key))
    )


@router.post("/documents/{doc_id}/post")
def post_document(
    doc_id: int, context: Auth, csrf: CsrfToken = None, key: IdempotencyKey = None
):
    return _data(service.post_document(context, doc_id, _mutation(context, csrf, key)))


# ---- 입고 예정·검수 (FS-026b1, TX-W4~W7) ----
@router.get("/inbound-notices")
def list_inbound_notices(
    context: Auth,
    status: NoticeStatus | None = None,
    warehouse_id: Annotated[int | None, Query(alias="warehouseId", gt=0)] = None,
    notice_kind: Annotated[NoticeKind | None, Query(alias="noticeKind")] = None,
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(alias="pageSize", ge=1, le=100)] = 50,
    expected_from: Annotated[date | None, Query(alias="expectedFrom")] = None,
    expected_to: Annotated[date | None, Query(alias="expectedTo")] = None,
):
    return _data(
        receiving.list_notices(
            context,
            status,
            warehouse_id,
            notice_kind,
            page,
            page_size,
            expected_from,
            expected_to,
        )
    )


@router.get("/transport-arrivals")
def list_transport_arrivals(context: Auth):
    """W-08 조달 차량 도착(DSN-23 Q6). TMS가 꺼져 있으면 sourceOff='tms'."""
    return _data(receiving.transport_arrivals(context))


@router.get("/inbound-notices/{row_id}")
def get_inbound_notice(row_id: int, context: Auth):
    return _data(receiving.get_notice(context, row_id))


@router.post("/inbound-notices", status_code=201)
def create_inbound_notice(
    payload: NoticeCreate,
    context: Auth,
    csrf: CsrfToken = None,
    key: IdempotencyKey = None,
):
    return _data(
        receiving.create_notice(
            context, payload.model_dump(mode="json"), _mutation(context, csrf, key)
        )
    )


@router.patch("/inbound-notices/{row_id}")
def update_inbound_notice(
    row_id: int,
    payload: NoticeUpdate,
    context: Auth,
    csrf: CsrfToken = None,
    key: IdempotencyKey = None,
):
    return _data(
        receiving.update_notice(
            context,
            row_id,
            payload.model_dump(mode="json"),
            _mutation(context, csrf, key),
        )
    )


@router.post("/inbound-notices/{row_id}/source-link")
def inbound_link_source(
    row_id: int,
    payload: SourceLink,
    context: Auth,
    csrf: CsrfToken = None,
    key: IdempotencyKey = None,
):
    return _data(
        receiving.link_source(
            context,
            row_id,
            payload.model_dump(mode="json"),
            _mutation(context, csrf, key),
        )
    )


@router.post("/inbound-notices/{row_id}/source-unlink")
def inbound_unlink_source(
    row_id: int,
    payload: ReasonInput,
    context: Auth,
    csrf: CsrfToken = None,
    key: IdempotencyKey = None,
):
    return _data(
        receiving.unlink_source(
            context,
            row_id,
            payload.model_dump(mode="json"),
            _mutation(context, csrf, key),
        )
    )


@router.post("/inbound-notices/{row_id}/arrive")
def inbound_arrive(
    row_id: int,
    payload: VersionInput,
    context: Auth,
    csrf: CsrfToken = None,
    key: IdempotencyKey = None,
):
    return _data(
        receiving.arrive(
            context,
            row_id,
            payload.model_dump(mode="json"),
            _mutation(context, csrf, key),
        )
    )


@router.post("/inbound-notices/{row_id}/cancel")
def inbound_cancel(
    row_id: int,
    payload: ReasonInput,
    context: Auth,
    csrf: CsrfToken = None,
    key: IdempotencyKey = None,
):
    return _data(
        receiving.cancel(
            context,
            row_id,
            payload.model_dump(mode="json"),
            _mutation(context, csrf, key),
        )
    )


@router.post("/inbound-notices/{row_id}/inspect")
def inbound_inspect_notice(
    row_id: int,
    payload: InspectionInput,
    context: Auth,
    csrf: CsrfToken = None,
    key: IdempotencyKey = None,
):
    return _data(
        receiving.inspect_notice(
            context,
            row_id,
            payload.model_dump(mode="json"),
            _mutation(context, csrf, key),
        )
    )


# ---- FS-026b2 reservations (TX-W8~W9) ----
@router.get("/reservations")
def list_reservations(
    context: Auth,
    status: ReservationStatus | None = None,
    item_code: Annotated[str | None, Query(alias="itemCode", max_length=40)] = None,
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(alias="pageSize", ge=1, le=100)] = 50,
    shortage_only: Annotated[bool, Query(alias="shortageOnly")] = False,
):
    return _data(
        reservations.list_reservations(
            context, status, item_code, page, page_size, shortage_only
        )
    )


@router.get("/reservations/{row_id}")
def get_reservation(row_id: int, context: Auth):
    return _data(reservations.get_reservation(context, row_id))


@router.post("/reservations", status_code=201)
def create_reservation(
    payload: ReservationCreate,
    context: Auth,
    csrf: CsrfToken = None,
    key: IdempotencyKey = None,
):
    return _data(
        reservations.create_reservation(
            context, payload.model_dump(mode="json"), _mutation(context, csrf, key)
        )
    )


@router.post("/reservations/{row_id}/release")
def release_reservation(
    row_id: int,
    payload: ReasonInput,
    context: Auth,
    csrf: CsrfToken = None,
    key: IdempotencyKey = None,
):
    return _data(
        reservations.release(
            context,
            row_id,
            payload.model_dump(mode="json"),
            _mutation(context, csrf, key),
        )
    )


@router.post("/reservations/{row_id}/consume-shipment")
def consume_reservation(
    row_id: int,
    payload: ConsumeShipment,
    context: Auth,
    csrf: CsrfToken = None,
    key: IdempotencyKey = None,
):
    return _data(
        reservations.consume(
            context,
            row_id,
            payload.model_dump(mode="json"),
            _mutation(context, csrf, key),
        )
    )


@router.get("/reservation-sources")
def reservation_sources(context: Auth):
    return _data(reservations.sources(context))


@router.get("/reservations/{row_id}/shipment-preview")
def reservation_preview(
    row_id: int,
    context: Auth,
    source_key: Annotated[
        str, Query(alias="sourceKey", pattern=r"^ERP:SHIPMENT:.+$", max_length=100)
    ],
):
    return _data(reservations.shipment_preview(context, row_id, source_key))


# ---- 적치 작업 (W-11) ----
PutawayTaskStatus = Literal["OPEN", "DONE", "CANCELLED"]


@router.get("/putaway-tasks")
def list_putaway_tasks(
    context: Auth,
    status: PutawayTaskStatus | None = None,
    warehouse_id: Annotated[int | None, Query(alias="warehouseId")] = None,
    item_id: Annotated[int | None, Query(alias="itemId")] = None,
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(alias="pageSize", ge=1, le=100)] = 50,
):
    return _data(
        receiving.list_putaway_tasks(
            context, status, warehouse_id, item_id, page, page_size
        )
    )


@router.post("/putaway-tasks/{row_id}/complete")
def complete_putaway_task(
    row_id: int,
    payload: PutawayComplete,
    context: Auth,
    csrf: CsrfToken = None,
    key: IdempotencyKey = None,
):
    return _data(
        receiving.complete_putaway_task(
            context,
            row_id,
            payload.model_dump(mode="json"),
            _mutation(context, csrf, key),
        )
    )


@router.post("/putaway-tasks/{row_id}/cancel")
def cancel_putaway_task(
    row_id: int,
    context: Auth,
    csrf: CsrfToken = None,
    key: IdempotencyKey = None,
):
    return _data(
        receiving.cancel_putaway_task(
            context,
            row_id,
            _mutation(context, csrf, key),
        )
    )


# ---- 피킹 지시 (W-12) ----
@router.get("/pick-orders")
def list_pick_orders(
    context: Auth,
    status: PickOrderStatus | None = None,
    warehouse_id: Annotated[int | None, Query(alias="warehouseId", gt=0)] = None,
    reservation_id: Annotated[int | None, Query(alias="reservationId", gt=0)] = None,
    item_code: Annotated[str | None, Query(alias="itemCode", max_length=40)] = None,
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(alias="pageSize", ge=1, le=100)] = 50,
):
    return _data(
        picks.list_pick_orders(
            context,
            status,
            warehouse_id,
            reservation_id,
            item_code,
            page,
            page_size,
        )
    )


@router.get("/pick-orders/{row_id}")
def get_pick_order(row_id: int, context: Auth):
    return _data(picks.get_pick_order(context, row_id))


@router.post("/pick-orders", status_code=201)
def create_pick_order(
    payload: PickOrderCreate,
    context: Auth,
    csrf: CsrfToken = None,
    key: IdempotencyKey = None,
):
    return _data(
        picks.create_pick_order(
            context,
            payload.model_dump(mode="json"),
            _mutation(context, csrf, key),
        )
    )


@router.post("/pick-orders/{row_id}/confirm")
def confirm_pick_order(
    row_id: int,
    payload: PickOrderConfirm,
    context: Auth,
    csrf: CsrfToken = None,
    key: IdempotencyKey = None,
):
    return _data(
        picks.confirm_pick_order(
            context,
            row_id,
            payload.model_dump(mode="json"),
            _mutation(context, csrf, key),
        )
    )


@router.post("/pick-orders/{row_id}/cancel")
def cancel_pick_order(
    row_id: int,
    payload: PickOrderCancel,
    context: Auth,
    csrf: CsrfToken = None,
    key: IdempotencyKey = None,
):
    return _data(
        picks.cancel_pick_order(
            context,
            row_id,
            payload.model_dump(mode="json"),
            _mutation(context, csrf, key),
        )
    )


# ---- 생산 불출 (W-13) ----
@router.get("/issue-requests")
def list_issue_requests(
    context: Auth,
    status: IssueRequestStatus | None = None,
    warehouse_id: Annotated[int | None, Query(alias="warehouseId", gt=0)] = None,
    work_order_no: Annotated[
        str | None, Query(alias="workOrderNo", max_length=40)
    ] = None,
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(alias="pageSize", ge=1, le=100)] = 50,
):
    return _data(
        issues.list_issue_requests(
            context, status, warehouse_id, work_order_no, page, page_size
        )
    )


@router.get("/issue-requests/{row_id}")
def get_issue_request(row_id: int, context: Auth):
    return _data(issues.get_issue_request(context, row_id))


@router.post("/issue-requests", status_code=201)
def create_issue_request(
    payload: IssueRequestCreate,
    context: Auth,
    csrf: CsrfToken = None,
    key: IdempotencyKey = None,
):
    return _data(
        issues.create_issue_request(
            context, payload.model_dump(mode="json"), _mutation(context, csrf, key)
        )
    )


@router.post("/issue-requests/{row_id}/confirm")
def confirm_issue_request(
    row_id: int,
    payload: IssueRequestConfirm,
    context: Auth,
    csrf: CsrfToken = None,
    key: IdempotencyKey = None,
):
    return _data(
        issues.confirm_issue_request(
            context,
            row_id,
            payload.model_dump(mode="json"),
            _mutation(context, csrf, key),
        )
    )


@router.post("/issue-requests/{row_id}/cancel")
def cancel_issue_request(
    row_id: int,
    payload: IssueRequestCancel,
    context: Auth,
    csrf: CsrfToken = None,
    key: IdempotencyKey = None,
):
    return _data(
        issues.cancel_issue_request(
            context,
            row_id,
            payload.model_dump(mode="json"),
            _mutation(context, csrf, key),
        )
    )


# ---- 재고 실사 (W-14) · 재고 마감 (W-15) ----
@router.get("/count-orders")
def list_count_orders(
    context: Auth,
    status: CountStatus | None = None,
    warehouse_id: Annotated[int | None, Query(alias="warehouseId", gt=0)] = None,
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(alias="pageSize", ge=1, le=100)] = 50,
):
    return _data(
        counts.list_count_orders(context, status, warehouse_id, page, page_size)
    )


@router.get("/count-orders/{row_id}")
def get_count_order(row_id: int, context: Auth):
    return _data(counts.get_count_order(context, row_id))


@router.post("/count-orders", status_code=201)
def create_count_order(
    payload: CountOrderCreate,
    context: Auth,
    csrf: CsrfToken = None,
    key: IdempotencyKey = None,
):
    return _data(
        counts.create_count_order(
            context, payload.model_dump(mode="json"), _mutation(context, csrf, key)
        )
    )


@router.post("/count-orders/{row_id}/count")
def count_lines(
    row_id: int,
    payload: CountOrderCount,
    context: Auth,
    csrf: CsrfToken = None,
    key: IdempotencyKey = None,
):
    return _data(
        counts.count_lines(
            context,
            row_id,
            payload.model_dump(mode="json"),
            _mutation(context, csrf, key),
        )
    )


@router.post("/count-orders/{row_id}/adjust")
def adjust_count_order(
    row_id: int, context: Auth, csrf: CsrfToken = None, key: IdempotencyKey = None
):
    return _data(
        counts.adjust_count_order(context, row_id, {}, _mutation(context, csrf, key))
    )


@router.post("/count-orders/{row_id}/cancel")
def cancel_count_order(
    row_id: int, context: Auth, csrf: CsrfToken = None, key: IdempotencyKey = None
):
    return _data(
        counts.cancel_count_order(context, row_id, {}, _mutation(context, csrf, key))
    )


@router.get("/stock-periods")
def list_periods(context: Auth):
    return _data(counts.list_periods(context))


@router.post("/stock-periods/close")
def close_period(
    payload: PeriodClose,
    context: Auth,
    csrf: CsrfToken = None,
    key: IdempotencyKey = None,
):
    return _data(
        counts.close_period(
            context, payload.model_dump(mode="json"), _mutation(context, csrf, key)
        )
    )


@router.post("/stock-periods/reopen")
def reopen_period(
    payload: PeriodClose,
    context: Auth,
    csrf: CsrfToken = None,
    key: IdempotencyKey = None,
):
    return _data(
        counts.reopen_period(
            context, payload.model_dump(mode="json"), _mutation(context, csrf, key)
        )
    )


# ---- 라벨 출력 (W-17) ----
@router.get("/labels")
def list_labels(
    context: Auth,
    label_kind: Annotated[LabelKind | None, Query(alias="labelKind")] = None,
    status: LabelStatus | None = None,
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(alias="pageSize", ge=1, le=100)] = 50,
):
    return _data(labels.list_labels(context, label_kind, status, page, page_size))


@router.post("/labels", status_code=201)
def print_label(
    payload: LabelPrint,
    context: Auth,
    csrf: CsrfToken = None,
    key: IdempotencyKey = None,
):
    return _data(
        labels.print_label(
            context, payload.model_dump(mode="json"), _mutation(context, csrf, key)
        )
    )


# ---- 재고 수불부 (W-18) · 재고 분석 (W-19) · 위치 점유 (W-20) ----
@router.get("/ledger")
def stock_ledger(
    context: Auth,
    month: Annotated[str | None, Query(pattern=MONTH)] = None,
    warehouse_id: Annotated[int | None, Query(alias="warehouseId", gt=0)] = None,
    item_id: Annotated[int | None, Query(alias="itemId", gt=0)] = None,
):
    return _data(analytics.ledger(context, month, warehouse_id, item_id))


@router.get("/analysis")
def stock_analysis(
    context: Auth,
    warehouse_id: Annotated[int | None, Query(alias="warehouseId", gt=0)] = None,
):
    return _data(analytics.analysis(context, warehouse_id))


@router.get("/occupancy")
def location_occupancy(
    context: Auth,
    warehouse_id: Annotated[int | None, Query(alias="warehouseId", gt=0)] = None,
):
    return _data(analytics.occupancy(context, warehouse_id))


# ---- W-16 POP 가져오기 현황 ----
@router.get("/pop-imports")
def list_pop_imports(context: Auth) -> dict[str, object]:
    return {"data": pop_import.list_imports(context)}


@router.post("/pop-imports")
def run_pop_import(
    context: Auth,
    key: IdempotencyKey = None,
    csrf: CsrfToken = None,
) -> dict[str, object]:
    """POP 미반영 입력을 지금 가져온다. WMS 규칙으로 다시 검증해 반영하거나 거부한다."""
    return {"data": pop_import.run_import(context, _mutation(context, csrf, key))}


# ---- PLM에서 가져오기 (W-07, DSN-24 Q1) ----
@router.get("/plm-candidates")
def list_plm_candidates(context: Auth):
    """PLM 배포 품목. PLM이 꺼져 있으면 sourceOff='plm'."""
    return {"data": plm_parts.plm_candidates(context)}


@router.post("/plm-imports")
def post_plm_import(
    payload: PlmImport,
    context: Auth,
    idempotency_key: IdempotencyKey = None,
    x_csrf_token: CsrfToken = None,
):
    key = mutation_key(context, x_csrf_token, idempotency_key)
    return {"data": plm_parts.import_parts(context, payload.part_nos, key)}


# ---- SCM에서 가져오기 (W-03, DSN-26 Q5) ----
# 반대 방향 연계라 SCM을 깨운다 — 한 번도 열지 않았으면 "SCM을 꺼 뒀다"고 거짓말한다(W0-1).
@router.get("/scm-policies", dependencies=[Depends(seed_ready("scm"))])
def list_scm_policies(context: Auth):
    """SCM이 제안한 안전재고. SCM이 꺼져 있으면 sourceOff='scm'."""
    return {"data": scm_policies.policy_candidates(context)}


@router.post("/scm-policy-imports", dependencies=[Depends(seed_ready("scm"))])
def post_scm_policy_import(
    payload: ScmPolicyImport,
    context: Auth,
    idempotency_key: IdempotencyKey = None,
    x_csrf_token: CsrfToken = None,
):
    key = mutation_key(context, x_csrf_token, idempotency_key)
    return {"data": scm_policies.import_policies(context, payload.codes, key)}
