"""영업 활동·할 일·고객 문의 (DSN-25 F21·F22·F31·F32·Q4, 화면 CR-06·CR-07).

**활동은 기록이다.** 메일을 보내거나 캘린더에 넣지 않는다(범위 밖) — 만나고 통화한 것을
적어 두는 곳이다. 그래서 고객사·기회·리드 **가운데 하나 이상**에 반드시 걸린다. 아무 데도
안 걸린 활동은 나중에 찾을 수 없다.

**문의는 접수 → 답변 → 종결이다.** 품질 문의만 "QMS 클레임으로 전환"할 수 있고, 전환하면
**QMS가 가져가 접수한다**(Q4) — 클레임은 QMS 소유이고 CRM은 진행만 읽는다.

전환은 **접수 상태에서만** 한다. 답변한 문의는 CRM이 이미 처리한 것이고, DB도 그렇게 막는다
(답변이 달린 채로는 전환 상태가 성립하지 않는다).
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

# 할 일이 옮겨 갈 수 있는 길. 끝낸 것은 되돌릴 수 있지만 취소는 되돌리지 않는다.
TASK_MOVES = {("OPEN", "DONE"), ("DONE", "OPEN"), ("OPEN", "CANCELLED")}

_ACTIVITY_SQL = """
SELECT v.id, v.kind, v.subject, v.note, v.result, v.occurred_at, v.created_at,
       v.rep_id, v.account_id, v.opportunity_id, v.lead_id,
       r.code rep_code, r.name rep_name, a.code account_code, a.name account_name,
       o.opp_no, o.title opp_title, l.lead_no, l.company_name lead_company
FROM crm.activity v
JOIN crm.sales_rep r ON r.workspace_id=v.workspace_id
 AND r.generation_id=v.generation_id AND r.id=v.rep_id
LEFT JOIN crm.account a ON a.workspace_id=v.workspace_id
 AND a.generation_id=v.generation_id AND a.id=v.account_id
LEFT JOIN crm.opportunity o ON o.workspace_id=v.workspace_id
 AND o.generation_id=v.generation_id AND o.id=v.opportunity_id
LEFT JOIN crm.lead l ON l.workspace_id=v.workspace_id
 AND l.generation_id=v.generation_id AND l.id=v.lead_id
WHERE v.workspace_id=:w AND v.generation_id=:g
"""
_TASK_SQL = """
SELECT t.id, t.title, t.due_on, t.status, t.done_at, t.created_at,
       t.rep_id, t.account_id, t.opportunity_id,
       r.code rep_code, r.name rep_name, a.code account_code, a.name account_name,
       o.opp_no, o.title opp_title
FROM crm.task t
JOIN crm.sales_rep r ON r.workspace_id=t.workspace_id
 AND r.generation_id=t.generation_id AND r.id=t.rep_id
LEFT JOIN crm.account a ON a.workspace_id=t.workspace_id
 AND a.generation_id=t.generation_id AND a.id=t.account_id
LEFT JOIN crm.opportunity o ON o.workspace_id=t.workspace_id
 AND o.generation_id=t.generation_id AND o.id=t.opportunity_id
WHERE t.workspace_id=:w AND t.generation_id=:g
"""
_INQUIRY_SQL = """
SELECT i.id, i.inquiry_no, i.kind, i.subject, i.content, i.item_code, i.lot_no,
       i.received_at, i.status, i.answer, i.answered_at, i.closed_at, i.created_at,
       i.account_id, i.contact_id,
       a.code account_code, a.name account_name, a.erp_partner_code, c.name contact_name
FROM crm.inquiry i
JOIN crm.account a ON a.workspace_id=i.workspace_id
 AND a.generation_id=i.generation_id AND a.id=i.account_id
LEFT JOIN crm.contact c ON c.workspace_id=i.workspace_id
 AND c.generation_id=i.generation_id AND c.id=i.contact_id
WHERE i.workspace_id=:w AND i.generation_id=:g
"""


def _rows(connection: Connection, scoped: AuthContext, sql: str, **params: Any):
    found = connection.execute(text(sql), {**_scope(scoped), **params}).mappings()
    return [present(row) for row in found]


def _links(connection: Connection, scoped: AuthContext, values: dict[str, Any]) -> None:
    for column, table, what in (
        ("rep_id", "crm.sales_rep", "영업 담당자"),
        ("account_id", "crm.account", "고객사"),
        ("opportunity_id", "crm.opportunity", "영업 기회"),
        ("lead_id", "crm.lead", "잠재 고객"),
    ):
        if column in values and not _exists(connection, scoped, table, values[column]):
            raise _invalid(column, f"현재 공간의 {what}을(를) 고르세요.")


# ---- 영업 활동 (CR-06) ----
def activities(context: AuthContext) -> list[dict[str, Any]]:
    with read() as connection:
        scoped = read_scope(connection, context, MODULE)
        return _rows(
            connection,
            scoped,
            _ACTIVITY_SQL + " ORDER BY v.occurred_at DESC, v.id DESC",
        )


def create_activity(context: AuthContext, values: dict[str, Any], key: str):
    """활동 한 건. **고객사·기회·리드 가운데 하나 이상**에 걸어야 한다."""

    def run(connection: Connection, scoped: AuthContext):
        _links(connection, scoped, values)
        if not any(
            values.get(column) for column in ("account_id", "opportunity_id", "lead_id")
        ):
            raise _invalid(
                "account_id", "고객사·기회·잠재 고객 가운데 하나 이상에 연결하세요."
            )
        new_id = connection.execute(
            text(
                "INSERT INTO crm.activity (workspace_id, generation_id, kind, subject, "
                "note, result, rep_id, account_id, opportunity_id, lead_id, "
                "occurred_at) VALUES (:w, :g, :kind, :subject, :note, :result, :rep, "
                ":account, :opp, :lead, :occurred) RETURNING id"
            ),
            {
                **_scope(scoped),
                "kind": values["kind"],
                "subject": values["subject"],
                "note": values.get("note"),
                "result": values.get("result"),
                "rep": values["rep_id"],
                "account": values.get("account_id"),
                "opp": values.get("opportunity_id"),
                "lead": values.get("lead_id"),
                "occurred": values["occurred_at"],
            },
        ).scalar_one()
        found = _row(connection, scoped, _ACTIVITY_SQL + " AND v.id=:id", id=new_id)
        return present(found), "crm_activity", new_id

    return action(MODULE, context, "crm.activity.create", key, values, run, 201)


def delete_activity(context: AuthContext, activity_id: int, key: str):
    """잘못 적은 활동은 지운다 — 기록이지 전표가 아니다."""

    def run(connection: Connection, scoped: AuthContext):
        removed = connection.execute(
            text(f"DELETE FROM crm.activity WHERE {_S} AND id=:id"),
            {**_scope(scoped), "id": activity_id},
        ).rowcount
        if not removed:
            raise _missing("영업 활동을 찾을 수 없습니다.")
        return None, "crm_activity", activity_id

    return action(MODULE, context, "crm.activity.delete", key, {"id": activity_id}, run)


# ---- 할 일 (CR-06) ----
def tasks(context: AuthContext) -> list[dict[str, Any]]:
    """남은 것이 위로 온다 — 기한이 가까운 순."""
    with read() as connection:
        scoped = read_scope(connection, context, MODULE)
        return _rows(
            connection,
            scoped,
            _TASK_SQL + " ORDER BY (t.status='OPEN') DESC, t.due_on, t.id",
        )


def create_task(context: AuthContext, values: dict[str, Any], key: str):
    def run(connection: Connection, scoped: AuthContext):
        _links(connection, scoped, values)
        new_id = connection.execute(
            text(
                "INSERT INTO crm.task (workspace_id, generation_id, title, due_on, "
                "rep_id, account_id, opportunity_id) VALUES "
                "(:w, :g, :title, :due_on, :rep, :account, :opp) RETURNING id"
            ),
            {
                **_scope(scoped),
                "title": values["title"],
                "due_on": values["due_on"],
                "rep": values["rep_id"],
                "account": values.get("account_id"),
                "opp": values.get("opportunity_id"),
            },
        ).scalar_one()
        return _rows(connection, scoped, _TASK_SQL), "crm_task", new_id

    return action(MODULE, context, "crm.task.create", key, values, run, 201)


def move_task(context: AuthContext, task_id: int, to: str, key: str):
    """끝냄·되돌림·취소. **취소는 되돌리지 않는다** — 다시 할 일이면 새로 적는다."""

    def run(connection: Connection, scoped: AuthContext):
        found = _row(
            connection,
            scoped,
            f"SELECT id, status FROM crm.task WHERE {_S} AND id=:id",
            id=task_id,
        )
        if found is None:
            raise _missing("할 일을 찾을 수 없습니다.")
        if (found["status"], to) not in TASK_MOVES:
            raise _conflict(
                "그 상태로는 옮길 수 없습니다.",
                "TASK_MOVE_NOT_ALLOWED",
                current=found["status"],
            )
        connection.execute(
            text(
                "UPDATE crm.task SET status=:to, done_at="
                + ("clock_timestamp()" if to == "DONE" else "NULL")
                + f" WHERE {_S} AND id=:id"
            ),
            {**_scope(scoped), "id": task_id, "to": to},
        )
        return _rows(connection, scoped, _TASK_SQL), "crm_task", task_id

    return action(MODULE, context, "crm.task.move", key, {"id": task_id, "to": to}, run)


# ---- 고객 문의 (CR-07) ----
def inquiries(context: AuthContext) -> list[dict[str, Any]]:
    with read() as connection:
        scoped = read_scope(connection, context, MODULE)
        return _rows(connection, scoped, _INQUIRY_SQL + " ORDER BY i.inquiry_no DESC")


def _inquiry(connection: Connection, scoped: AuthContext, inquiry_id: int):
    found = _row(connection, scoped, _INQUIRY_SQL + " AND i.id=:id", id=inquiry_id)
    if found is None:
        raise _missing("고객 문의를 찾을 수 없습니다.")
    return present(found)


def create_inquiry(context: AuthContext, values: dict[str, Any], key: str):
    """문의 한 건. 번호는 서버가 센다(`INQ-YYYYMMDD-NNN`)."""

    def run(connection: Connection, scoped: AuthContext):
        if not _exists(connection, scoped, "crm.account", values["account_id"]):
            raise _invalid("account_id", "현재 공간의 고객사를 고르세요.")
        if not _exists(connection, scoped, "crm.contact", values.get("contact_id")):
            raise _invalid("contact_id", "현재 공간의 고객 담당자를 고르세요.")
        no = next_no(connection, scoped, "crm.inquiry", "inquiry_no", "INQ")
        new_id = connection.execute(
            text(
                "INSERT INTO crm.inquiry (workspace_id, generation_id, inquiry_no, "
                "account_id, contact_id, kind, subject, content, item_code, lot_no, "
                "received_at) VALUES (:w, :g, :no, :account, :contact, :kind, "
                ":subject, :content, :item, :lot, clock_timestamp()) RETURNING id"
            ),
            {
                **_scope(scoped),
                "no": no,
                "account": values["account_id"],
                "contact": values.get("contact_id"),
                "kind": values["kind"],
                "subject": values["subject"],
                "content": values["content"],
                "item": values.get("item_code"),
                "lot": values.get("lot_no"),
            },
        ).scalar_one()
        return _inquiry(connection, scoped, new_id), "crm_inquiry", new_id

    return action(MODULE, context, "crm.inquiry.create", key, values, run, 201)


def answer_inquiry(context: AuthContext, inquiry_id: int, answer: str, key: str):
    """접수 → 답변. 답변을 적어야 종결할 수 있다."""

    def run(connection: Connection, scoped: AuthContext):
        found = _inquiry(connection, scoped, inquiry_id)
        if found["status"] != "OPEN":
            raise _conflict(
                "접수 중인 문의만 답변합니다.", "NOT_OPEN", current=found["status"]
            )
        connection.execute(
            text(
                "UPDATE crm.inquiry SET status='ANSWERED', answer=:answer, "
                f"answered_at=clock_timestamp() WHERE {_S} AND id=:id"
            ),
            {**_scope(scoped), "id": inquiry_id, "answer": answer},
        )
        return _inquiry(connection, scoped, inquiry_id), "crm_inquiry", inquiry_id

    body = {"id": inquiry_id, "answer": answer}
    return action(MODULE, context, "crm.inquiry.answer", key, body, run)


def close_inquiry(context: AuthContext, inquiry_id: int, key: str):
    def run(connection: Connection, scoped: AuthContext):
        found = _inquiry(connection, scoped, inquiry_id)
        if found["status"] != "ANSWERED":
            raise _conflict(
                "답변한 문의만 종결합니다.", "NOT_ANSWERED", current=found["status"]
            )
        connection.execute(
            text(
                "UPDATE crm.inquiry SET status='CLOSED', "
                f"closed_at=clock_timestamp() WHERE {_S} AND id=:id"
            ),
            {**_scope(scoped), "id": inquiry_id},
        )
        return _inquiry(connection, scoped, inquiry_id), "crm_inquiry", inquiry_id

    return action(MODULE, context, "crm.inquiry.close", key, {"id": inquiry_id}, run)


def transfer_inquiry(context: AuthContext, inquiry_id: int, key: str):
    """품질 문의를 QMS 클레임 후보로 넘긴다(Q4). **접수 상태에서만.**

    답변한 문의는 CRM이 이미 처리한 것이고, DB도 그렇게 막는다 — 답변이 달린 채로는
    전환 상태가 성립하지 않는다. 넘긴 뒤 접수·진행은 **QMS가 소유한다.**
    """

    def run(connection: Connection, scoped: AuthContext):
        found = _inquiry(connection, scoped, inquiry_id)
        if found["kind"] != "QUALITY":
            raise _conflict(
                "품질 문의만 QMS로 넘깁니다.", "NOT_QUALITY", current=found["kind"]
            )
        if found["status"] != "OPEN":
            raise _conflict(
                "접수 중인 문의만 넘깁니다. 답변한 문의는 CRM에서 끝냅니다.",
                "NOT_OPEN",
                current=found["status"],
            )
        connection.execute(
            text(
                "UPDATE crm.inquiry SET status='TRANSFERRED', "
                f"closed_at=clock_timestamp() WHERE {_S} AND id=:id"
            ),
            {**_scope(scoped), "id": inquiry_id},
        )
        return _inquiry(connection, scoped, inquiry_id), "crm_inquiry", inquiry_id

    return action(MODULE, context, "crm.inquiry.transfer", key, {"id": inquiry_id}, run)


# ---- 캠페인 성과 (CR-08) ----
_PERFORMANCE = """
SELECT (SELECT count(*) FROM crm.lead l
         WHERE l.workspace_id=:w AND l.generation_id=:g AND l.campaign_id=:id
       ) lead_count,
       (SELECT count(*) FROM crm.lead l
         WHERE l.workspace_id=:w AND l.generation_id=:g AND l.campaign_id=:id
           AND l.status='CONVERTED') converted_count,
       (SELECT count(*) FROM crm.opportunity o
         WHERE o.workspace_id=:w AND o.generation_id=:g AND o.campaign_id=:id
       ) opportunity_count,
       (SELECT coalesce(sum(o.amount), 0) FROM crm.opportunity o
         WHERE o.workspace_id=:w AND o.generation_id=:g AND o.campaign_id=:id
           AND o.stage='WON') won_amount
"""


def performance(context: AuthContext, campaign_id: int) -> dict[str, Any]:
    """캠페인 성과 — 리드·전환·기회·수주 금액(F42). **조회 계산이고 저장하지 않는다.**

    전환율은 리드가 없으면 비율이 아니라 None이다 — 0%와 '아직 리드가 없다'는 다른 말이다.
    """
    with read() as connection:
        scoped = read_scope(connection, context, MODULE)
        if not _exists(connection, scoped, "crm.campaign", campaign_id):
            raise _missing("캠페인을 찾을 수 없습니다.")
        row = (
            connection.execute(
                text(_PERFORMANCE), {**_scope(scoped), "id": campaign_id}
            )
            .mappings()
            .one()
        )
        leads = row["lead_count"]
        return {
            "campaignId": campaign_id,
            "leadCount": leads,
            "convertedCount": row["converted_count"],
            "conversionRate": None
            if not leads
            else round(row["converted_count"] * 100 / leads, 1),
            "opportunityCount": row["opportunity_count"],
            "wonAmount": str(row["won_amount"]),
        }
