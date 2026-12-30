"""CRM 기준정보 — 영업 담당자·고객사·캠페인 (DSN-25 F02·F05·F06·F41, 화면 CR-10·CR-03·CR-08).

셋 다 공통 엔진(`fs.common.master`)에 **선언**만 한다. 목록·중복·참조·저장 SQL은 거기 한 벌뿐이다.
리드 전환과 고객 담당자는 기준정보가 아니라 `customer.py`가 갖는다 — 상태와 짝 규칙이 있다.

**고객사는 CRM이 소유한다**(Q1). ERP가 "CRM에서 가져오기"로 거래처를 만들고, 그 코드를 여기
`erp_partner_code`에 붙인다 — 업무 스키마 간 FK가 아니라 코드 문자열이고 **고객사당 하나**다.
"""

from __future__ import annotations

from typing import Any

from fs.common import master
from fs.common.auth import AuthContext
from fs.crm.service import MODULE, _exists, _invalid

SALES_REP = master.Master(
    module=MODULE,
    table="crm.sales_rep",
    columns=("code", "name", "erp_employee_code", "hr_employee_code", "is_active"),
    sort={"code": "code", "name": "name"},
    default_sort="code ASC",
    unique=("code",),
    filters={"active": "is_active"},
    references=(
        master.Reference("crm.account", "rep_id", "고객사"),
        master.Reference("crm.lead", "rep_id", "잠재 고객"),
        master.Reference("crm.opportunity", "rep_id", "영업 기회"),
        master.Reference("crm.activity", "rep_id", "영업 활동"),
        master.Reference("crm.task", "rep_id", "할 일"),
    ),
    not_found="영업 담당자를 찾을 수 없습니다.",
    duplicate_field="code",
    duplicate_message="이미 있는 담당자 코드입니다.",
    referenced_message="고객사·기회가 걸린 담당자는 삭제할 수 없습니다. 사용 안 함으로 바꾸세요.",
)
ACCOUNT = master.Master(
    module=MODULE,
    table="crm.account",
    columns=(
        "code",
        "name",
        "industry",
        "business_no",
        "address",
        "tags",
        "rep_id",
        # 읽기만 한다. ERP가 "CRM에서 가져오기"로 거래처를 만들 때 붙이는 칸이라
        # 화면 본문(schema.AccountCreate/Update)에는 없다 — 보여 주기만 한다.
        "erp_partner_code",
        "is_active",
    ),
    sort={"code": "code", "name": "name", "industry": "industry"},
    default_sort="code ASC",
    unique=("code",),
    filters={"active": "is_active"},
    references=(
        master.Reference("crm.contact", "account_id", "고객 담당자"),
        master.Reference("crm.opportunity", "account_id", "영업 기회"),
        master.Reference("crm.lead", "converted_account_id", "전환한 리드"),
        master.Reference("crm.activity", "account_id", "영업 활동"),
        master.Reference("crm.task", "account_id", "할 일"),
        master.Reference("crm.inquiry", "account_id", "고객 문의"),
    ),
    not_found="고객사를 찾을 수 없습니다.",
    duplicate_field="code",
    duplicate_message="이미 있는 고객사 코드입니다.",
    referenced_message="담당자나 기회가 걸린 고객사는 삭제할 수 없습니다. 사용 안 함으로 바꾸세요.",
)


CAMPAIGN = master.Master(
    module=MODULE,
    table="crm.campaign",
    columns=("code", "name", "kind", "start_on", "end_on", "budget"),
    sort={"code": "code", "name": "name", "startOn": "start_on"},
    default_sort="start_on DESC",
    unique=("code",),
    filters={"kind": "kind"},
    references=(
        master.Reference("crm.lead", "campaign_id", "잠재 고객"),
        master.Reference("crm.opportunity", "campaign_id", "영업 기회"),
    ),
    not_found="캠페인을 찾을 수 없습니다.",
    duplicate_field="code",
    duplicate_message="이미 있는 캠페인 코드입니다.",
    referenced_message="리드나 기회가 걸린 캠페인은 삭제할 수 없습니다.",
)


def _check_rep(connection, scoped, merged, _current, _row_id) -> None:
    if not _exists(connection, scoped, "crm.sales_rep", merged.get("rep_id")):
        raise _invalid("rep_id", "현재 공간의 영업 담당자를 고르세요.")


def _crud(declared: master.Master, check: master.Check | None = None):
    """목록·등록·수정·삭제 네 함수를 한 벌로. 세 표가 같은 모양이다."""

    def listing(context: AuthContext, **kwargs):
        return master.listing(declared, context, **kwargs)

    def create(context: AuthContext, values: dict[str, Any], key: str):
        return master.create(declared, context, values, key, check=check)

    def update(context: AuthContext, row_id: int, values: dict[str, Any], key: str):
        return master.update(declared, context, row_id, values, key, check=check)

    def delete(context: AuthContext, row_id: int, key: str) -> None:
        master.delete(declared, context, row_id, key)

    return listing, create, update, delete


reps, create_rep, update_rep, delete_rep = _crud(SALES_REP)
campaigns, create_campaign, update_campaign, delete_campaign = _crud(CAMPAIGN)
accounts, create_account, update_account, delete_account = _crud(ACCOUNT, _check_rep)
