# 주의: 이 모듈은 `from __future__ import annotations`를 쓰지 않는다.
# _register가 만드는 엔드포인트의 본문 타입(payload)을 FastAPI가 실제 클래스로 읽어야 한다.
from collections.abc import Callable
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Header, Response
from pydantic import BaseModel

from fs.common.auth import AuthContext, resolve_auth
from fs.common.engine import mutation_key
from fs.common.errors import ApiError
from fs.common.page import Page
from fs.common.scope import seed_ready
from fs.mes import (
    dashboard,
    execution,
    masters,
    packing,
    planning,
    plm_parts,
    pop_import,
    scm_plan,
    service,
)
from fs.mes import repository as repo
from fs.mes.repository import Master
from fs.mes.schema import (
    BomCreate,
    BomLines,
    BomRevise,
    BomSubstitutes,
    ConversionCreate,
    ConversionUpdate,
    DefectCodeCreate,
    DefectCodeUpdate,
    EquipmentCreate,
    EquipmentUpdate,
    ExecutionResult,
    ExecutionStart,
    InspectionItemCreate,
    InspectionItemUpdate,
    IssueCreate,
    ItemCreate,
    ItemUpdate,
    LabelTemplateCreate,
    LabelTemplateUpdate,
    LocationCreate,
    LocationUpdate,
    MemberSet,
    OrderCancel,
    OrderCreate,
    OrderUpdate,
    PlanCreate,
    PlanLines,
    PlanUpdate,
    PlmBomImport,
    PlmImport,
    ProcessCreate,
    ProcessUpdate,
    ReasonCodeCreate,
    ReasonCodeUpdate,
    ReceiptCreate,
    RouteCreate,
    RouteSteps,
    ShiftCreate,
    ShiftUpdate,
    SiteCreate,
    SiteUpdate,
    UnitCreate,
    UnitParent,
    WorkerCreate,
    WorkerUpdate,
)

router = APIRouter()
Auth = Annotated[AuthContext, Depends(resolve_auth)]
IdempotencyKey = Annotated[str | None, Header(alias="Idempotency-Key")]
CsrfToken = Annotated[str | None, Header(alias="X-CSRF-Token")]


# 공통 엔진: CSRF·멱등 키 확인
_mutation = mutation_key


def _values(
    payload: BaseModel, nullable: frozenset[str], *, full: bool = False
) -> dict[str, Any]:
    """수정은 보낸 칸만, 등록(full)은 적지 않은 칸의 기본값까지 보낸다(DB 기본값이 없는 칸이 있다)."""
    values = payload.model_dump(exclude_unset=not full)
    if any(v is None for k, v in values.items() if k not in nullable):
        raise ApiError(400, "VALIDATION_FAILED", "필수 항목은 null로 비울 수 없습니다.")
    return values


def _register(
    path: str,
    master: Master,
    label: str,
    create_model: type[BaseModel],
    update_model: type[BaseModel],
    check: service.Check,
    nullable: frozenset[str] = frozenset(),
    listing: Callable[[AuthContext], list[dict[str, Any]]] | None = None,
    after=None,
    before=None,
) -> None:
    """기준정보 한 종류의 목록·단건·등록·수정·삭제 엔드포인트를 등록한다."""

    @router.get(path, name=f"list {path}")
    def list_(context: Auth) -> dict[str, object]:
        rows = listing(context) if listing else service.list_rows(context, master)
        return {"data": rows}

    @router.get(f"{path}/{{row_id}}", name=f"get {path}")
    def get_(context: Auth, row_id: int) -> dict[str, object]:
        return {"data": service.get_row(context, master, row_id, label)}

    @router.post(path, status_code=201, name=f"create {path}")
    def create_(
        payload: create_model,  # type: ignore[valid-type]
        context: Auth,
        idempotency_key: IdempotencyKey = None,
        x_csrf_token: CsrfToken = None,
    ) -> dict[str, object]:
        key = _mutation(context, x_csrf_token, idempotency_key)
        return {
            "data": service.create(
                context, master, payload.model_dump(), key, check, after
            )
        }

    @router.patch(f"{path}/{{row_id}}", name=f"update {path}")
    def update_(
        row_id: int,
        payload: update_model,  # type: ignore[valid-type]
        context: Auth,
        idempotency_key: IdempotencyKey = None,
        x_csrf_token: CsrfToken = None,
    ) -> dict[str, object]:
        key = _mutation(context, x_csrf_token, idempotency_key)
        values = _values(payload, nullable)
        return {
            "data": service.update(
                context, master, row_id, values, key, check, label, after
            )
        }

    @router.delete(f"{path}/{{row_id}}", status_code=204, name=f"delete {path}")
    def delete_(
        row_id: int,
        context: Auth,
        idempotency_key: IdempotencyKey = None,
        x_csrf_token: CsrfToken = None,
    ) -> Response:
        key = _mutation(context, x_csrf_token, idempotency_key)
        service.delete(
            context, master, row_id, key, label, before(row_id) if before else None
        )
        return Response(status_code=204)


_register("/sites", repo.SITE, "사업장", SiteCreate, SiteUpdate, service.check_site)
_register(
    "/locations",
    repo.LOCATION,
    "공간",
    LocationCreate,
    LocationUpdate,
    service.check_location,
    nullable=frozenset({"parent_location_id"}),
)
_register(
    "/equipments",
    repo.EQUIPMENT,
    "설비",
    EquipmentCreate,
    EquipmentUpdate,
    service.check_equipment,
)
_register(
    "/items",
    repo.ITEM,
    "품목",
    ItemCreate,
    ItemUpdate,
    service.check_item,
    # 상세·관리·포장 칸은 비울 수 있다(F12·F13·F17).
    nullable=frozenset(
        {
            "spec",
            "drawing_no",
            "revision",
            "item_group",
            "material",
            "color",
            "unit_weight_kg",
            "customer_part_no",
            "shelf_life_days",
            "default_warehouse_code",
            "box_qty",
            "boxes_per_pallet",
        }
    ),
    listing=service.items_with_conversions,
)
_register(
    "/processes",
    repo.PROCESS,
    "공정",
    ProcessCreate,
    ProcessUpdate,
    service.check_process,
    listing=service.processes_with_equipment,
    after=service.save_process_equipment,
    before=service.delete_process_links,
)


# 단위 환산은 품목 아래에 둔다(/items/{id}/conversions).
@router.post("/items/{item_id}/conversions", status_code=201)
def post_conversion(
    item_id: int,
    payload: ConversionCreate,
    context: Auth,
    idempotency_key: IdempotencyKey = None,
    x_csrf_token: CsrfToken = None,
) -> dict[str, object]:
    key = _mutation(context, x_csrf_token, idempotency_key)
    return {
        "data": service.create(
            context,
            repo.CONVERSION,
            payload.model_dump(),
            key,
            service.conversion_check(item_id),
        )
    }


@router.patch("/items/{item_id}/conversions/{row_id}")
def patch_conversion(
    item_id: int,
    row_id: int,
    payload: ConversionUpdate,
    context: Auth,
    idempotency_key: IdempotencyKey = None,
    x_csrf_token: CsrfToken = None,
) -> dict[str, object]:
    key = _mutation(context, x_csrf_token, idempotency_key)
    return {
        "data": service.update(
            context,
            repo.CONVERSION,
            row_id,
            _values(payload, frozenset()),
            key,
            service.conversion_check(item_id),
            "단위 환산",
        )
    }


@router.delete("/items/{item_id}/conversions/{row_id}", status_code=204)
def delete_conversion(
    item_id: int,
    row_id: int,
    context: Auth,
    idempotency_key: IdempotencyKey = None,
    x_csrf_token: CsrfToken = None,
) -> Response:
    key = _mutation(context, x_csrf_token, idempotency_key)
    service.delete(
        context,
        repo.CONVERSION,
        row_id,
        key,
        "단위 환산",
        service.conversion_owner(item_id, row_id),
    )
    return Response(status_code=204)


# ---- M-14 공정 경로 · M-15 BOM: 버전(초안 → 게시 → 폐기) ----
def _transition_endpoint(v: service.Versioned, target: str):
    # target은 클로저로 고정한다. 함수 인자로 두면 FastAPI가 쿼리 파라미터로 받는다.
    def change(
        row_id: int,
        context: Auth,
        idempotency_key: IdempotencyKey = None,
        x_csrf_token: CsrfToken = None,
    ) -> dict[str, object]:
        key = _mutation(context, x_csrf_token, idempotency_key)
        return {"data": service.transition(context, v, row_id, target, key)}

    return change


def _versions(path: str, v: service.Versioned, create_model: type[BaseModel]) -> None:
    @router.get(path, name=f"list {path}")
    def list_(context: Auth) -> dict[str, object]:
        return {"data": service.list_versions(context, v)}

    @router.post(path, status_code=201, name=f"create {path}")
    def create_(
        payload: create_model,  # type: ignore[valid-type]
        context: Auth,
        idempotency_key: IdempotencyKey = None,
        x_csrf_token: CsrfToken = None,
    ) -> dict[str, object]:
        key = _mutation(context, x_csrf_token, idempotency_key)
        return {"data": service.create_version(context, v, payload.model_dump(), key)}

    router.post(f"{path}/{{row_id}}/publish", name=f"publish {path}")(
        _transition_endpoint(v, "published")
    )
    router.post(f"{path}/{{row_id}}/retire", name=f"retire {path}")(
        _transition_endpoint(v, "retired")
    )

    @router.delete(f"{path}/{{row_id}}", status_code=204, name=f"delete {path}")
    def delete_(
        row_id: int,
        context: Auth,
        idempotency_key: IdempotencyKey = None,
        x_csrf_token: CsrfToken = None,
    ) -> Response:
        key = _mutation(context, x_csrf_token, idempotency_key)
        service.delete_version(context, v, row_id, key)
        return Response(status_code=204)


_versions("/routes", service.ROUTES, RouteCreate)
_versions("/boms", service.BOMS, BomCreate)


@router.post("/routes/{row_id}/revise", status_code=201)
def revise_route(
    row_id: int,
    context: Auth,
    idempotency_key: IdempotencyKey = None,
    x_csrf_token: CsrfToken = None,
) -> dict[str, object]:
    key = _mutation(context, x_csrf_token, idempotency_key)
    return {"data": service.revise_version(context, service.ROUTES, row_id, {}, key)}


@router.post("/boms/{row_id}/revise", status_code=201)
def revise_bom(
    row_id: int,
    payload: BomRevise,
    context: Auth,
    idempotency_key: IdempotencyKey = None,
    x_csrf_token: CsrfToken = None,
) -> dict[str, object]:
    key = _mutation(context, x_csrf_token, idempotency_key)
    return {
        "data": service.revise_version(
            context, service.BOMS, row_id, payload.model_dump(), key
        )
    }


@router.put("/routes/{row_id}/steps")
def put_steps(
    row_id: int,
    payload: RouteSteps,
    context: Auth,
    idempotency_key: IdempotencyKey = None,
    x_csrf_token: CsrfToken = None,
) -> dict[str, object]:
    key = _mutation(context, x_csrf_token, idempotency_key)
    rows = [step.model_dump() for step in payload.steps]
    return {
        "data": service.set_children(
            context, service.ROUTES, row_id, rows, key, service.validate_steps
        )
    }


@router.put("/boms/{row_id}/lines")
def put_lines(
    row_id: int,
    payload: BomLines,
    context: Auth,
    idempotency_key: IdempotencyKey = None,
    x_csrf_token: CsrfToken = None,
) -> dict[str, object]:
    key = _mutation(context, x_csrf_token, idempotency_key)
    rows = [line.model_dump() for line in payload.lines]
    return {"data": service.set_bom_lines(context, row_id, rows, key)}


@router.get("/boms/{row_id}/lines/{line_id}/substitutes")
def list_substitutes(
    row_id: int,
    line_id: int,
    context: Auth,
) -> dict[str, object]:
    return {"data": service.list_substitutes(context, row_id, line_id)}


@router.put("/boms/{row_id}/lines/{line_id}/substitutes")
def put_substitutes(
    row_id: int,
    line_id: int,
    payload: BomSubstitutes,
    context: Auth,
    idempotency_key: IdempotencyKey = None,
    x_csrf_token: CsrfToken = None,
) -> dict[str, object]:
    key = _mutation(context, x_csrf_token, idempotency_key)
    rows = [sub.model_dump() for sub in payload.substitutes]
    return {"data": service.set_substitutes(context, row_id, line_id, rows, key)}


# ---- M-02 생산계획 ----
@router.get("/production-plans")
def list_plans(context: Auth) -> dict[str, object]:
    return {"data": planning.list_plans(context)}


@router.post("/production-plans", status_code=201)
def post_plan(
    payload: PlanCreate,
    context: Auth,
    idempotency_key: IdempotencyKey = None,
    x_csrf_token: CsrfToken = None,
) -> dict[str, object]:
    key = _mutation(context, x_csrf_token, idempotency_key)
    return {"data": planning.create_plan(context, payload.model_dump(), key)}


@router.patch("/production-plans/{plan_id}")
def patch_plan(
    plan_id: int,
    payload: PlanUpdate,
    context: Auth,
    idempotency_key: IdempotencyKey = None,
    x_csrf_token: CsrfToken = None,
) -> dict[str, object]:
    key = _mutation(context, x_csrf_token, idempotency_key)
    values = _values(payload, frozenset({"sales_plan_code"}))
    return {"data": planning.update_plan(context, plan_id, values, key)}


@router.put("/production-plans/{plan_id}/lines")
def put_plan_lines(
    plan_id: int,
    payload: PlanLines,
    context: Auth,
    idempotency_key: IdempotencyKey = None,
    x_csrf_token: CsrfToken = None,
) -> dict[str, object]:
    key = _mutation(context, x_csrf_token, idempotency_key)
    lines = [line.model_dump() for line in payload.lines]
    return {"data": planning.set_plan_lines(context, plan_id, lines, key)}


@router.post("/production-plans/{plan_id}/confirm")
def confirm_plan(
    plan_id: int,
    context: Auth,
    idempotency_key: IdempotencyKey = None,
    x_csrf_token: CsrfToken = None,
) -> dict[str, object]:
    key = _mutation(context, x_csrf_token, idempotency_key)
    return {"data": planning.confirm_plan(context, plan_id, key)}


@router.delete("/production-plans/{plan_id}", status_code=204)
def delete_plan(
    plan_id: int,
    context: Auth,
    idempotency_key: IdempotencyKey = None,
    x_csrf_token: CsrfToken = None,
) -> Response:
    key = _mutation(context, x_csrf_token, idempotency_key)
    planning.delete_plan(context, plan_id, key)
    return Response(status_code=204)


# ---- M-03 작업지시 ----
@router.get("/work-orders")
def list_orders(context: Auth) -> dict[str, object]:
    return {"data": planning.list_orders(context)}


@router.post("/work-orders", status_code=201)
def post_order(
    payload: OrderCreate,
    context: Auth,
    idempotency_key: IdempotencyKey = None,
    x_csrf_token: CsrfToken = None,
) -> dict[str, object]:
    key = _mutation(context, x_csrf_token, idempotency_key)
    return {
        "data": planning.create_order(context, payload.model_dump(mode="json"), key)
    }


@router.patch("/work-orders/{order_id}")
def patch_order(
    order_id: int,
    payload: OrderUpdate,
    context: Auth,
    idempotency_key: IdempotencyKey = None,
    x_csrf_token: CsrfToken = None,
) -> dict[str, object]:
    key = _mutation(context, x_csrf_token, idempotency_key)
    # 날짜는 JSON 문자열로 받아 멱등 해시·영수증에 그대로 쓴다(DB가 date로 바꾼다).
    values = payload.model_dump(mode="json", exclude_unset=True)
    if any(v is None for k, v in values.items() if k != "bom_version_id"):
        raise ApiError(400, "VALIDATION_FAILED", "필수 항목은 null로 비울 수 없습니다.")
    return {"data": planning.update_order(context, order_id, values, key)}


@router.post("/work-orders/{order_id}/release")
def release_order(
    order_id: int,
    context: Auth,
    idempotency_key: IdempotencyKey = None,
    x_csrf_token: CsrfToken = None,
) -> dict[str, object]:
    key = _mutation(context, x_csrf_token, idempotency_key)
    return {"data": planning.release_order(context, order_id, key)}


@router.post("/work-orders/{order_id}/cancel")
def cancel_order(
    order_id: int,
    payload: OrderCancel,
    context: Auth,
    idempotency_key: IdempotencyKey = None,
    x_csrf_token: CsrfToken = None,
) -> dict[str, object]:
    key = _mutation(context, x_csrf_token, idempotency_key)
    reason = payload.cancel_reason.strip()
    if not reason:
        raise ApiError(
            400,
            "VALIDATION_FAILED",
            "입력값을 확인해 주세요.",
            {"fields": {"cancelReason": "취소 사유를 입력하세요."}},
        )
    return {"data": planning.cancel_order(context, order_id, reason, key)}


@router.post("/work-orders/{order_id}/lot", status_code=201)
def post_order_lot(
    order_id: int,
    context: Auth,
    idempotency_key: IdempotencyKey = None,
    x_csrf_token: CsrfToken = None,
) -> dict[str, object]:
    key = _mutation(context, x_csrf_token, idempotency_key)
    return {"data": planning.create_missing_lot(context, order_id, key)}


# ---- M-04 LOT 현황 · M-05 공정 실행 ----
@router.get("/lots")
def list_lots(context: Auth) -> dict[str, object]:
    return {"data": execution.list_lots(context)}


@router.get("/lots/{lot_id}")
def get_lot(context: Auth, lot_id: int) -> dict[str, object]:
    return {"data": execution.get_lot(context, lot_id)}


@router.get("/executions")
def list_running(context: Auth) -> dict[str, object]:
    return {"data": execution.list_running(context)}


@router.post("/lots/{lot_id}/executions", status_code=201)
def start_execution(
    lot_id: int,
    payload: ExecutionStart,
    context: Auth,
    idempotency_key: IdempotencyKey = None,
    x_csrf_token: CsrfToken = None,
) -> dict[str, object]:
    key = _mutation(context, x_csrf_token, idempotency_key)
    return {"data": execution.start(context, lot_id, payload.model_dump(), key)}


@router.post("/executions/{execution_id}/result")
def confirm_result(
    execution_id: int,
    payload: ExecutionResult,
    context: Auth,
    idempotency_key: IdempotencyKey = None,
    x_csrf_token: CsrfToken = None,
) -> dict[str, object]:
    key = _mutation(context, x_csrf_token, idempotency_key)
    return {
        "data": execution.confirm_result(
            context, execution_id, payload.model_dump(), key
        )
    }


# ---- M-06 자재 투입 · M-07 실적 ----
@router.get("/executions/{execution_id}/bom-requirement")
def get_bom_requirement(context: Auth, execution_id: int) -> dict[str, object]:
    return {"data": execution.bom_requirement(context, execution_id)}


@router.get("/executions/{execution_id}/material-issues")
def list_issues(context: Auth, execution_id: int) -> dict[str, object]:
    return {"data": execution.list_issues(context, execution_id)}


@router.post("/executions/{execution_id}/material-issues", status_code=201)
def post_issue(
    execution_id: int,
    payload: IssueCreate,
    context: Auth,
    idempotency_key: IdempotencyKey = None,
    x_csrf_token: CsrfToken = None,
) -> dict[str, object]:
    key = _mutation(context, x_csrf_token, idempotency_key)
    return {
        "data": execution.add_issue(context, execution_id, payload.model_dump(), key)
    }


@router.delete("/executions/{execution_id}/material-issues/{issue_id}", status_code=204)
def delete_issue(
    execution_id: int,
    issue_id: int,
    context: Auth,
    idempotency_key: IdempotencyKey = None,
    x_csrf_token: CsrfToken = None,
) -> Response:
    key = _mutation(context, x_csrf_token, idempotency_key)
    execution.delete_issue(context, execution_id, issue_id, key)
    return Response(status_code=204)


@router.get("/results")
def list_results(context: Auth) -> dict[str, object]:
    return {"data": execution.list_results(context)}


# ---- M-08 패킹 · M-09 완제품 입고 ----
@router.get("/packable-lots")
def packable_lots(context: Auth) -> dict[str, object]:
    return {"data": packing.packable_lots(context)}


@router.get("/packing-units")
def list_units(context: Auth) -> dict[str, object]:
    return {"data": packing.list_units(context)}


@router.post("/packing-units", status_code=201)
def post_unit(
    payload: UnitCreate,
    context: Auth,
    idempotency_key: IdempotencyKey = None,
    x_csrf_token: CsrfToken = None,
) -> dict[str, object]:
    key = _mutation(context, x_csrf_token, idempotency_key)
    return {"data": packing.create_unit(context, payload.packing_kind, key)}


@router.delete("/packing-units/{unit_id}", status_code=204)
def delete_unit(
    unit_id: int,
    context: Auth,
    idempotency_key: IdempotencyKey = None,
    x_csrf_token: CsrfToken = None,
) -> Response:
    key = _mutation(context, x_csrf_token, idempotency_key)
    packing.delete_unit(context, unit_id, key)
    return Response(status_code=204)


@router.put("/packing-units/{unit_id}/members")
def put_member(
    unit_id: int,
    payload: MemberSet,
    context: Auth,
    idempotency_key: IdempotencyKey = None,
    x_csrf_token: CsrfToken = None,
) -> dict[str, object]:
    key = _mutation(context, x_csrf_token, idempotency_key)
    return {
        "data": packing.set_member(
            context, unit_id, payload.lot_id, payload.packed_qty, key
        )
    }


@router.post("/packing-units/{unit_id}/close")
def close_unit(
    unit_id: int,
    context: Auth,
    idempotency_key: IdempotencyKey = None,
    x_csrf_token: CsrfToken = None,
) -> dict[str, object]:
    key = _mutation(context, x_csrf_token, idempotency_key)
    return {"data": packing.close_unit(context, unit_id, key)}


@router.put("/packing-units/{unit_id}/parent")
def put_parent(
    unit_id: int,
    payload: UnitParent,
    context: Auth,
    idempotency_key: IdempotencyKey = None,
    x_csrf_token: CsrfToken = None,
) -> dict[str, object]:
    key = _mutation(context, x_csrf_token, idempotency_key)
    return {
        "data": packing.set_parent(
            context, unit_id, payload.parent_packing_unit_id, key
        )
    }


@router.get("/finished-goods-receipts")
def list_receipts(context: Auth) -> dict[str, object]:
    return {"data": packing.list_receipts(context)}


@router.post("/finished-goods-receipts", status_code=201)
def post_receipt(
    payload: ReceiptCreate,
    context: Auth,
    idempotency_key: IdempotencyKey = None,
    x_csrf_token: CsrfToken = None,
) -> dict[str, object]:
    key = _mutation(context, x_csrf_token, idempotency_key)
    return {"data": packing.receive(context, payload.packing_unit_id, key)}


# ---- M-01 대시보드 ----
@router.get("/dashboard")
def get_dashboard(context: Auth, month: str | None = None) -> dict[str, object]:
    return {"data": dashboard.dashboard(context, month)}


# ---- W2a-1b 기준정보: 불량·사유 코드, 근무조·작업자, 라벨 양식, 공정 검사 항목 ----


def _master_routes(
    path: str,
    listing,
    create,
    update,
    delete,
    create_model: type[BaseModel],
    update_model: type[BaseModel],
    nullable: frozenset[str] = frozenset(),
    filters: tuple[str, ...] = (),
) -> None:
    """한 기준정보의 목록·등록·수정·삭제. 조회 조건은 이름 그대로 넘긴다."""

    @router.get(path, name=f"list {path}")
    def list_(
        context: Auth,
        offset: int = 0,
        limit: int = 50,
        sort: str | None = None,
        category: str | None = None,
        isActive: bool | None = None,
        processId: int | None = None,
        itemId: int | None = None,
        shiftId: int | None = None,
        labelKind: str | None = None,
    ) -> dict[str, object]:
        page = Page(offset, limit).checked()
        supplied = {
            "category": category,
            "isActive": isActive,
            "processId": processId,
            "itemId": itemId,
            "shiftId": shiftId,
            "labelKind": labelKind,
        }
        rows, total = listing(
            context,
            filters={name: supplied[name] for name in filters},
            sort=sort,
            offset=page.offset,
            limit=page.limit,
        )
        return {
            "data": rows,
            "page": {"offset": page.offset, "limit": page.limit, "total": total},
        }

    @router.post(path, status_code=201, name=f"create {path}")
    def create_(
        payload: create_model,  # type: ignore[valid-type]
        context: Auth,
        idempotency_key: IdempotencyKey = None,
        x_csrf_token: CsrfToken = None,
    ) -> dict[str, object]:
        key = _mutation(context, x_csrf_token, idempotency_key)
        return {"data": create(context, _values(payload, nullable, full=True), key)}

    @router.patch(path + "/{row_id}", name=f"update {path}")
    def update_(
        row_id: int,
        payload: update_model,  # type: ignore[valid-type]
        context: Auth,
        idempotency_key: IdempotencyKey = None,
        x_csrf_token: CsrfToken = None,
    ) -> dict[str, object]:
        key = _mutation(context, x_csrf_token, idempotency_key)
        return {"data": update(context, row_id, _values(payload, nullable), key)}

    @router.delete(path + "/{row_id}", status_code=204, name=f"delete {path}")
    def delete_(
        row_id: int,
        context: Auth,
        idempotency_key: IdempotencyKey = None,
        x_csrf_token: CsrfToken = None,
    ) -> Response:
        delete(context, row_id, _mutation(context, x_csrf_token, idempotency_key))
        return Response(status_code=204)


_master_routes(
    "/defect-codes",
    masters.defect_codes,
    masters.create_defect_code,
    masters.update_defect_code,
    masters.delete_defect_code,
    DefectCodeCreate,
    DefectCodeUpdate,
    filters=("category", "isActive"),
)
_master_routes(
    "/reason-codes",
    masters.reason_codes,
    masters.create_reason_code,
    masters.update_reason_code,
    masters.delete_reason_code,
    ReasonCodeCreate,
    ReasonCodeUpdate,
    filters=("category", "isActive"),
)
_master_routes(
    "/shifts",
    masters.shifts,
    masters.create_shift,
    masters.update_shift,
    masters.delete_shift,
    ShiftCreate,
    ShiftUpdate,
    filters=("isActive",),
)
_master_routes(
    "/workers",
    masters.workers,
    masters.create_worker,
    masters.update_worker,
    masters.delete_worker,
    WorkerCreate,
    WorkerUpdate,
    nullable=frozenset({"shift_id", "hr_employee_code"}),
    filters=("shiftId", "isActive"),
)
_master_routes(
    "/label-templates",
    masters.label_templates,
    masters.create_label_template,
    masters.update_label_template,
    masters.delete_label_template,
    LabelTemplateCreate,
    LabelTemplateUpdate,
    filters=("labelKind", "isActive"),
)
_master_routes(
    "/inspection-items",
    masters.inspection_items,
    masters.create_inspection_item,
    masters.update_inspection_item,
    masters.delete_inspection_item,
    InspectionItemCreate,
    InspectionItemUpdate,
    nullable=frozenset({"item_id", "lower_limit", "upper_limit", "unit"}),
    filters=("processId", "itemId", "isActive"),
)


# ---- M-23 POP 가져오기 현황 ----
@router.get("/pop-imports")
def list_pop_imports(context: Auth) -> dict[str, object]:
    return {"data": pop_import.list_imports(context)}


@router.post("/pop-imports")
def run_pop_import(
    context: Auth,
    idempotency_key: IdempotencyKey = None,
    x_csrf_token: CsrfToken = None,
) -> dict[str, object]:
    """POP 미반영 입력을 지금 가져온다. MES 규칙으로 다시 검증해 반영하거나 거부한다."""
    key = mutation_key(context, x_csrf_token, idempotency_key)
    return {"data": pop_import.run_import(context, key)}


# ---- PLM에서 가져오기 (M-12 품목 · M-15 BOM, DSN-24 Q1·Q4) ----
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


@router.get("/plm-bom-candidates")
def list_plm_bom_candidates(context: Auth):
    """배포 E-BOM. 가져오면 **작성 중** 제조 BOM이 된다 — 공정 투입은 생산이 채운다(Q4)."""
    return {"data": plm_parts.plm_bom_candidates(context)}


@router.post("/plm-bom-imports", status_code=201)
def post_plm_bom_import(
    payload: PlmBomImport,
    context: Auth,
    idempotency_key: IdempotencyKey = None,
    x_csrf_token: CsrfToken = None,
):
    key = mutation_key(context, x_csrf_token, idempotency_key)
    return {"data": plm_parts.import_bom(context, payload.part_no, key)}


# ---- SCM 확정 S&OP 참고 (M-11, DSN-26 Q4) ----
# 가져오기가 아니다 — S&OP는 월, 생산계획은 주다. 읽어 보여 주기만 한다.
@router.get("/scm-sop", dependencies=[Depends(seed_ready("scm"))])
def get_scm_sop(context: Auth, month: str | None = None):
    """가장 최근 확정 S&OP의 계획 생산. SCM이 꺼져 있으면 sourceOff='scm'."""
    return {"data": scm_plan.sop_reference(context, month)}
