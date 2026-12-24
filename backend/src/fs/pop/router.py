"""POP API (DSN-22). 1c 범위: 단말·작업자 기준정보(T-20)와 단말 세션(T-01).

기준정보 네 경로는 공통 엔진(`fs.common.master`)에 선언만 하고 여기서는 묶어 준다.
1d에서 스캔 원장(T-03~T-09의 모든 스캔)과 확정 입력이 붙었다.
"""

# 주의: 이 모듈은 `from __future__ import annotations`를 쓰지 않는다 — 본문 모델을 변수로 받는
# `_master_routes`가 주석을 글자로 미루면 FastAPI가 그 이름을 모듈에서 찾다 터진다(MES와 같다).

from datetime import date
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Header, Query, Response
from pydantic import BaseModel

from fs.common.auth import AuthContext, resolve_auth
from fs.common.engine import mutation_key
from fs.common.errors import ApiError
from fs.common.page import Page
from fs.pop import board, calls, entries, masters, service
from fs.pop.schema import (
    CallAck,
    CallRaise,
    EntryCancel,
    EntryCreate,
    OperatorCreate,
    OperatorUpdate,
    ScanRequest,
    SessionStart,
    TerminalCreate,
    TerminalUpdate,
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
    if any(v is None for k, v in values.items() if k not in nullable):
        raise ApiError(400, "VALIDATION_FAILED", "필수 항목은 null로 비울 수 없습니다.")
    return values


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
    @router.get(path, name=f"list {path}")
    def list_(
        context: Auth,
        offset: int = 0,
        limit: int = 50,
        sort: str | None = None,
        mode: str | None = None,
        role: str | None = None,
        isActive: bool | None = None,
    ) -> dict[str, object]:
        page = Page(offset, limit).checked()
        supplied = {"mode": mode, "role": role, "isActive": isActive}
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
    "/terminals",
    masters.terminals,
    masters.create_terminal,
    masters.update_terminal,
    masters.delete_terminal,
    TerminalCreate,
    TerminalUpdate,
    filters=("mode", "isActive"),
)
_master_routes(
    "/operators",
    masters.operators,
    masters.create_operator,
    masters.update_operator,
    masters.delete_operator,
    OperatorCreate,
    OperatorUpdate,
    nullable=frozenset({"hr_employee_code"}),
    filters=("role", "isActive"),
)


@router.get("/sessions/current")
def get_current_session(context: Auth, terminal: str = Query(min_length=1)):
    """그 단말에 열려 있는 세션. 없으면 `data`가 null이다 — 오류가 아니다."""
    return {"data": service.current_session(context, terminal)}


@router.post("/sessions", status_code=201)
def post_session(
    payload: SessionStart,
    context: Auth,
    idempotency_key: IdempotencyKey = None,
    x_csrf_token: CsrfToken = None,
):
    key = mutation_key(context, x_csrf_token, idempotency_key)
    return {"data": service.start_session(context, payload.model_dump(), key)}


@router.post("/sessions/end")
def post_session_end(
    payload: dict[str, str],
    context: Auth,
    idempotency_key: IdempotencyKey = None,
    x_csrf_token: CsrfToken = None,
):
    key = mutation_key(context, x_csrf_token, idempotency_key)
    terminal = (payload.get("terminalCode") or "").strip()
    if not terminal:
        raise ApiError(
            400,
            "VALIDATION_FAILED",
            "입력값을 확인해 주세요.",
            {"fields": {"terminalCode": "단말 코드가 필요합니다."}},
        )
    return {"data": service.end_session(context, terminal, key)}


@router.get("/lookups")
def get_lookups(context: Auth, terminal: str = Query(min_length=1)):
    """단말이 고를 코드 목록(설비·불량·비가동 사유)."""
    return {"data": entries.lookups(context, terminal)}


@router.post("/scans", status_code=201)
def post_scan(
    payload: ScanRequest,
    context: Auth,
    idempotency_key: IdempotencyKey = None,
    x_csrf_token: CsrfToken = None,
):
    """스캔 한 번. 거부여도 201이다 — 원장에는 남았고, 결과는 본문이 말한다."""
    key = mutation_key(context, x_csrf_token, idempotency_key)
    return {"data": entries.scan(context, payload.model_dump(), key)}


@router.post("/entries", status_code=201)
def post_entry(
    payload: EntryCreate,
    context: Auth,
    idempotency_key: IdempotencyKey = None,
    x_csrf_token: CsrfToken = None,
):
    key = mutation_key(context, x_csrf_token, idempotency_key)
    return {"data": entries.confirm(context, payload.model_dump(), key)}


@router.get("/entries")
def list_entries(context: Auth, terminal: str = Query(min_length=1), limit: int = 10):
    return {"data": entries.recent(context, terminal, Page(0, limit).checked().limit)}


@router.post("/entries/cancel", status_code=201)
def post_entry_cancel(
    payload: EntryCancel,
    context: Auth,
    idempotency_key: IdempotencyKey = None,
    x_csrf_token: CsrfToken = None,
):
    """취소 입력(T-17). 원 입력은 남고, 되돌리는 것은 MES·WMS가 한다."""
    key = mutation_key(context, x_csrf_token, idempotency_key)
    return {"data": entries.cancel(context, payload.model_dump(), key)}


@router.get("/scans")
def list_scans(
    context: Auth,
    terminal: str | None = None,
    result: str | None = None,
    offset: int = 0,
    limit: int = 50,
):
    """스캔 원장(T-21)."""
    page = Page(offset, limit).checked()
    rows, total = entries.scans(context, terminal, result, page.offset, page.limit)
    return {
        "data": rows,
        "page": {"offset": page.offset, "limit": page.limit, "total": total},
    }


@router.get("/tasks")
def get_tasks(context: Auth, terminal: str = Query(min_length=1)):
    """내 작업 목록(T-02)."""
    return {"data": board.my_tasks(context, terminal)}


@router.get("/daily-report")
def get_daily_report(
    context: Auth, terminal: str = Query(min_length=1), on: date | None = None
):
    """작업 일보(T-18). 날짜를 주지 않으면 오늘(KST)."""
    return {"data": board.daily_report(context, terminal, on)}


@router.get("/board")
def get_board(context: Auth, on: date | None = None):
    """라인 현황판(T-19)."""
    return {"data": board.line_board(context, on)}


@router.get("/calls")
def list_calls(
    context: Auth,
    terminal: str | None = None,
    status: str | None = None,
    offset: int = 0,
    limit: int = 50,
):
    """호출 목록(T-16·T-22)."""
    page = Page(offset, limit).checked()
    rows, total = calls.list_calls(context, terminal, status, page.offset, page.limit)
    return {
        "data": rows,
        "page": {"offset": page.offset, "limit": page.limit, "total": total},
    }


@router.post("/calls", status_code=201)
def post_call(
    payload: CallRaise,
    context: Auth,
    idempotency_key: IdempotencyKey = None,
    x_csrf_token: CsrfToken = None,
):
    key = mutation_key(context, x_csrf_token, idempotency_key)
    return {"data": calls.raise_call(context, payload.model_dump(), key)}


@router.post("/calls/{call_no}/ack")
def post_call_ack(
    call_no: str,
    payload: CallAck,
    context: Auth,
    idempotency_key: IdempotencyKey = None,
    x_csrf_token: CsrfToken = None,
):
    key = mutation_key(context, x_csrf_token, idempotency_key)
    return {"data": calls.ack_call(context, call_no, payload.model_dump(), key)}


@router.post("/calls/{call_no}/done")
def post_call_done(
    call_no: str,
    context: Auth,
    idempotency_key: IdempotencyKey = None,
    x_csrf_token: CsrfToken = None,
):
    key = mutation_key(context, x_csrf_token, idempotency_key)
    return {"data": calls.finish_call(context, call_no, key)}
