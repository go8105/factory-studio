"""TMS API (DSN-23). 기준정보(R-10~R-13) · 배차(R-02~R-04) · 배송(R-06·R-07)
· 조달 운송(R-05) · 운행 비용(R-08) · 운송사 정산(R-09) · 현황판(R-01) · 지표(R-14).

기준정보 여섯은 공통 엔진(`fs.common.master`)에 선언만 하고 여기서는 네 경로씩 묶어 준다.
배차는 `fs.tms.dispatch`, 배송 실행은 `fs.tms.delivery`, 조달 운송은 `fs.tms.procurement`,
운임·정산은 `fs.tms.cost`가 규칙을 갖는다.
"""

# 주의: 이 모듈은 `from __future__ import annotations`를 쓰지 않는다 — 본문 모델을 변수로 받는
# `_master_routes`가 주석을 글자로 미루면 FastAPI가 그 이름을 모듈에서 찾다 터진다(POP과 같다).

from datetime import date
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Header, Response
from pydantic import BaseModel

from fs.common.auth import AuthContext, resolve_auth
from fs.common.engine import mutation_key
from fs.common.errors import ApiError
from fs.common.page import Page
from fs.tms import board, cost, delivery, dispatch, masters, procurement
from fs.tms.schema import (
    CarrierCreate,
    CarrierUpdate,
    ChargeCreate,
    DispatchCancel,
    DispatchPlan,
    DriverCreate,
    DriverUpdate,
    InboundPlan,
    PointCreate,
    PointUpdate,
    RateCreate,
    RateUpdate,
    SettlementCancel,
    SettlementCreate,
    StopFinish,
    VehicleCreate,
    VehicleUpdate,
    ZoneCreate,
    ZoneUpdate,
)

router = APIRouter()
Auth = Annotated[AuthContext, Depends(resolve_auth)]
IdempotencyKey = Annotated[str | None, Header(alias="Idempotency-Key")]
CsrfToken = Annotated[str | None, Header(alias="X-CSRF-Token")]


def _values(
    payload: BaseModel, nullable: frozenset[str], *, full: bool = False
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
    create_model: type[BaseModel],
    update_model: type[BaseModel],
    nullable: frozenset[str] = frozenset(),
    zone_filter: bool = False,
) -> None:
    listing, create, update, delete = crud

    @router.get(path, name=f"list {path}")
    def list_(
        context: Auth,
        offset: int = 0,
        limit: int = 50,
        sort: str | None = None,
        active: bool | None = None,
        zone: int | None = None,
    ) -> dict[str, object]:
        page = Page(offset, limit).checked()
        rows, total = listing(
            context,
            filters={"zone": zone} if zone_filter else {"active": active},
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
        key = mutation_key(context, x_csrf_token, idempotency_key)
        return {"data": create(context, _values(payload, nullable, full=True), key)}

    @router.patch(path + "/{row_id}", name=f"update {path}")
    def update_(
        row_id: int,
        payload: update_model,  # type: ignore[valid-type]
        context: Auth,
        idempotency_key: IdempotencyKey = None,
        x_csrf_token: CsrfToken = None,
    ) -> dict[str, object]:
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
    "/carriers",
    (
        masters.carriers,
        masters.create_carrier,
        masters.update_carrier,
        masters.delete_carrier,
    ),
    CarrierCreate,
    CarrierUpdate,
    nullable=frozenset({"erp_partner_code", "phone"}),
)
_master_routes(
    "/vehicles",
    (
        masters.vehicles,
        masters.create_vehicle,
        masters.update_vehicle,
        masters.delete_vehicle,
    ),
    VehicleCreate,
    VehicleUpdate,
    nullable=frozenset({"carrier_id"}),
)
_master_routes(
    "/drivers",
    (
        masters.drivers,
        masters.create_driver,
        masters.update_driver,
        masters.delete_driver,
    ),
    DriverCreate,
    DriverUpdate,
    nullable=frozenset({"phone", "carrier_id"}),
)
_master_routes(
    "/zones",
    (masters.zones, masters.create_zone, masters.update_zone, masters.delete_zone),
    ZoneCreate,
    ZoneUpdate,
)
_master_routes(
    "/delivery-points",
    (masters.points, masters.create_point, masters.update_point, masters.delete_point),
    PointCreate,
    PointUpdate,
    nullable=frozenset({"unload_note"}),
)
_master_routes(
    "/freight-rates",
    (masters.rates, masters.create_rate, masters.update_rate, masters.delete_rate),
    RateCreate,
    RateUpdate,
    zone_filter=True,
)


# ── 배차 (R-02~R-04) ─────────────────────────────────────────────────────────


@router.get("/dispatch-candidates")
def list_candidates(context: Auth):
    """R-02 배차 대상. ERP가 꺼져 있으면 `sourceOff`가 'erp'다 — 빈 목록과 구분된다."""
    return {"data": dispatch.candidates(context)}


@router.get("/dispatches")
def list_dispatches(
    context: Auth,
    on: date | None = None,
    status: str | None = None,
    direction: str | None = None,
):
    return {"data": dispatch.dispatches(context, on, status, direction)}


@router.get("/dispatches/{no}")
def get_dispatch(no: str, context: Auth):
    return {"data": dispatch.detail(context, no)}


@router.post("/dispatches", status_code=201)
def post_dispatch(
    payload: DispatchPlan,
    context: Auth,
    idempotency_key: IdempotencyKey = None,
    x_csrf_token: CsrfToken = None,
):
    key = mutation_key(context, x_csrf_token, idempotency_key)
    values = payload.model_dump()
    return {"data": dispatch.plan(context, values, key)}


@router.post("/dispatches/{no}/stops/{seq}/load")
def post_stop_loaded(
    no: str,
    seq: int,
    context: Auth,
    idempotency_key: IdempotencyKey = None,
    x_csrf_token: CsrfToken = None,
):
    key = mutation_key(context, x_csrf_token, idempotency_key)
    return {"data": dispatch.load_stop(context, no, seq, key)}


@router.post("/dispatches/{no}/depart")
def post_depart(
    no: str,
    context: Auth,
    idempotency_key: IdempotencyKey = None,
    x_csrf_token: CsrfToken = None,
):
    key = mutation_key(context, x_csrf_token, idempotency_key)
    return {"data": dispatch.depart(context, no, key)}


@router.post("/dispatches/{no}/cancel")
def post_cancel(
    no: str,
    payload: DispatchCancel,
    context: Auth,
    idempotency_key: IdempotencyKey = None,
    x_csrf_token: CsrfToken = None,
):
    key = mutation_key(context, x_csrf_token, idempotency_key)
    return {"data": dispatch.cancel(context, no, payload.reason, key)}


# ── 배송 실행 (R-06·R-07) ────────────────────────────────────────────────────


@router.get("/my-dispatches")
def list_my_dispatches(driver: str, context: Auth):
    """R-06 내 배송. 기사 코드 하나로 찾는다 — 현장 단말에는 로그인이 없다(Q4)."""
    return {"data": delivery.my_dispatches(context, driver)}


@router.post("/dispatches/{no}/stops/{seq}/arrive")
def post_stop_arrived(
    no: str,
    seq: int,
    context: Auth,
    idempotency_key: IdempotencyKey = None,
    x_csrf_token: CsrfToken = None,
):
    key = mutation_key(context, x_csrf_token, idempotency_key)
    return {"data": delivery.arrive(context, no, seq, key)}


@router.post("/dispatches/{no}/stops/{seq}/finish")
def post_stop_finished(
    no: str,
    seq: int,
    payload: StopFinish,
    context: Auth,
    idempotency_key: IdempotencyKey = None,
    x_csrf_token: CsrfToken = None,
):
    key = mutation_key(context, x_csrf_token, idempotency_key)
    return {"data": delivery.finish(context, no, seq, payload.model_dump(), key)}


# ── 조달 운송 (R-05) ─────────────────────────────────────────────────────────


@router.get("/inbound-candidates")
def list_inbound_candidates(context: Auth):
    """R-05 조달 대상 — 확정 발주와 아직 도착하지 않은 입고 예정."""
    return {"data": procurement.candidates(context)}


@router.get("/inbound-dispatches")
def list_inbound_dispatches(context: Auth):
    return {"data": procurement.dispatches(context)}


@router.post("/inbound-dispatches", status_code=201)
def post_inbound_dispatch(
    payload: InboundPlan,
    context: Auth,
    idempotency_key: IdempotencyKey = None,
    x_csrf_token: CsrfToken = None,
):
    key = mutation_key(context, x_csrf_token, idempotency_key)
    return {"data": procurement.plan(context, payload.model_dump(), key)}


@router.post("/dispatches/{no}/arrive-at-plant")
def post_plant_arrival(
    no: str,
    context: Auth,
    idempotency_key: IdempotencyKey = None,
    x_csrf_token: CsrfToken = None,
):
    """공장 게이트 도착 = 운행 완료. WMS가 이 시각을 입고 예정의 도착으로 읽는다(Q6)."""
    key = mutation_key(context, x_csrf_token, idempotency_key)
    return {"data": procurement.arrive_at_plant(context, no, key)}


# ── 운행 비용 (R-08) ─────────────────────────────────────────────────────────


@router.get("/dispatches/{no}/charges")
def list_charges(no: str, context: Auth):
    return {"data": cost.charges(context, no)}


@router.post("/dispatches/{no}/charges", status_code=201)
def post_charge(
    no: str,
    payload: ChargeCreate,
    context: Auth,
    idempotency_key: IdempotencyKey = None,
    x_csrf_token: CsrfToken = None,
):
    key = mutation_key(context, x_csrf_token, idempotency_key)
    return {"data": cost.add_charge(context, no, payload.model_dump(), key)}


@router.delete("/dispatches/{no}/charges/{row_id}", status_code=204)
def delete_charge(
    no: str,
    row_id: int,
    context: Auth,
    idempotency_key: IdempotencyKey = None,
    x_csrf_token: CsrfToken = None,
):
    key = mutation_key(context, x_csrf_token, idempotency_key)
    cost.delete_charge(context, no, row_id, key)
    return Response(status_code=204)


# ── 운송사 정산 (R-09) ───────────────────────────────────────────────────────


@router.get("/settlements")
def list_settlements(context: Auth, month: str | None = None):
    return {"data": cost.settlements(context, month)}


@router.get("/settlement-targets")
def list_settle_targets(carrier: int, month: str, context: Auth):
    """미리보기 — 그 달 그 운송사의 완료 배차와 비용 합."""
    return {"data": cost.settle_targets(context, carrier, month)}


@router.get("/settlements/{no}")
def get_settlement(no: str, context: Auth):
    return {"data": cost.settlement(context, no)}


@router.post("/settlements", status_code=201)
def post_settlement(
    payload: SettlementCreate,
    context: Auth,
    idempotency_key: IdempotencyKey = None,
    x_csrf_token: CsrfToken = None,
):
    key = mutation_key(context, x_csrf_token, idempotency_key)
    return {"data": cost.create_settlement(context, payload.model_dump(), key)}


@router.post("/settlements/{no}/confirm")
def post_settlement_confirm(
    no: str,
    context: Auth,
    idempotency_key: IdempotencyKey = None,
    x_csrf_token: CsrfToken = None,
):
    key = mutation_key(context, x_csrf_token, idempotency_key)
    return {"data": cost.confirm_settlement(context, no, key)}


@router.post("/settlements/{no}/cancel")
def post_settlement_cancel(
    no: str,
    payload: SettlementCancel,
    context: Auth,
    idempotency_key: IdempotencyKey = None,
    x_csrf_token: CsrfToken = None,
):
    key = mutation_key(context, x_csrf_token, idempotency_key)
    return {"data": cost.cancel_settlement(context, no, payload.reason, key)}


# ── 현황판·지표 (R-01·R-14) ──────────────────────────────────────────────────


@router.get("/board")
def get_board(context: Auth, on: date | None = None):
    """R-01 배송 현황판. 고른 날(기본 오늘)의 배차·방문 상태."""
    return {"data": board.board(context, on)}


@router.get("/metrics")
def get_metrics(month: str, context: Auth):
    """R-14 운송 지표. 원천이 꺼져 있으면 0이 아니라 null이다."""
    return {"data": board.metrics(context, month)}
