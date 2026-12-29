"""PLM 기준정보 — 부품 분류·설계 품목·도면 문서 (DSN-24 F01·F04·F05, 화면 PD-10·PD-02·PD-05).

세 표 모두 공통 엔진(`fs.common.master`)에 **선언**만 한다. 목록·중복·참조·저장 SQL은 거기 한 벌뿐이다.
리비전(사양·상태)은 기준정보가 아니라 `design.py`가 갖는다 — 배포 뒤 불변이라 규칙이 다르다.

**부품 번호가 다른 솔루션 품목 코드의 원천이다**(Q1). 가져올 때 같은 코드를 쓰므로 여기서
고치면 이미 가져간 쪽과 어긋난다 — 그래서 번호를 쓰는 곳이 생기면 삭제를 막는다.
"""

from __future__ import annotations

from typing import Any

from fs.common import master
from fs.common.auth import AuthContext
from fs.plm.service import MODULE, _exists, _invalid

PART_CLASS = master.Master(
    module=MODULE,
    table="plm.part_class",
    columns=("code", "name", "parent_id"),
    sort={"code": "code", "name": "name"},
    default_sort="code ASC",
    unique=("code",),
    references=(
        master.Reference("plm.part", "class_id", "설계 품목"),
        master.Reference("plm.part_class", "parent_id", "하위 분류"),
    ),
    not_found="부품 분류를 찾을 수 없습니다.",
    duplicate_field="code",
    duplicate_message="이미 있는 분류 코드입니다.",
    referenced_message="품목이나 하위 분류가 걸린 분류는 삭제할 수 없습니다.",
)
PART = master.Master(
    module=MODULE,
    table="plm.part",
    columns=("part_no", "name", "class_id", "unit", "is_active"),
    sort={"partNo": "part_no", "name": "name"},
    default_sort="part_no ASC",
    unique=("part_no",),
    filters={"active": "is_active"},
    references=(
        master.Reference("plm.part_revision", "part_id", "리비전"),
        master.Reference("plm.bom_line", "child_part_id", "상위 BOM"),
        master.Reference("plm.substitute", "substitute_part_id", "대체 부품"),
        master.Reference("plm.project", "target_part_id", "개발 프로젝트"),
    ),
    not_found="설계 품목을 찾을 수 없습니다.",
    duplicate_field="partNo",
    duplicate_message="이미 있는 부품 번호입니다.",
    referenced_message="리비전이나 BOM이 걸린 품목은 삭제할 수 없습니다. 사용 안 함으로 바꾸세요.",
)
DOCUMENT = master.Master(
    module=MODULE,
    table="plm.document",
    columns=("doc_no", "title", "doc_kind"),
    sort={"docNo": "doc_no", "title": "title", "docKind": "doc_kind"},
    default_sort="doc_no ASC",
    unique=("doc_no",),
    filters={"kind": "doc_kind"},
    references=(master.Reference("plm.document_revision", "document_id", "리비전"),),
    not_found="문서를 찾을 수 없습니다.",
    duplicate_field="docNo",
    duplicate_message="이미 있는 문서 번호입니다.",
    referenced_message="리비전이 있는 문서는 삭제할 수 없습니다.",
)


def _check_class(connection, scoped, merged, _current, row_id) -> None:
    parent = merged.get("parent_id")
    if not _exists(connection, scoped, "plm.part_class", parent):
        raise _invalid("parent_id", "현재 공간의 분류를 선택하세요.")
    if parent is not None and parent == row_id:
        raise _invalid("parent_id", "자기 자신을 상위 분류로 둘 수 없습니다.")


def _check_part(connection, scoped, merged, _current, _row_id) -> None:
    if not _exists(connection, scoped, "plm.part_class", merged.get("class_id")):
        raise _invalid("class_id", "현재 공간의 분류를 선택하세요.")


def _crud(declared: master.Master, check: master.Check | None = None):
    """목록·등록·수정·삭제 네 함수를 한 벌로 만든다. 세 표가 같은 모양이다."""

    def listing(context: AuthContext, **kwargs):
        return master.listing(declared, context, **kwargs)

    def create(context: AuthContext, values: dict[str, Any], key: str):
        return master.create(declared, context, values, key, check=check)

    def update(context: AuthContext, row_id: int, values: dict[str, Any], key: str):
        return master.update(declared, context, row_id, values, key, check=check)

    def delete(context: AuthContext, row_id: int, key: str) -> None:
        master.delete(declared, context, row_id, key)

    return listing, create, update, delete


classes, create_class, update_class, delete_class = _crud(PART_CLASS, _check_class)
parts, create_part, update_part, delete_part = _crud(PART, _check_part)
documents, create_document, update_document, delete_document = _crud(DOCUMENT)
