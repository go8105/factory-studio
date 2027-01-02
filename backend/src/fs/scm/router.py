"""SCM API (DSN-26). 계획 기준 — SC-09 계획 품목 · SC-10 공급처 품목.

기준정보 둘은 공통 엔진(`fs.common.master`)에 선언만 하고 여기서는 네 경로씩 묶어 준다.
품목·거래처 고르기 목록은 MES·ERP에서 읽어 온다 — **SCM은 그 둘을 만들지 않는다**(Q1).
"""

# 주의: 이 모듈은 `from __future__ import annotations`를 쓰지 않는다 — 본문 모델을 변수로 받는
# `_master_routes`가 주석을 글자로 미루면 FastAPI가 그 이름을 모듈에서 찾다 터진다(CRM과 같다).

from typing import Annotated, Any

from fastapi import APIRouter, Depends, Header, Response
from pydantic import BaseModel

from fs.common.auth import AuthContext, resolve_auth
from fs.common.engine import mutation_key
from fs.common.errors import ApiError
from fs.common.page import Page
from fs.common.scope import seed_ready
from fs.scm import (
    analytics,
    demand,
    forecast,
    masters,
    policy,
    service,
    sop,
    supplier,
)
from fs.scm.schema import (
    DemandCapture,
    LineAdjust,
    MethodPick,
    MonthPick,
    PlanItemCreate,
    PlanItemUpdate,
    RunCreate,
    SopCreate,
    SupplierItemCreate,
    SupplierItemUpdate,
)

router = APIRouter()
Auth = Annotated[AuthContext, Depends(resolve_auth)]
IdempotencyKey = Annotated[str | None, Header(alias="Idempotency-Key")]
CsrfToken = Annotated[str | None, Header(alias="X-CSRF-Token")]


def _values(
    payload: BaseModel, nullable: frozenset, *, full: bool = False
) -> dict[str, Any]:
    """수정은 보낸 칸만, 등록(full)은 적지 않은 칸의 기본값까지 보낸다."""
    values = payload.model_dump(exclude_unset=not full)
    # 선택 입력을 비우면 화면이 빈 글자를 보낸다. 빈 칸은 빈 글자가 아니라 '없음'이다.
    for name in nullable:
        if values.get(name) == "":
            values[name] = None
    if any(v is None for k, v in values.items() if k not in nullable):
        raise ApiError(400, "VALIDATION_FAILED", "필수 항목은 null로 비울 수 없습니다.")
    return values


def _master_routes(
    path: str,
    crud,
    create_model: type,
    update_model: type,
    nullable: frozenset = frozenset(),
    flag: str = "",
) -> None:
    listing, create, update, delete = crud

    @router.get(path, name=f"list {path}")
    def list_(
        context: Auth,
        offset: int = 0,
        limit: int = 50,
        sort: str | None = None,
        planned: bool | None = None,
    ) -> dict:
        page = Page(offset, limit).checked()
        rows, total = listing(
            context,
            filters={flag: planned} if flag else {},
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
    ) -> dict:
        key = mutation_key(context, x_csrf_token, idempotency_key)
        return {"data": create(context, _values(payload, nullable, full=True), key)}

    @router.patch(path + "/{row_id}", name=f"update {path}")
    def update_(
        row_id: int,
        payload: update_model,  # type: ignore[valid-type]
        context: Auth,
        idempotency_key: IdempotencyKey = None,
        x_csrf_token: CsrfToken = None,
    ) -> dict:
        key = mutation_key(context, x_csrf_token, idempotency_key)
        return {"data": update(context, row_id, _values(payload, nullable), key)}

    @router.delete(path + "/{row_id}", status_code=204, name=f"delete {path}")
    def delete_(
        row_id: int,
        context: Auth,
        idempotency_key: IdempotencyKey = None,
        x_csrf_token: CsrfToken = None,
    ) -> Response:
        delete(context, row_id, mutation_key(context, x_csrf_token, idempotency_key))
        return Response(status_code=204)


_master_routes(
    "/plan-items",
    (
        masters.plan_items,
        masters.create_plan_item,
        masters.update_plan_item,
        masters.delete_plan_item,
    ),
    PlanItemCreate,
    PlanItemUpdate,
    nullable=frozenset({"moq", "order_multiple"}),
    flag="planned",
)
_master_routes(
    "/supplier-items",
    (
        masters.supplier_items,
        masters.create_supplier_item,
        masters.update_supplier_item,
        masters.delete_supplier_item,
    ),
    SupplierItemCreate,
    SupplierItemUpdate,
)


# 지연 복사(W0-1) 때문에 **그 공간에서 MES·ERP를 한 번도 열지 않았으면 '꺼짐'으로 보인다**.
# 고르는 목록이 그래서 비면 화면이 거짓말을 한다 — 여기서 그 솔루션의 시드 복사를 함께 깨운다.
@router.get("/item-candidates", dependencies=[Depends(seed_ready("mes"))])
def list_item_candidates(context: Auth) -> dict:
    """계획 품목으로 고를 MES 품목. MES가 꺼져 있으면 `sourceOff`로 알린다."""
    found = service.item_candidates(context)
    return {"data": {"sourceOff": found is None, "rows": found or []}}


@router.get("/partner-candidates", dependencies=[Depends(seed_ready("erp"))])
def list_partner_candidates(context: Auth) -> dict:
    """공급처로 고를 ERP 매입처. ERP가 꺼져 있으면 `sourceOff`로 알린다."""
    found = service.partner_candidates(context)
    return {"data": {"sourceOff": found is None, "rows": found or []}}


# ---- 수요 이력 (SC-03) ----
@router.get("/demand-history")
def list_demand_history(
    context: Auth,
    offset: int = 0,
    limit: int = 50,
    item_code: str | None = None,
    month_from: str | None = None,
    month_to: str | None = None,
) -> dict:
    page = Page(offset, limit).checked()
    rows, total = demand.history(
        context,
        item_code=item_code,
        month_from=month_from,
        month_to=month_to,
        offset=page.offset,
        limit=page.limit,
    )
    return {
        "data": rows,
        "page": {"offset": page.offset, "limit": page.limit, "total": total},
    }


@router.post("/demand-history/capture", dependencies=[Depends(seed_ready("erp"))])
def post_demand_capture(
    payload: DemandCapture,
    context: Auth,
    idempotency_key: IdempotencyKey = None,
    x_csrf_token: CsrfToken = None,
) -> dict:
    key = mutation_key(context, x_csrf_token, idempotency_key)
    return {"data": demand.capture(context, payload.date_from, payload.date_to, key)}


# ---- 수요 예측 (SC-04) ----
@router.get("/forecast-runs")
def list_forecast_runs(context: Auth, offset: int = 0, limit: int = 20) -> dict:
    page = Page(offset, limit).checked()
    rows, total = forecast.runs(context, offset=page.offset, limit=page.limit)
    return {
        "data": rows,
        "page": {"offset": page.offset, "limit": page.limit, "total": total},
    }


@router.post("/forecast-runs", status_code=201)
def post_forecast_run(
    payload: RunCreate,
    context: Auth,
    idempotency_key: IdempotencyKey = None,
    x_csrf_token: CsrfToken = None,
) -> dict:
    key = mutation_key(context, x_csrf_token, idempotency_key)
    return {
        "data": forecast.create_run(
            context, payload.base_month, payload.horizon_months, key
        )
    }


@router.get("/forecast-runs/{run_id}/lines")
def list_forecast_lines(run_id: int, context: Auth) -> dict:
    return {"data": forecast.lines(context, run_id)}


@router.post("/forecast-runs/{run_id}/confirm")
def post_forecast_confirm(
    run_id: int,
    context: Auth,
    idempotency_key: IdempotencyKey = None,
    x_csrf_token: CsrfToken = None,
) -> dict:
    key = mutation_key(context, x_csrf_token, idempotency_key)
    return {"data": forecast.confirm(context, run_id, key)}


@router.post("/forecast-runs/{run_id}/method")
def post_forecast_method(
    run_id: int,
    payload: MethodPick,
    context: Auth,
    idempotency_key: IdempotencyKey = None,
    x_csrf_token: CsrfToken = None,
) -> dict:
    key = mutation_key(context, x_csrf_token, idempotency_key)
    return {
        "data": forecast.set_method(
            context, run_id, payload.item_code, payload.method, key
        )
    }


@router.patch("/forecast-lines/{line_id}")
def patch_forecast_line(
    line_id: int,
    payload: LineAdjust,
    context: Auth,
    idempotency_key: IdempotencyKey = None,
    x_csrf_token: CsrfToken = None,
) -> dict:
    key = mutation_key(context, x_csrf_token, idempotency_key)
    return {"data": forecast.adjust(context, line_id, payload.qty, payload.reason, key)}


# ---- 예측 정확도 (SC-05) ----
@router.get("/accuracy")
def get_accuracy(context: Auth, month_from: str, month_to: str) -> dict:
    return {"data": forecast.accuracy(context, month_from, month_to)}


# ---- S&OP (SC-06) ----
@router.get("/sop-plans")
def list_sop_plans(context: Auth, offset: int = 0, limit: int = 20) -> dict:
    page = Page(offset, limit).checked()
    rows, total = sop.plans(context, offset=page.offset, limit=page.limit)
    return {
        "data": rows,
        "page": {"offset": page.offset, "limit": page.limit, "total": total},
    }


# 능력은 MES, 기초 재고는 WMS에서 읽는다. 지연 복사(W0-1) 때문에 그 공간에서 한 번도 열지
# 않았으면 '꺼짐'으로 보이므로 여기서 둘 다 깨운다 — SC-03의 ERP와 같은 처리다.
@router.post(
    "/sop-plans",
    status_code=201,
    dependencies=[Depends(seed_ready("mes")), Depends(seed_ready("wms"))],
)
def post_sop_plan(
    payload: SopCreate,
    context: Auth,
    idempotency_key: IdempotencyKey = None,
    x_csrf_token: CsrfToken = None,
) -> dict:
    key = mutation_key(context, x_csrf_token, idempotency_key)
    return {
        "data": sop.create_plan(
            context, payload.sop_month, payload.target_days, payload.note, key
        )
    }


@router.get("/sop-plans/{plan_id}/lines")
def list_sop_lines(plan_id: int, context: Auth) -> dict:
    return {"data": sop.lines(context, plan_id)}


@router.post("/sop-plans/{plan_id}/confirm")
def post_sop_confirm(
    plan_id: int,
    context: Auth,
    idempotency_key: IdempotencyKey = None,
    x_csrf_token: CsrfToken = None,
) -> dict:
    key = mutation_key(context, x_csrf_token, idempotency_key)
    return {"data": sop.confirm(context, plan_id, key)}


# ---- 재고 정책 (SC-07) ----
@router.get("/inventory-policies")
def list_inventory_policies(
    context: Auth, offset: int = 0, limit: int = 50, status: str = "proposed"
) -> dict:
    page = Page(offset, limit).checked()
    rows, total = policy.policies(
        context, status=status or None, offset=page.offset, limit=page.limit
    )
    return {
        "data": rows,
        "page": {"offset": page.offset, "limit": page.limit, "total": total},
    }


@router.post("/inventory-policies/calculate")
def post_policy_calculate(
    payload: MonthPick,
    context: Auth,
    idempotency_key: IdempotencyKey = None,
    x_csrf_token: CsrfToken = None,
) -> dict:
    key = mutation_key(context, x_csrf_token, idempotency_key)
    return {"data": policy.calculate(context, payload.month, key)}


# ---- 공급처 성과 (SC-08) ----
@router.get("/supplier-scores")
def list_supplier_scores(
    context: Auth, offset: int = 0, limit: int = 50, month: str | None = None
) -> dict:
    page = Page(offset, limit).checked()
    rows, total = supplier.scores(
        context, month=month, offset=page.offset, limit=page.limit
    )
    return {
        "data": rows,
        "page": {"offset": page.offset, "limit": page.limit, "total": total},
    }


# QMS까지 깨운다 — 한 번도 열지 않았으면 `module_available`이 거짓이라(W0-1) 품질을 빼고
# 환산한 뒤 "QMS를 꺼 뒀다"고 거짓말한다.
@router.post(
    "/supplier-scores/evaluate",
    dependencies=[
        Depends(seed_ready("erp")),
        Depends(seed_ready("wms")),
        Depends(seed_ready("qms")),
    ],
)
def post_supplier_evaluate(
    payload: MonthPick,
    context: Auth,
    idempotency_key: IdempotencyKey = None,
    x_csrf_token: CsrfToken = None,
) -> dict:
    key = mutation_key(context, x_csrf_token, idempotency_key)
    return {"data": supplier.evaluate(context, payload.month, key)}


# ---- 가시성 (SC-01 · SC-02) ----
@router.get("/dashboard")
def get_dashboard(context: Auth, month: str) -> dict:
    return {"data": analytics.dashboard(context, month)}


# 현재고와 WMS 안전재고를 읽는다 — 한 번도 열지 않은 공간이면 '꺼짐'으로 보인다(W0-1).
@router.get("/item-supply/{item_code}", dependencies=[Depends(seed_ready("wms"))])
def get_item_supply(item_code: str, context: Auth) -> dict:
    return {"data": analytics.item_supply(context, item_code)}
