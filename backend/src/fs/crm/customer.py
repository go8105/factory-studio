"""잠재 고객과 고객 담당자 (DSN-25 F01·F03, 화면 CR-02·CR-03).

    신규(NEW) → 접촉(CONTACTED) → 자격 확인(QUALIFIED) → 전환(CONVERTED) / 실격(DISQUALIFIED)

**전환이 곧 고객사 생성이다.** 따로 "고객사 만들기"를 누르게 하지 않는다 — 자격을 확인한
리드를 전환하면 그 자리에서 고객사와 주 담당자가 생기고 리드가 닫힌다. 리드에 적어 둔
연락처가 그대로 첫 담당자가 된다.

**닫힌 리드는 고치지 않는다.** 전환·실격은 되돌리지 않고, 다시 하려면 새 리드를 적는다
(PLM ECR과 같은 규칙).

주 담당자는 고객사당 하나다(부분 유니크). 새로 세울 때는 **먼저 기존 것을 내리고** 올린다 —
순서가 거꾸로면 DB가 거부한다.
"""

from __future__ import annotations

from typing import Any

from sqlalchemy import Connection, text

from fs.common.auth import AuthContext
from fs.common.engine import action, read
from fs.common.master import present
from fs.common.scope import read_scope
from fs.crm.service import (
    _S,
    MODULE,
    _conflict,
    _exists,
    _invalid,
    _missing,
    _row,
    _scope,
    next_no,
)

# 아직 닫히지 않은 리드. 여기서만 고칠 수 있다.
OPEN = ("NEW", "CONTACTED", "QUALIFIED")
# 옮길 수 있는 길. 되돌리기는 없다 — 닫힌 리드는 기록이다.
MOVES = {
    ("NEW", "CONTACTED"),
    ("CONTACTED", "QUALIFIED"),
    ("QUALIFIED", "CONTACTED"),
    ("NEW", "DISQUALIFIED"),
    ("CONTACTED", "DISQUALIFIED"),
    ("QUALIFIED", "DISQUALIFIED"),
}

_LEAD_SQL = """
SELECT l.id, l.lead_no, l.company_name, l.contact_name, l.phone, l.email,
       l.source, l.interest, l.status, l.closed_at, l.disqualify_reason,
       l.campaign_id, l.rep_id, l.converted_account_id, l.created_at,
       c.name campaign_name, r.code rep_code, r.name rep_name,
       a.code account_code, a.name account_name
FROM crm.lead l
LEFT JOIN crm.campaign c ON c.workspace_id=l.workspace_id
 AND c.generation_id=l.generation_id AND c.id=l.campaign_id
LEFT JOIN crm.sales_rep r ON r.workspace_id=l.workspace_id
 AND r.generation_id=l.generation_id AND r.id=l.rep_id
LEFT JOIN crm.account a ON a.workspace_id=l.workspace_id
 AND a.generation_id=l.generation_id AND a.id=l.converted_account_id
WHERE l.workspace_id=:w AND l.generation_id=:g
"""
_CONTACT_SQL = """
SELECT id, account_id, name, title, phone, email, is_primary, created_at
FROM crm.contact
WHERE workspace_id=:w AND generation_id=:g AND account_id=:id
ORDER BY is_primary DESC, id
"""


def _rows(connection: Connection, scoped: AuthContext, sql: str, **params: Any):
    found = connection.execute(text(sql), {**_scope(scoped), **params}).mappings()
    return [present(row) for row in found]


# ---- 잠재 고객 (CR-02) ----
def leads(context: AuthContext) -> list[dict[str, Any]]:
    with read() as connection:
        scoped = read_scope(connection, context, MODULE)
        return _rows(connection, scoped, _LEAD_SQL + " ORDER BY l.lead_no DESC")


def _lead(connection: Connection, scoped: AuthContext, lead_id: int) -> dict[str, Any]:
    found = _row(connection, scoped, _LEAD_SQL + " AND l.id=:id", id=lead_id)
    if found is None:
        raise _missing("잠재 고객을 찾을 수 없습니다.")
    return present(found)


def _refs(connection: Connection, scoped: AuthContext, values: dict[str, Any]) -> None:
    if not _exists(connection, scoped, "crm.sales_rep", values.get("rep_id")):
        raise _invalid("rep_id", "현재 공간의 영업 담당자를 고르세요.")
    if not _exists(connection, scoped, "crm.campaign", values.get("campaign_id")):
        raise _invalid("campaign_id", "현재 공간의 캠페인을 고르세요.")


def create_lead(context: AuthContext, values: dict[str, Any], key: str):
    """리드 한 건. 번호는 서버가 센다(`LD-YYYYMMDD-NNN`)."""

    def run(connection: Connection, scoped: AuthContext):
        _refs(connection, scoped, values)
        no = next_no(connection, scoped, "crm.lead", "lead_no", "LD")
        lead_id = connection.execute(
            text(
                "INSERT INTO crm.lead (workspace_id, generation_id, lead_no, "
                "company_name, contact_name, phone, email, source, campaign_id, "
                "interest, rep_id) VALUES (:w, :g, :no, :company, :contact, :phone, "
                ":email, :source, :campaign, :interest, :rep) RETURNING id"
            ),
            {
                **_scope(scoped),
                "no": no,
                "company": values["company_name"],
                "contact": values["contact_name"],
                "phone": values.get("phone"),
                "email": values.get("email"),
                "source": values["source"],
                "campaign": values.get("campaign_id"),
                "interest": values.get("interest"),
                "rep": values.get("rep_id"),
            },
        ).scalar_one()
        return _lead(connection, scoped, lead_id), "crm_lead", lead_id

    return action(MODULE, context, "crm.lead.create", key, values, run, 201)


def _open_lead(connection: Connection, scoped: AuthContext, lead_id: int):
    found = _lead(connection, scoped, lead_id)
    if found["status"] not in OPEN:
        raise _conflict(
            "닫힌 잠재 고객은 고칠 수 없습니다. 새로 적으세요.",
            "LEAD_CLOSED",
            current=found["status"],
        )
    return found


def update_lead(context: AuthContext, lead_id: int, values: dict[str, Any], key: str):
    """회사·연락처·출처·관심·담당. 닫히기 전까지만."""

    def run(connection: Connection, scoped: AuthContext):
        _open_lead(connection, scoped, lead_id)
        _refs(connection, scoped, values)
        changed = {
            k: v
            for k, v in values.items()
            if k
            in (
                "company_name",
                "contact_name",
                "phone",
                "email",
                "source",
                "campaign_id",
                "interest",
                "rep_id",
            )
        }
        if changed:
            sets = ", ".join(f"{column}=:{column}" for column in changed)
            connection.execute(
                text(f"UPDATE crm.lead SET {sets} WHERE {_S} AND id=:id"),
                {**_scope(scoped), "id": lead_id, **changed},
            )
        return _lead(connection, scoped, lead_id), "crm_lead", lead_id

    body = {"id": lead_id, **values}
    return action(MODULE, context, "crm.lead.update", key, body, run)


def move_lead(context: AuthContext, lead_id: int, values: dict[str, Any], key: str):
    """상태를 옮긴다. **전환은 여기 없다** — 고객사를 만들어야 해서 `convert_lead`가 한다."""

    def run(connection: Connection, scoped: AuthContext):
        found = _lead(connection, scoped, lead_id)
        to = values["to"]
        if (found["status"], to) not in MOVES:
            raise _conflict(
                "그 상태로는 옮길 수 없습니다.",
                "LEAD_MOVE_NOT_ALLOWED",
                current=found["status"],
            )
        reason = (values.get("reason") or "").strip() or None
        if to == "DISQUALIFIED" and not reason:
            raise _invalid("reason", "실격 사유를 적으세요.")
        connection.execute(
            text(
                "UPDATE crm.lead SET status=:to, disqualify_reason=:reason, "
                "closed_at="
                + ("clock_timestamp()" if to == "DISQUALIFIED" else "NULL")
                + f" WHERE {_S} AND id=:id"
            ),
            {**_scope(scoped), "id": lead_id, "to": to, "reason": reason},
        )
        return _lead(connection, scoped, lead_id), "crm_lead", lead_id

    body = {"id": lead_id, **values}
    return action(MODULE, context, "crm.lead.move", key, body, run)


def convert_lead(context: AuthContext, lead_id: int, values: dict[str, Any], key: str):
    """자격 확인한 리드를 고객사로. **고객사와 주 담당자가 이 자리에서 함께 생긴다.**"""

    def run(connection: Connection, scoped: AuthContext):
        found = _lead(connection, scoped, lead_id)
        if found["status"] != "QUALIFIED":
            raise _conflict(
                "자격을 확인한 잠재 고객만 전환합니다.",
                "LEAD_NOT_QUALIFIED",
                current=found["status"],
            )
        code = values["code"]
        if _row(
            connection,
            scoped,
            f"SELECT 1 one FROM crm.account WHERE {_S} AND code=:code",
            code=code,
        ):
            raise _invalid("code", "이미 있는 고객사 코드입니다.")
        account_id = connection.execute(
            text(
                "INSERT INTO crm.account (workspace_id, generation_id, code, name, "
                "industry, business_no, address, tags, rep_id) VALUES "
                "(:w, :g, :code, :name, :industry, :business_no, :address, :tags, :rep)"
                " RETURNING id"
            ),
            {
                **_scope(scoped),
                "code": code,
                "name": values.get("name") or found["companyName"],
                "industry": values.get("industry"),
                "business_no": values.get("business_no"),
                "address": values.get("address"),
                "tags": values.get("tags"),
                # 담당은 리드에 적힌 사람을 그대로 이어받는다.
                "rep": found["repId"],
            },
        ).scalar_one()
        # 리드에 적어 둔 연락처가 첫 담당자다. 다시 적게 하지 않는다.
        connection.execute(
            text(
                "INSERT INTO crm.contact (workspace_id, generation_id, account_id, "
                "name, phone, email, is_primary) VALUES "
                "(:w, :g, :account, :name, :phone, :email, true)"
            ),
            {
                **_scope(scoped),
                "account": account_id,
                "name": found["contactName"],
                "phone": found["phone"],
                "email": found["email"],
            },
        )
        connection.execute(
            text(
                "UPDATE crm.lead SET status='CONVERTED', converted_account_id=:account, "
                f"closed_at=clock_timestamp() WHERE {_S} AND id=:id"
            ),
            {**_scope(scoped), "id": lead_id, "account": account_id},
        )
        return _lead(connection, scoped, lead_id), "crm_account", account_id

    body = {"id": lead_id, **values}
    return action(MODULE, context, "crm.lead.convert", key, body, run, 201)


# ---- 고객 담당자 (CR-03) ----
def contacts(context: AuthContext, account_id: int) -> list[dict[str, Any]]:
    """한 고객사의 담당자. 주 담당자가 맨 위로 온다."""
    with read() as connection:
        scoped = read_scope(connection, context, MODULE)
        return _rows(connection, scoped, _CONTACT_SQL, id=account_id)


def _account_exists(connection: Connection, scoped: AuthContext, account_id: int):
    if not _exists(connection, scoped, "crm.account", account_id):
        raise _missing("고객사를 찾을 수 없습니다.")


def _clear_primary(connection: Connection, scoped: AuthContext, account_id: int):
    """주 담당자를 **먼저 내린다** — 고객사당 하나라는 부분 유니크가 반대 순서를 거부한다."""
    connection.execute(
        text(
            f"UPDATE crm.contact SET is_primary=false WHERE {_S} "
            "AND account_id=:account AND is_primary"
        ),
        {**_scope(scoped), "account": account_id},
    )


def add_contact(
    context: AuthContext, account_id: int, values: dict[str, Any], key: str
):
    """담당자 한 명. 주 담당자로 넣으면 기존 주 담당자가 일반으로 내려온다."""

    def run(connection: Connection, scoped: AuthContext):
        _account_exists(connection, scoped, account_id)
        primary = bool(values.get("is_primary"))
        if primary:
            _clear_primary(connection, scoped, account_id)
        connection.execute(
            text(
                "INSERT INTO crm.contact (workspace_id, generation_id, account_id, "
                "name, title, phone, email, is_primary) VALUES "
                "(:w, :g, :account, :name, :title, :phone, :email, :primary)"
            ),
            {
                **_scope(scoped),
                "account": account_id,
                "name": values["name"],
                "title": values.get("title"),
                "phone": values.get("phone"),
                "email": values.get("email"),
                "primary": primary,
            },
        )
        return _rows(connection, scoped, _CONTACT_SQL, id=account_id), "crm_contact", 0

    body = {"account": account_id, **values}
    return action(MODULE, context, "crm.contact.add", key, body, run, 201)


def _contact(connection: Connection, scoped: AuthContext, contact_id: int):
    found = _row(
        connection,
        scoped,
        f"SELECT id, account_id, is_primary FROM crm.contact WHERE {_S} AND id=:id",
        id=contact_id,
    )
    if found is None:
        raise _missing("고객 담당자를 찾을 수 없습니다.")
    return found


def update_contact(
    context: AuthContext, contact_id: int, values: dict[str, Any], key: str
):
    def run(connection: Connection, scoped: AuthContext):
        found = _contact(connection, scoped, contact_id)
        account_id = found["account_id"]
        changed = {
            k: v
            for k, v in values.items()
            if k in ("name", "title", "phone", "email", "is_primary")
        }
        if changed.get("is_primary"):
            _clear_primary(connection, scoped, account_id)
        if changed:
            sets = ", ".join(f"{column}=:{column}" for column in changed)
            connection.execute(
                text(f"UPDATE crm.contact SET {sets} WHERE {_S} AND id=:id"),
                {**_scope(scoped), "id": contact_id, **changed},
            )
        return _rows(connection, scoped, _CONTACT_SQL, id=account_id), "crm_contact", 0

    body = {"id": contact_id, **values}
    return action(MODULE, context, "crm.contact.update", key, body, run)


def delete_contact(context: AuthContext, contact_id: int, key: str):
    def run(connection: Connection, scoped: AuthContext):
        found = _contact(connection, scoped, contact_id)
        account_id = found["account_id"]
        connection.execute(
            text(f"DELETE FROM crm.contact WHERE {_S} AND id=:id"),
            {**_scope(scoped), "id": contact_id},
        )
        return _rows(connection, scoped, _CONTACT_SQL, id=account_id), "crm_contact", 0

    return action(MODULE, context, "crm.contact.delete", key, {"id": contact_id}, run)
