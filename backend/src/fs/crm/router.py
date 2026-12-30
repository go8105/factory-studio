"""CRM API (DSN-25). 기준정보(CR-10 영업 담당자 · CR-03 고객사)와 잠재 고객·고객 담당자.

기준정보 둘은 공통 엔진(`fs.common.master`)에 선언만 하고 여기서는 네 경로씩 묶어 준다.
리드 전환과 담당자 규칙은 `fs.crm.customer`가 갖는다 — **고객사는 전환이 만든다.**
"""

# 주의: 이 모듈은 `from __future__ import annotations`를 쓰지 않는다 — 본문 모델을 변수로 받는
# `_master_routes`가 주석을 글자로 미루면 FastAPI가 그 이름을 모듈에서 찾다 터진다(PLM과 같다).

from typing import Annotated, Any

from fastapi import APIRouter, Depends, Header, Response
from pydantic import BaseModel

from fs.common.auth import AuthContext, resolve_auth
from fs.common.engine import mutation_key
from fs.common.errors import ApiError
from fs.common.page import Page
from fs.crm import analytics, customer, engage, masters, outside, sales
from fs.crm.schema import (
    AccountCreate,
    AccountUpdate,
    ActivityCreate,
    CampaignCreate,
    CampaignUpdate,
    ContactCreate,
    ContactUpdate,
    InquiryAnswer,
    InquiryCreate,
    LeadConvert,
    LeadCreate,
    LeadMove,
    LeadUpdate,
    OpportunityCreate,
    OpportunityItemCreate,
    OpportunityItemUpdate,
    OpportunityUpdate,
    QuoteRequestCreate,
    RepCreate,
    RepUpdate,
    StageMove,
    TaskCreate,
    TaskMove,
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
) -> None:
    listing, create, update, delete = crud

    @router.get(path, name=f"list {path}")
    def list_(
        context: Auth,
        offset: int = 0,
        limit: int = 50,
        sort: str | None = None,
        active: bool | None = None,
    ) -> dict:
        page = Page(offset, limit).checked()
        rows, total = listing(
            context,
            filters={"active": active},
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
    "/sales-reps",
    (masters.reps, masters.create_rep, masters.update_rep, masters.delete_rep),
    RepCreate,
    RepUpdate,
    nullable=frozenset({"erp_employee_code", "hr_employee_code"}),
)
_master_routes(
    "/accounts",
    (
        masters.accounts,
        masters.create_account,
        masters.update_account,
        masters.delete_account,
    ),
    AccountCreate,
    AccountUpdate,
    nullable=frozenset({"industry", "business_no", "address", "tags", "rep_id"}),
)


# ---- 잠재 고객 (CR-02) ----
@router.get("/leads")
def list_leads(context: Auth) -> dict:
    return {"data": customer.leads(context)}


@router.post("/leads", status_code=201)
def post_lead(
    payload: LeadCreate,
    context: Auth,
    idempotency_key: IdempotencyKey = None,
    x_csrf_token: CsrfToken = None,
) -> dict:
    key = mutation_key(context, x_csrf_token, idempotency_key)
    return {"data": customer.create_lead(context, payload.model_dump(), key)}


@router.patch("/leads/{lead_id}")
def patch_lead(
    lead_id: int,
    payload: LeadUpdate,
    context: Auth,
    idempotency_key: IdempotencyKey = None,
    x_csrf_token: CsrfToken = None,
) -> dict:
    key = mutation_key(context, x_csrf_token, idempotency_key)
    values = payload.model_dump(exclude_unset=True)
    return {"data": customer.update_lead(context, lead_id, values, key)}


@router.post("/leads/{lead_id}/move")
def post_lead_move(
    lead_id: int,
    payload: LeadMove,
    context: Auth,
    idempotency_key: IdempotencyKey = None,
    x_csrf_token: CsrfToken = None,
) -> dict:
    key = mutation_key(context, x_csrf_token, idempotency_key)
    return {"data": customer.move_lead(context, lead_id, payload.model_dump(), key)}


@router.post("/leads/{lead_id}/convert", status_code=201)
def post_lead_convert(
    lead_id: int,
    payload: LeadConvert,
    context: Auth,
    idempotency_key: IdempotencyKey = None,
    x_csrf_token: CsrfToken = None,
) -> dict:
    """자격 확인한 리드를 고객사로. 고객사와 주 담당자가 함께 생긴다."""
    key = mutation_key(context, x_csrf_token, idempotency_key)
    return {"data": customer.convert_lead(context, lead_id, payload.model_dump(), key)}


# ---- 고객 담당자 (CR-03) ----
@router.get("/accounts/{account_id}/contacts")
def list_contacts(account_id: int, context: Auth) -> dict:
    return {"data": customer.contacts(context, account_id)}


@router.post("/accounts/{account_id}/contacts", status_code=201)
def post_contact(
    account_id: int,
    payload: ContactCreate,
    context: Auth,
    idempotency_key: IdempotencyKey = None,
    x_csrf_token: CsrfToken = None,
) -> dict:
    key = mutation_key(context, x_csrf_token, idempotency_key)
    return {
        "data": customer.add_contact(context, account_id, payload.model_dump(), key)
    }


@router.patch("/contacts/{contact_id}")
def patch_contact(
    contact_id: int,
    payload: ContactUpdate,
    context: Auth,
    idempotency_key: IdempotencyKey = None,
    x_csrf_token: CsrfToken = None,
) -> dict:
    key = mutation_key(context, x_csrf_token, idempotency_key)
    values = payload.model_dump(exclude_unset=True)
    return {"data": customer.update_contact(context, contact_id, values, key)}


@router.delete("/contacts/{contact_id}")
def remove_contact(
    contact_id: int,
    context: Auth,
    idempotency_key: IdempotencyKey = None,
    x_csrf_token: CsrfToken = None,
) -> dict:
    key = mutation_key(context, x_csrf_token, idempotency_key)
    return {"data": customer.delete_contact(context, contact_id, key)}


# ---- 영업 기회 (CR-04) ----
@router.get("/opportunities")
def list_opportunities(context: Auth) -> dict:
    return {"data": sales.opportunities(context)}


@router.get("/opportunities/{opp_no}")
def get_opportunity(opp_no: str, context: Auth) -> dict:
    """품목·단계 이력·견적 요청까지 한 번에."""
    return {"data": sales.opportunity(context, opp_no)}


@router.post("/opportunities", status_code=201)
def post_opportunity(
    payload: OpportunityCreate,
    context: Auth,
    idempotency_key: IdempotencyKey = None,
    x_csrf_token: CsrfToken = None,
) -> dict:
    key = mutation_key(context, x_csrf_token, idempotency_key)
    return {"data": sales.create_opportunity(context, payload.model_dump(), key)}


@router.patch("/opportunities/{opp_no}")
def patch_opportunity(
    opp_no: str,
    payload: OpportunityUpdate,
    context: Auth,
    idempotency_key: IdempotencyKey = None,
    x_csrf_token: CsrfToken = None,
) -> dict:
    key = mutation_key(context, x_csrf_token, idempotency_key)
    values = payload.model_dump(exclude_unset=True)
    return {"data": sales.update_opportunity(context, opp_no, values, key)}


@router.post("/opportunities/{opp_no}/move")
def post_stage_move(
    opp_no: str,
    payload: StageMove,
    context: Auth,
    idempotency_key: IdempotencyKey = None,
    x_csrf_token: CsrfToken = None,
) -> dict:
    key = mutation_key(context, x_csrf_token, idempotency_key)
    return {"data": sales.move_stage(context, opp_no, payload.model_dump(), key)}


@router.post("/opportunities/{opp_no}/items", status_code=201)
def post_opportunity_item(
    opp_no: str,
    payload: OpportunityItemCreate,
    context: Auth,
    idempotency_key: IdempotencyKey = None,
    x_csrf_token: CsrfToken = None,
) -> dict:
    key = mutation_key(context, x_csrf_token, idempotency_key)
    return {"data": sales.add_item(context, opp_no, payload.model_dump(), key)}


@router.patch("/opportunity-items/{item_id}")
def patch_opportunity_item(
    item_id: int,
    payload: OpportunityItemUpdate,
    context: Auth,
    idempotency_key: IdempotencyKey = None,
    x_csrf_token: CsrfToken = None,
) -> dict:
    key = mutation_key(context, x_csrf_token, idempotency_key)
    values = payload.model_dump(exclude_unset=True)
    return {"data": sales.update_item(context, item_id, values, key)}


@router.delete("/opportunity-items/{item_id}")
def remove_opportunity_item(
    item_id: int,
    context: Auth,
    idempotency_key: IdempotencyKey = None,
    x_csrf_token: CsrfToken = None,
) -> dict:
    key = mutation_key(context, x_csrf_token, idempotency_key)
    return {"data": sales.delete_item(context, item_id, key)}


@router.post("/opportunities/{opp_no}/quote-requests", status_code=201)
def post_quote_request(
    opp_no: str,
    payload: QuoteRequestCreate,
    context: Auth,
    idempotency_key: IdempotencyKey = None,
    x_csrf_token: CsrfToken = None,
) -> dict:
    """견적 단계에서만. 품목 스냅샷을 떠서 ERP가 가져가게 둔다(Q2)."""
    key = mutation_key(context, x_csrf_token, idempotency_key)
    return {"data": sales.create_request(context, opp_no, payload.model_dump(), key)}


@router.post("/quote-requests/{request_id}/cancel")
def post_quote_request_cancel(
    request_id: int,
    context: Auth,
    idempotency_key: IdempotencyKey = None,
    x_csrf_token: CsrfToken = None,
) -> dict:
    key = mutation_key(context, x_csrf_token, idempotency_key)
    return {"data": sales.cancel_request(context, request_id, key)}


# ---- 파이프라인 (CR-05) ----
@router.get("/pipeline")
def get_pipeline(context: Auth, month: str | None = None) -> dict:
    """단계 칸반. 열린 기회만 세우고 30일 넘게 머문 것을 정체로 표시한다."""
    return {"data": sales.pipeline(context, month)}


_master_routes(
    "/campaigns",
    (
        masters.campaigns,
        masters.create_campaign,
        masters.update_campaign,
        masters.delete_campaign,
    ),
    CampaignCreate,
    CampaignUpdate,
    nullable=frozenset({"end_on", "budget"}),
)


# ---- 영업 활동 (CR-06) ----
@router.get("/activities")
def list_activities(context: Auth) -> dict:
    return {"data": engage.activities(context)}


@router.post("/activities", status_code=201)
def post_activity(
    payload: ActivityCreate,
    context: Auth,
    idempotency_key: IdempotencyKey = None,
    x_csrf_token: CsrfToken = None,
) -> dict:
    key = mutation_key(context, x_csrf_token, idempotency_key)
    return {"data": engage.create_activity(context, payload.model_dump(), key)}


@router.delete("/activities/{activity_id}", status_code=204)
def remove_activity(
    activity_id: int,
    context: Auth,
    idempotency_key: IdempotencyKey = None,
    x_csrf_token: CsrfToken = None,
) -> Response:
    key = mutation_key(context, x_csrf_token, idempotency_key)
    engage.delete_activity(context, activity_id, key)
    return Response(status_code=204)


# ---- 할 일 (CR-06) ----
@router.get("/tasks")
def list_tasks(context: Auth) -> dict:
    return {"data": engage.tasks(context)}


@router.post("/tasks", status_code=201)
def post_task(
    payload: TaskCreate,
    context: Auth,
    idempotency_key: IdempotencyKey = None,
    x_csrf_token: CsrfToken = None,
) -> dict:
    key = mutation_key(context, x_csrf_token, idempotency_key)
    return {"data": engage.create_task(context, payload.model_dump(), key)}


@router.post("/tasks/{task_id}/move")
def post_task_move(
    task_id: int,
    payload: TaskMove,
    context: Auth,
    idempotency_key: IdempotencyKey = None,
    x_csrf_token: CsrfToken = None,
) -> dict:
    key = mutation_key(context, x_csrf_token, idempotency_key)
    return {"data": engage.move_task(context, task_id, payload.to, key)}


# ---- 고객 문의 (CR-07) ----
@router.get("/inquiries")
def list_inquiries(context: Auth) -> dict:
    return {"data": engage.inquiries(context)}


@router.post("/inquiries", status_code=201)
def post_inquiry(
    payload: InquiryCreate,
    context: Auth,
    idempotency_key: IdempotencyKey = None,
    x_csrf_token: CsrfToken = None,
) -> dict:
    key = mutation_key(context, x_csrf_token, idempotency_key)
    return {"data": engage.create_inquiry(context, payload.model_dump(), key)}


@router.post("/inquiries/{inquiry_id}/answer")
def post_inquiry_answer(
    inquiry_id: int,
    payload: InquiryAnswer,
    context: Auth,
    idempotency_key: IdempotencyKey = None,
    x_csrf_token: CsrfToken = None,
) -> dict:
    key = mutation_key(context, x_csrf_token, idempotency_key)
    return {"data": engage.answer_inquiry(context, inquiry_id, payload.answer, key)}


@router.post("/inquiries/{inquiry_id}/close")
def post_inquiry_close(
    inquiry_id: int,
    context: Auth,
    idempotency_key: IdempotencyKey = None,
    x_csrf_token: CsrfToken = None,
) -> dict:
    key = mutation_key(context, x_csrf_token, idempotency_key)
    return {"data": engage.close_inquiry(context, inquiry_id, key)}


@router.post("/inquiries/{inquiry_id}/transfer")
def post_inquiry_transfer(
    inquiry_id: int,
    context: Auth,
    idempotency_key: IdempotencyKey = None,
    x_csrf_token: CsrfToken = None,
) -> dict:
    """품질 문의를 QMS 클레임 후보로. 접수 상태에서만 넘긴다(Q4)."""
    key = mutation_key(context, x_csrf_token, idempotency_key)
    return {"data": engage.transfer_inquiry(context, inquiry_id, key)}


# ---- 캠페인 성과 (CR-08) ----
@router.get("/campaigns/{campaign_id}/performance")
def get_campaign_performance(campaign_id: int, context: Auth) -> dict:
    """리드·전환·기회·수주 금액. 조회 계산이고 저장하지 않는다(F42)."""
    return {"data": engage.performance(context, campaign_id)}


# ---- CR-01 대시보드 · CR-09 실적·예측 ----
@router.get("/dashboard")
def get_dashboard(context: Auth) -> dict:
    return {"data": analytics.dashboard(context)}


@router.get("/performance")
def get_performance(context: Auth) -> dict:
    return {"data": analytics.performance(context)}


# ---- 밖에서 읽어 오는 것 ----
@router.get("/accounts/{account_id}/360")
def get_customer_360(account_id: int, context: Auth) -> dict:
    """고객 360. 꺼진 솔루션은 `erpOff`/`qmsOff`/`tmsOff`로 '모름'을 말한다."""
    return {"data": outside.customer_360(context, account_id)}


@router.get("/partner-links")
def list_partner_links(context: Auth) -> dict:
    """ERP가 만든 거래처 가운데 아직 안 이어진 고객사."""
    return {"data": outside.partner_links(context)}


@router.post("/partner-links")
def post_partner_links(
    context: Auth,
    idempotency_key: IdempotencyKey = None,
    x_csrf_token: CsrfToken = None,
) -> dict:
    """거래처 코드를 고객사에 적는다. **자동 동기화가 아니라 사람이 누른다**(Q1)."""
    key = mutation_key(context, x_csrf_token, idempotency_key)
    return {"data": outside.link_partners(context, key)}


@router.get("/won-suggestions")
def list_won_suggestions(context: Auth) -> dict:
    """ERP에 수주가 잡혔는데 기회는 아직 열려 있는 것(Q2)."""
    return {"data": outside.won_suggestions(context)}
