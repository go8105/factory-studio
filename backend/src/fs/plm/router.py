"""PLM API (DSN-24). 기준정보(PD-10 부품 분류 · PD-02 설계 품목 · PD-05 도면·문서)와
그 리비전(사양·상태·문서 연결).

기준정보 셋은 공통 엔진(`fs.common.master`)에 선언만 하고 여기서는 네 경로씩 묶어 준다.
리비전 규칙은 `fs.plm.design`이 갖는다 — **배포는 여기 없다**. ECO만 배포한다(1e).
"""

# 주의: 이 모듈은 `from __future__ import annotations`를 쓰지 않는다 — 본문 모델을 변수로 받는
# `_master_routes`가 주석을 글자로 미루면 FastAPI가 그 이름을 모듈에서 찾다 터진다(TMS와 같다).

from typing import Annotated, Any

from fastapi import APIRouter, Depends, Header, Response
from pydantic import BaseModel

from fs.common.auth import AuthContext, resolve_auth
from fs.common.engine import mutation_key
from fs.common.errors import ApiError
from fs.common.page import Page
from fs.plm import bom, change, cost, design, masters, overview, project
from fs.plm.schema import (
    BomLineCreate,
    BomLineUpdate,
    ClassCreate,
    ClassUpdate,
    DeliverableCreate,
    DeliverableDone,
    DocRevisionUpdate,
    DocumentCreate,
    DocumentLink,
    DocumentUpdate,
    EcoCreate,
    EcoItemAdd,
    EcoMove,
    EcoUpdate,
    EcrCreate,
    EcrReject,
    GateMove,
    GateUpdate,
    PartCreate,
    PartUpdate,
    ProjectCreate,
    ProjectUpdate,
    RevisionMove,
    SpecUpdate,
    SubstituteCreate,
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
    kind_filter: bool = False,
) -> None:
    listing, create, update, delete = crud

    @router.get(path, name=f"list {path}")
    def list_(
        context: Auth,
        offset: int = 0,
        limit: int = 50,
        sort: str | None = None,
        active: bool | None = None,
        kind: str | None = None,
    ) -> dict:
        page = Page(offset, limit).checked()
        rows, total = listing(
            context,
            filters={"kind": kind} if kind_filter else {"active": active},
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
    "/part-classes",
    (
        masters.classes,
        masters.create_class,
        masters.update_class,
        masters.delete_class,
    ),
    ClassCreate,
    ClassUpdate,
    nullable=frozenset({"parent_id"}),
)
_master_routes(
    "/parts",
    (masters.parts, masters.create_part, masters.update_part, masters.delete_part),
    PartCreate,
    PartUpdate,
    nullable=frozenset({"class_id"}),
)
_master_routes(
    "/documents",
    (
        masters.documents,
        masters.create_document,
        masters.update_document,
        masters.delete_document,
    ),
    DocumentCreate,
    DocumentUpdate,
    kind_filter=True,
)


# ---- 품목 리비전 (PD-02) ----
@router.get("/parts/{part_id}/revisions")
def list_part_revisions(part_id: int, context: Auth) -> dict:
    return {"data": design.part_revisions(context, part_id)}


@router.post("/parts/{part_id}/revisions", status_code=201)
def post_part_revision(
    part_id: int,
    context: Auth,
    idempotency_key: IdempotencyKey = None,
    x_csrf_token: CsrfToken = None,
) -> dict:
    key = mutation_key(context, x_csrf_token, idempotency_key)
    return {"data": design.create_part_revision(context, part_id, key)}


@router.patch("/part-revisions/{revision_id}")
def patch_part_revision(
    revision_id: int,
    payload: SpecUpdate,
    context: Auth,
    idempotency_key: IdempotencyKey = None,
    x_csrf_token: CsrfToken = None,
) -> dict:
    key = mutation_key(context, x_csrf_token, idempotency_key)
    values = payload.model_dump(exclude_unset=True)
    return {"data": design.update_part_revision(context, revision_id, values, key)}


@router.post("/part-revisions/{revision_id}/move")
def move_part_revision(
    revision_id: int,
    payload: RevisionMove,
    context: Auth,
    idempotency_key: IdempotencyKey = None,
    x_csrf_token: CsrfToken = None,
) -> dict:
    key = mutation_key(context, x_csrf_token, idempotency_key)
    return {"data": design.move_part_revision(context, revision_id, payload.to, key)}


@router.delete("/part-revisions/{revision_id}", status_code=204)
def remove_part_revision(
    revision_id: int,
    context: Auth,
    idempotency_key: IdempotencyKey = None,
    x_csrf_token: CsrfToken = None,
) -> Response:
    key = mutation_key(context, x_csrf_token, idempotency_key)
    design.delete_part_revision(context, revision_id, key)
    return Response(status_code=204)


# ---- 품목 ↔ 문서 연결 (PD-02 문서 탭) ----
@router.get("/part-revisions/{revision_id}/documents")
def list_linked_documents(revision_id: int, context: Auth) -> dict:
    return {"data": design.linked_documents(context, revision_id)}


@router.post("/part-revisions/{revision_id}/documents", status_code=201)
def post_linked_document(
    revision_id: int,
    payload: DocumentLink,
    context: Auth,
    idempotency_key: IdempotencyKey = None,
    x_csrf_token: CsrfToken = None,
) -> dict:
    key = mutation_key(context, x_csrf_token, idempotency_key)
    return {
        "data": design.link_document(
            context, revision_id, payload.document_revision_id, key
        )
    }


@router.delete("/part-revisions/{revision_id}/documents/{link_id}")
def remove_linked_document(
    revision_id: int,
    link_id: int,
    context: Auth,
    idempotency_key: IdempotencyKey = None,
    x_csrf_token: CsrfToken = None,
) -> dict:
    key = mutation_key(context, x_csrf_token, idempotency_key)
    return {"data": design.unlink_document(context, revision_id, link_id, key)}


# ---- 문서 리비전 (PD-05) ----
@router.get("/document-revisions")
def list_all_document_revisions(context: Auth) -> dict:
    """문서 연결 고르기용 전체 목록(PD-02 문서 탭)."""
    return {"data": design.all_document_revisions(context)}


@router.get("/documents/{document_id}/revisions")
def list_document_revisions(document_id: int, context: Auth) -> dict:
    return {"data": design.document_revisions(context, document_id)}


@router.post("/documents/{document_id}/revisions", status_code=201)
def post_document_revision(
    document_id: int,
    context: Auth,
    idempotency_key: IdempotencyKey = None,
    x_csrf_token: CsrfToken = None,
) -> dict:
    key = mutation_key(context, x_csrf_token, idempotency_key)
    return {"data": design.create_document_revision(context, document_id, key)}


@router.patch("/document-revisions/{revision_id}")
def patch_document_revision(
    revision_id: int,
    payload: DocRevisionUpdate,
    context: Auth,
    idempotency_key: IdempotencyKey = None,
    x_csrf_token: CsrfToken = None,
) -> dict:
    key = mutation_key(context, x_csrf_token, idempotency_key)
    return {
        "data": design.update_document_revision(
            context, revision_id, payload.description, key
        )
    }


@router.post("/document-revisions/{revision_id}/move")
def move_document_revision(
    revision_id: int,
    payload: RevisionMove,
    context: Auth,
    idempotency_key: IdempotencyKey = None,
    x_csrf_token: CsrfToken = None,
) -> dict:
    key = mutation_key(context, x_csrf_token, idempotency_key)
    return {
        "data": design.move_document_revision(context, revision_id, payload.to, key)
    }


@router.delete("/document-revisions/{revision_id}", status_code=204)
def remove_document_revision(
    revision_id: int,
    context: Auth,
    idempotency_key: IdempotencyKey = None,
    x_csrf_token: CsrfToken = None,
) -> Response:
    key = mutation_key(context, x_csrf_token, idempotency_key)
    design.delete_document_revision(context, revision_id, key)
    return Response(status_code=204)


# ---- E-BOM (PD-03) ----
@router.get("/part-revisions/{revision_id}/bom")
def list_bom_lines(revision_id: int, context: Auth) -> dict:
    return {"data": bom.bom_lines(context, revision_id)}


@router.post("/part-revisions/{revision_id}/bom", status_code=201)
def post_bom_line(
    revision_id: int,
    payload: BomLineCreate,
    context: Auth,
    idempotency_key: IdempotencyKey = None,
    x_csrf_token: CsrfToken = None,
) -> dict:
    key = mutation_key(context, x_csrf_token, idempotency_key)
    values = payload.model_dump(exclude_unset=True)
    return {"data": bom.add_line(context, revision_id, values, key)}


@router.patch("/bom-lines/{line_id}")
def patch_bom_line(
    line_id: int,
    payload: BomLineUpdate,
    context: Auth,
    idempotency_key: IdempotencyKey = None,
    x_csrf_token: CsrfToken = None,
) -> dict:
    key = mutation_key(context, x_csrf_token, idempotency_key)
    values = payload.model_dump(exclude_unset=True)
    return {"data": bom.update_line(context, line_id, values, key)}


@router.delete("/bom-lines/{line_id}")
def remove_bom_line(
    line_id: int,
    context: Auth,
    idempotency_key: IdempotencyKey = None,
    x_csrf_token: CsrfToken = None,
) -> dict:
    key = mutation_key(context, x_csrf_token, idempotency_key)
    return {"data": bom.delete_line(context, line_id, key)}


@router.post("/bom-lines/{line_id}/substitutes", status_code=201)
def post_substitute(
    line_id: int,
    payload: SubstituteCreate,
    context: Auth,
    idempotency_key: IdempotencyKey = None,
    x_csrf_token: CsrfToken = None,
) -> dict:
    key = mutation_key(context, x_csrf_token, idempotency_key)
    values = payload.model_dump(exclude_unset=True)
    return {"data": bom.add_substitute(context, line_id, values, key)}


@router.delete("/substitutes/{substitute_id}")
def remove_substitute(
    substitute_id: int,
    context: Auth,
    idempotency_key: IdempotencyKey = None,
    x_csrf_token: CsrfToken = None,
) -> dict:
    key = mutation_key(context, x_csrf_token, idempotency_key)
    return {"data": bom.delete_substitute(context, substitute_id, key)}


# ---- 전개·역전개·비교 (PD-04, 모두 조회 계산) ----
@router.get("/part-revisions/{revision_id}/explode")
def get_explode(revision_id: int, context: Auth) -> dict:
    return {"data": bom.explode(context, revision_id)}


@router.get("/parts/{part_id}/where-used")
def get_where_used(part_id: int, context: Auth) -> dict:
    return {"data": bom.where_used(context, part_id)}


@router.get("/bom-compare")
def get_compare(left: int, right: int, context: Auth) -> dict:
    return {"data": bom.compare(context, left, right)}


# ---- 설계 변경 (PD-06 ECR · PD-07 ECO) ----
@router.get("/ecrs")
def list_ecrs(context: Auth) -> dict:
    return {"data": change.ecrs(context)}


@router.post("/ecrs", status_code=201)
def post_ecr(
    payload: EcrCreate,
    context: Auth,
    idempotency_key: IdempotencyKey = None,
    x_csrf_token: CsrfToken = None,
) -> dict:
    key = mutation_key(context, x_csrf_token, idempotency_key)
    return {"data": change.create_ecr(context, payload.model_dump(), key)}


@router.post("/ecrs/{ecr_id}/reject")
def post_ecr_reject(
    ecr_id: int,
    payload: EcrReject,
    context: Auth,
    idempotency_key: IdempotencyKey = None,
    x_csrf_token: CsrfToken = None,
) -> dict:
    key = mutation_key(context, x_csrf_token, idempotency_key)
    return {"data": change.reject_ecr(context, ecr_id, payload.note, key)}


@router.get("/ecos")
def list_ecos(context: Auth) -> dict:
    return {"data": change.ecos(context)}


@router.get("/ecos/{eco_no}")
def get_eco(eco_no: str, context: Auth) -> dict:
    return {"data": change.eco(context, eco_no)}


@router.get("/draft-revisions")
def list_draft_revisions(context: Auth) -> dict:
    """ECO 대상으로 고를 수 있는 리비전(작업 중·검토 중이고 아직 어느 지시에도 없는 것)."""
    return {"data": change.draft_revisions(context)}


@router.post("/ecos", status_code=201)
def post_eco(
    payload: EcoCreate,
    context: Auth,
    idempotency_key: IdempotencyKey = None,
    x_csrf_token: CsrfToken = None,
) -> dict:
    key = mutation_key(context, x_csrf_token, idempotency_key)
    return {"data": change.create_eco(context, payload.model_dump(), key)}


@router.patch("/ecos/{eco_no}")
def patch_eco(
    eco_no: str,
    payload: EcoUpdate,
    context: Auth,
    idempotency_key: IdempotencyKey = None,
    x_csrf_token: CsrfToken = None,
) -> dict:
    key = mutation_key(context, x_csrf_token, idempotency_key)
    values = payload.model_dump(exclude_unset=True)
    return {"data": change.update_eco(context, eco_no, values, key)}


@router.post("/ecos/{eco_no}/items", status_code=201)
def post_eco_item(
    eco_no: str,
    payload: EcoItemAdd,
    context: Auth,
    idempotency_key: IdempotencyKey = None,
    x_csrf_token: CsrfToken = None,
) -> dict:
    key = mutation_key(context, x_csrf_token, idempotency_key)
    return {"data": change.add_item(context, eco_no, payload.model_dump(), key)}


@router.delete("/ecos/{eco_no}/items/{item_id}")
def remove_eco_item(
    eco_no: str,
    item_id: int,
    context: Auth,
    idempotency_key: IdempotencyKey = None,
    x_csrf_token: CsrfToken = None,
) -> dict:
    key = mutation_key(context, x_csrf_token, idempotency_key)
    return {"data": change.remove_item(context, eco_no, item_id, key)}


@router.post("/ecos/{eco_no}/move")
def post_eco_move(
    eco_no: str,
    payload: EcoMove,
    context: Auth,
    idempotency_key: IdempotencyKey = None,
    x_csrf_token: CsrfToken = None,
) -> dict:
    key = mutation_key(context, x_csrf_token, idempotency_key)
    return {"data": change.move_eco(context, eco_no, payload.model_dump(), key)}


# ---- 개발 프로젝트·게이트 (PD-08) ----
@router.get("/projects")
def list_projects(context: Auth) -> dict:
    return {"data": project.projects(context)}


@router.get("/projects/{project_id}")
def get_project(project_id: int, context: Auth) -> dict:
    """게이트 넷과 그 산출물까지 한 번에."""
    return {"data": project.project(context, project_id)}


@router.post("/projects", status_code=201)
def post_project(
    payload: ProjectCreate,
    context: Auth,
    idempotency_key: IdempotencyKey = None,
    x_csrf_token: CsrfToken = None,
) -> dict:
    key = mutation_key(context, x_csrf_token, idempotency_key)
    return {"data": project.create_project(context, payload.model_dump(), key)}


@router.patch("/projects/{project_id}")
def patch_project(
    project_id: int,
    payload: ProjectUpdate,
    context: Auth,
    idempotency_key: IdempotencyKey = None,
    x_csrf_token: CsrfToken = None,
) -> dict:
    key = mutation_key(context, x_csrf_token, idempotency_key)
    values = payload.model_dump(exclude_unset=True)
    return {"data": project.update_project(context, project_id, values, key)}


@router.post("/gates/{gate_id}/move")
def post_gate_move(
    gate_id: int,
    payload: GateMove,
    context: Auth,
    idempotency_key: IdempotencyKey = None,
    x_csrf_token: CsrfToken = None,
) -> dict:
    key = mutation_key(context, x_csrf_token, idempotency_key)
    return {"data": project.move_gate(context, gate_id, payload.model_dump(), key)}


@router.patch("/gates/{gate_id}")
def patch_gate(
    gate_id: int,
    payload: GateUpdate,
    context: Auth,
    idempotency_key: IdempotencyKey = None,
    x_csrf_token: CsrfToken = None,
) -> dict:
    key = mutation_key(context, x_csrf_token, idempotency_key)
    return {"data": project.update_gate(context, gate_id, payload.planned_on, key)}


@router.post("/gates/{gate_id}/deliverables", status_code=201)
def post_deliverable(
    gate_id: int,
    payload: DeliverableCreate,
    context: Auth,
    idempotency_key: IdempotencyKey = None,
    x_csrf_token: CsrfToken = None,
) -> dict:
    key = mutation_key(context, x_csrf_token, idempotency_key)
    return {
        "data": project.add_deliverable(context, gate_id, payload.model_dump(), key)
    }


@router.patch("/deliverables/{row_id}")
def patch_deliverable(
    row_id: int,
    payload: DeliverableDone,
    context: Auth,
    idempotency_key: IdempotencyKey = None,
    x_csrf_token: CsrfToken = None,
) -> dict:
    key = mutation_key(context, x_csrf_token, idempotency_key)
    return {"data": project.set_deliverable_done(context, row_id, payload.done, key)}


@router.delete("/deliverables/{row_id}")
def remove_deliverable(
    row_id: int,
    context: Auth,
    idempotency_key: IdempotencyKey = None,
    x_csrf_token: CsrfToken = None,
) -> dict:
    key = mutation_key(context, x_csrf_token, idempotency_key)
    return {"data": project.delete_deliverable(context, row_id, key)}


# ---- 설계 원가 (PD-09) ----
@router.get("/parts/{part_id}/cost-rollups")
def list_cost_rollups(part_id: int, context: Auth) -> dict:
    """한 품목의 원가 전부 — 리비전을 가리지 않는다(리비전 간 비교가 이 목록이다)."""
    return {"data": cost.rollups(context, part_id)}


@router.get("/cost-rollups/{rollup_id}")
def get_cost_rollup(rollup_id: int, context: Auth) -> dict:
    return {"data": cost.rollup(context, rollup_id)}


@router.post("/part-revisions/{revision_id}/cost-rollups", status_code=201)
def post_cost_rollup(
    revision_id: int,
    context: Auth,
    idempotency_key: IdempotencyKey = None,
    x_csrf_token: CsrfToken = None,
) -> dict:
    key = mutation_key(context, x_csrf_token, idempotency_key)
    return {"data": cost.calculate(context, revision_id, key)}


@router.post("/cost-rollups/{rollup_id}/confirm")
def post_cost_rollup_confirm(
    rollup_id: int,
    context: Auth,
    idempotency_key: IdempotencyKey = None,
    x_csrf_token: CsrfToken = None,
) -> dict:
    key = mutation_key(context, x_csrf_token, idempotency_key)
    return {"data": cost.confirm(context, rollup_id, key)}


@router.delete("/cost-rollups/{rollup_id}", status_code=204)
def remove_cost_rollup(
    rollup_id: int,
    context: Auth,
    idempotency_key: IdempotencyKey = None,
    x_csrf_token: CsrfToken = None,
) -> Response:
    key = mutation_key(context, x_csrf_token, idempotency_key)
    cost.delete_rollup(context, rollup_id, key)
    return Response(status_code=204)


# ---- 개요·가져가기 현황 (PD-01·PD-11) ----
@router.get("/overview")
def get_overview(context: Auth) -> dict:
    return {"data": overview.overview(context)}


@router.get("/takeaway")
def get_takeaway(context: Auth) -> dict:
    """어느 솔루션이 어느 리비전까지 반영했는가. 꺼진 솔루션은 sourceOff에 담는다."""
    return {"data": overview.takeaway(context)}
