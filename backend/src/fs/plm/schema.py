"""PLM 요청 본문 (DSN-24 F01~F04). 수치는 문자열로 받아 Decimal로 다룬다."""

from __future__ import annotations

from datetime import date
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field

CODE = r"^[A-Z0-9][A-Z0-9_-]{0,29}$"
WEIGHT = r"^\d{1,8}(\.\d{1,4})?$"
QTY = r"^\d{1,12}(\.\d{1,6})?$"
Code = Annotated[str, Field(pattern=CODE)]
DocKind = Literal["DRAWING", "SPEC", "STANDARD", "OTHER"]
# 배포는 ECO가 한다(F23). 화면에서 옮길 수 있는 것은 작업 중 ⇄ 검토뿐이다.
DraftStatus = Literal["WORKING", "REVIEW"]


class ApiModel(BaseModel):
    model_config = ConfigDict(
        extra="forbid", populate_by_name=True, str_strip_whitespace=True
    )


class ClassCreate(ApiModel):
    code: Code
    name: str = Field(min_length=1, max_length=100)
    parent_id: int | None = Field(None, alias="parentId")


class ClassUpdate(ApiModel):
    name: str | None = Field(None, min_length=1, max_length=100)
    parent_id: int | None = Field(None, alias="parentId")


class PartCreate(ApiModel):
    # 부품 번호는 MES·ERP·WMS·QMS 품목 코드의 원천이다(Q1).
    part_no: Code = Field(alias="partNo")
    name: str = Field(min_length=1, max_length=200)
    class_id: int | None = Field(None, alias="classId")
    unit: str = Field(min_length=1, max_length=10)
    is_active: bool = Field(True, alias="isActive")


class PartUpdate(ApiModel):
    name: str | None = Field(None, min_length=1, max_length=200)
    class_id: int | None = Field(None, alias="classId")
    unit: str | None = Field(None, min_length=1, max_length=10)
    is_active: bool | None = Field(None, alias="isActive")


class DocumentCreate(ApiModel):
    doc_no: Code = Field(alias="docNo")
    title: str = Field(min_length=1, max_length=200)
    doc_kind: DocKind = Field("DRAWING", alias="docKind")


class DocumentUpdate(ApiModel):
    title: str | None = Field(None, min_length=1, max_length=200)
    doc_kind: DocKind | None = Field(None, alias="docKind")


class SpecUpdate(ApiModel):
    """F03 사양 속성. 비우면 '없음'이고, 적지 않은 칸은 그대로 둔다."""

    material: str | None = Field(None, max_length=60)
    unit_weight_kg: str | None = Field(None, alias="unitWeightKg", pattern=WEIGHT)
    dimensions: str | None = Field(None, max_length=100)
    color: str | None = Field(None, max_length=30)
    surface: str | None = Field(None, max_length=60)
    spec_note: str | None = Field(None, alias="specNote", max_length=500)


class RevisionMove(ApiModel):
    to: DraftStatus


class DocRevisionUpdate(ApiModel):
    description: str | None = Field(None, max_length=500)


class DocumentLink(ApiModel):
    document_revision_id: int = Field(alias="documentRevisionId")


class BomLineCreate(ApiModel):
    """하위는 리비전이 아니라 **품목**이다 — 전개할 때 그 품목의 배포 리비전을 따라간다(F11)."""

    child_part_id: int = Field(alias="childPartId")
    qty: str = Field(pattern=QTY)
    unit: str | None = Field(None, min_length=1, max_length=10)
    note: str | None = Field(None, max_length=300)


class BomLineUpdate(ApiModel):
    qty: str | None = Field(None, pattern=QTY)
    unit: str | None = Field(None, min_length=1, max_length=10)
    note: str | None = Field(None, max_length=300)


class SubstituteCreate(ApiModel):
    substitute_part_id: int = Field(alias="substitutePartId")
    priority: int | None = Field(None, ge=1, le=99)
    note: str | None = Field(None, max_length=300)


class EcrCreate(ApiModel):
    """번호는 서버가 센다(`ECR-YYYYMMDD-NNN`)."""

    title: str = Field(min_length=1, max_length=200)
    reason: str = Field(min_length=1, max_length=1000)
    requested_by: str = Field(alias="requestedBy", min_length=1, max_length=60)
    requested_on: date = Field(alias="requestedOn")


class EcrReject(ApiModel):
    note: str = Field(min_length=1, max_length=500)


class EcoCreate(ApiModel):
    """요청에서 만들면 그 요청이 수락된다(Q3)."""

    title: str = Field(min_length=1, max_length=200)
    description: str = Field(min_length=1, max_length=1000)
    effective_on: date | None = Field(None, alias="effectiveOn")
    ecr_id: int | None = Field(None, alias="ecrId")


class EcoUpdate(ApiModel):
    title: str | None = Field(None, min_length=1, max_length=200)
    description: str | None = Field(None, min_length=1, max_length=1000)
    effective_on: date | None = Field(None, alias="effectiveOn")
    impact_note: str | None = Field(None, alias="impactNote", max_length=1000)


class EcoItemAdd(ApiModel):
    part_revision_id: int | None = Field(None, alias="partRevisionId")
    document_revision_id: int | None = Field(None, alias="documentRevisionId")
    change_note: str | None = Field(None, alias="changeNote", max_length=300)


class EcoMove(ApiModel):
    """배포는 이 길의 끝에서만 일어난다 — 승인(검토자) 뒤에 배포."""

    to: Literal["DRAFT", "REVIEW", "APPROVED", "RELEASED", "CANCELLED"]
    reviewer_name: str | None = Field(None, alias="reviewerName", max_length=60)
    cancel_reason: str | None = Field(None, alias="cancelReason", max_length=300)


class ProjectCreate(ApiModel):
    """번호는 서버가 센다(`PRJ-YYYYMMDD-NNN`). 게이트 넷도 함께 생긴다."""

    name: str = Field(min_length=1, max_length=200)
    target_part_id: int | None = Field(None, alias="targetPartId")
    owner_name: str = Field(alias="ownerName", min_length=1, max_length=60)
    start_on: date = Field(alias="startOn")
    target_on: date = Field(alias="targetOn")


class ProjectUpdate(ApiModel):
    name: str | None = Field(None, min_length=1, max_length=200)
    target_part_id: int | None = Field(None, alias="targetPartId")
    owner_name: str | None = Field(None, alias="ownerName", max_length=60)
    start_on: date | None = Field(None, alias="startOn")
    target_on: date | None = Field(None, alias="targetOn")
    status: Literal["ACTIVE", "ON_HOLD", "DONE", "CANCELLED"] | None = None


class GateMove(ApiModel):
    """불합격은 사유를 요구한다. 통과한 게이트는 되돌리지 않는다."""

    to: Literal["OPEN", "PASSED", "FAILED"]
    note: str | None = Field(None, max_length=500)


class GateUpdate(ApiModel):
    planned_on: date = Field(alias="plannedOn")


class DeliverableCreate(ApiModel):
    name: str = Field(min_length=1, max_length=200)
    is_required: bool = Field(True, alias="isRequired")
    document_revision_id: int | None = Field(None, alias="documentRevisionId")


class DeliverableDone(ApiModel):
    done: bool
