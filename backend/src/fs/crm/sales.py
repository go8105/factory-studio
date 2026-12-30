"""영업 기회와 파이프라인 (DSN-25 F11~F16·Q2·Q3, 화면 CR-04·CR-05).

    발굴(10%) → 자격(20%) → 제안(40%) → 견적(60%) → 협상(80%) → 수주(100%) / 실주(0%)

**단계를 옮기면 그 단계의 기본 확률로 돌아간다.** 조정은 그 뒤에 한다 — 안 그러면 뒤로
갔다 온 기회만 옛 확률을 들고 있어 예측이 조용히 틀린다.

**열린 다섯 단계 사이는 자유롭게 오간다**(칸반). 수주·실주는 닫는 것이라 되돌리지 않는다.
수주는 **ERP 수주 번호가 있어야** 성립한다(DB CHECK) — 1f에서 ERP 수주를 읽어 고르게 되고,
그전에는 사람이 적는다. 실주는 사유가 필요하다.

**단계 이력은 추가만 한다.** 만들 때 첫 줄(없음 → 발굴)을 넣어 정체 기간의 출발점을 준다.

견적 요청은 **견적 단계에서만**, 기회당 **열린 것 하나**다(부분 유니크). 품목은 그때의
스냅샷이라 뒤에 기회 품목이 바뀌어도 움직이지 않는다 — ERP가 그것을 가져가 견적을 만든다(Q2).
"""

from __future__ import annotations

from datetime import date
from typing import Any

from sqlalchemy import Connection, text

from fs.common.auth import AuthContext
from fs.common.clock import business_today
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

# 단계별 기본 확률(Q3). 단계를 옮기면 이 값으로 돌아간다.
PROBABILITY = {
    "DISCOVERY": 10,
    "QUALIFY": 20,
    "PROPOSAL": 40,
    "QUOTE": 60,
    "NEGOTIATION": 80,
    "WON": 100,
    "LOST": 0,
}
# 아직 닫히지 않은 단계. 이 다섯 사이는 자유롭게 오간다(칸반).
OPEN_STAGES = ("DISCOVERY", "QUALIFY", "PROPOSAL", "QUOTE", "NEGOTIATION")
# 30일 넘게 그 단계에 머물면 정체로 센다(F53).
STALE_DAYS = 30

_OPP_SQL = """
SELECT o.id, o.opp_no, o.title, o.stage, o.probability, o.amount, o.currency,
       o.expected_close_on, o.competitor, o.lost_reason, o.erp_order_no,
       o.closed_at, o.created_at, o.account_id, o.rep_id, o.campaign_id,
       a.code account_code, a.name account_name, a.erp_partner_code,
       r.code rep_code, r.name rep_name, c.name campaign_name,
       (SELECT count(*) FROM crm.opportunity_item i
         WHERE i.workspace_id=o.workspace_id AND i.generation_id=o.generation_id
           AND i.opportunity_id=o.id) item_count,
       (SELECT q.request_no FROM crm.quote_request q
         WHERE q.workspace_id=o.workspace_id AND q.generation_id=o.generation_id
           AND q.opportunity_id=o.id AND q.status='OPEN') open_request_no,
       (SELECT max(h.changed_at) FROM crm.stage_history h
         WHERE h.workspace_id=o.workspace_id AND h.generation_id=o.generation_id
           AND h.opportunity_id=o.id) stage_since
FROM crm.opportunity o
JOIN crm.account a ON a.workspace_id=o.workspace_id
 AND a.generation_id=o.generation_id AND a.id=o.account_id
JOIN crm.sales_rep r ON r.workspace_id=o.workspace_id
 AND r.generation_id=o.generation_id AND r.id=o.rep_id
LEFT JOIN crm.campaign c ON c.workspace_id=o.workspace_id
 AND c.generation_id=o.generation_id AND c.id=o.campaign_id
WHERE o.workspace_id=:w AND o.generation_id=:g
"""
_ITEM_SQL = """
SELECT id, line_no, item_code, item_name, qty, target_price
FROM crm.opportunity_item
WHERE workspace_id=:w AND generation_id=:g AND opportunity_id=:id
ORDER BY line_no
"""
_HISTORY_SQL = """
SELECT id, from_stage, to_stage, changed_at
FROM crm.stage_history
WHERE workspace_id=:w AND generation_id=:g AND opportunity_id=:id
ORDER BY changed_at, id
"""
_REQUEST_SQL = """
SELECT q.id, q.request_no, q.requested_at, q.note, q.status, q.cancelled_at,
       (SELECT count(*) FROM crm.quote_request_line l
         WHERE l.workspace_id=q.workspace_id AND l.generation_id=q.generation_id
           AND l.quote_request_id=q.id) line_count
FROM crm.quote_request q
WHERE q.workspace_id=:w AND q.generation_id=:g AND q.opportunity_id=:id
ORDER BY q.requested_at DESC, q.id DESC
"""


def _rows(connection: Connection, scoped: AuthContext, sql: str, **params: Any):
    found = connection.execute(text(sql), {**_scope(scoped), **params}).mappings()
    return [present(row) for row in found]


def _opportunity(connection: Connection, scoped: AuthContext, opp_no: str):
    found = _row(connection, scoped, _OPP_SQL + " AND o.opp_no=:no", no=opp_no)
    if found is None:
        raise _missing("영업 기회를 찾을 수 없습니다.")
    return present(found)


def _open_only(found: dict[str, Any]) -> None:
    if found["stage"] not in OPEN_STAGES:
        raise _conflict(
            "닫힌 기회는 고칠 수 없습니다.",
            "OPPORTUNITY_CLOSED",
            current=found["stage"],
        )


def _history(connection: Connection, scoped: AuthContext, opp_id: int, to: str, frm):
    connection.execute(
        text(
            "INSERT INTO crm.stage_history (workspace_id, generation_id, "
            "opportunity_id, from_stage, to_stage, changed_at) VALUES "
            "(:w, :g, :opp, :frm, :to, clock_timestamp())"
        ),
        {**_scope(scoped), "opp": opp_id, "frm": frm, "to": to},
    )


# ---- 영업 기회 (CR-04) ----
def opportunities(context: AuthContext) -> list[dict[str, Any]]:
    with read() as connection:
        scoped = read_scope(connection, context, MODULE)
        return _rows(connection, scoped, _OPP_SQL + " ORDER BY o.opp_no DESC")


def opportunity(context: AuthContext, opp_no: str) -> dict[str, Any]:
    """상세 — 품목·단계 이력·견적 요청."""
    with read() as connection:
        scoped = read_scope(connection, context, MODULE)
        head = _opportunity(connection, scoped, opp_no)
        return {
            **head,
            "items": _rows(connection, scoped, _ITEM_SQL, id=head["id"]),
            "history": _rows(connection, scoped, _HISTORY_SQL, id=head["id"]),
            "requests": _rows(connection, scoped, _REQUEST_SQL, id=head["id"]),
        }


def create_opportunity(context: AuthContext, values: dict[str, Any], key: str):
    """기회 한 건. 번호는 서버가 세고, 첫 단계 이력도 함께 남긴다."""

    def run(connection: Connection, scoped: AuthContext):
        if not _exists(connection, scoped, "crm.account", values["account_id"]):
            raise _invalid("account_id", "현재 공간의 고객사를 고르세요.")
        if not _exists(connection, scoped, "crm.sales_rep", values["rep_id"]):
            raise _invalid("rep_id", "현재 공간의 영업 담당자를 고르세요.")
        if not _exists(connection, scoped, "crm.campaign", values.get("campaign_id")):
            raise _invalid("campaign_id", "현재 공간의 캠페인을 고르세요.")
        no = next_no(connection, scoped, "crm.opportunity", "opp_no", "OPP")
        opp_id = connection.execute(
            text(
                "INSERT INTO crm.opportunity (workspace_id, generation_id, opp_no, "
                "account_id, title, rep_id, stage, probability, amount, "
                "expected_close_on, campaign_id) VALUES (:w, :g, :no, :account, "
                ":title, :rep, 'DISCOVERY', :probability, :amount, :close_on, "
                ":campaign) RETURNING id"
            ),
            {
                **_scope(scoped),
                "no": no,
                "account": values["account_id"],
                "title": values["title"],
                "rep": values["rep_id"],
                "probability": PROBABILITY["DISCOVERY"],
                "amount": values["amount"],
                "close_on": values["expected_close_on"],
                "campaign": values.get("campaign_id"),
            },
        ).scalar_one()
        # 첫 줄(없음 → 발굴). 정체 기간은 여기서부터 센다.
        _history(connection, scoped, opp_id, "DISCOVERY", None)
        return _opportunity(connection, scoped, no), "crm_opportunity", opp_id

    return action(MODULE, context, "crm.opportunity.create", key, values, run, 201)


def update_opportunity(
    context: AuthContext, opp_no: str, values: dict[str, Any], key: str
):
    """제목·금액·마감일·담당·확률 등. 닫힌 기회는 고치지 않는다."""

    def run(connection: Connection, scoped: AuthContext):
        head = _opportunity(connection, scoped, opp_no)
        _open_only(head)
        if "rep_id" in values and not _exists(
            connection, scoped, "crm.sales_rep", values["rep_id"]
        ):
            raise _invalid("rep_id", "현재 공간의 영업 담당자를 고르세요.")
        if "campaign_id" in values and not _exists(
            connection, scoped, "crm.campaign", values["campaign_id"]
        ):
            raise _invalid("campaign_id", "현재 공간의 캠페인을 고르세요.")
        changed = {
            k: v
            for k, v in values.items()
            if k
            in (
                "title",
                "rep_id",
                "probability",
                "amount",
                "expected_close_on",
                "campaign_id",
                "competitor",
            )
        }
        if changed:
            sets = ", ".join(f"{column}=:{column}" for column in changed)
            connection.execute(
                text(f"UPDATE crm.opportunity SET {sets} WHERE {_S} AND id=:id"),
                {**_scope(scoped), "id": head["id"], **changed},
            )
        return _opportunity(connection, scoped, opp_no), "crm_opportunity", head["id"]

    body = {"opp": opp_no, **values}
    return action(MODULE, context, "crm.opportunity.update", key, body, run)


def move_stage(context: AuthContext, opp_no: str, values: dict[str, Any], key: str):
    """단계를 옮긴다. **확률은 그 단계의 기본값으로 돌아간다.**"""

    def run(connection: Connection, scoped: AuthContext):
        head = _opportunity(connection, scoped, opp_no)
        _open_only(head)
        to = values["to"]
        sets = ["stage=:to", "probability=:probability"]
        params: dict[str, Any] = {
            **_scope(scoped),
            "id": head["id"],
            "to": to,
            "probability": PROBABILITY[to],
        }
        if to == "WON":
            order_no = (values.get("erp_order_no") or "").strip()
            if not order_no:
                raise _invalid("erp_order_no", "ERP 수주 번호를 적으세요.")
            if _row(
                connection,
                scoped,
                f"SELECT 1 one FROM crm.opportunity WHERE {_S} "
                "AND erp_order_no=:no AND id<>:id",
                no=order_no,
                id=head["id"],
            ):
                raise _conflict(
                    "그 수주 번호는 이미 다른 기회에 붙어 있습니다.",
                    "ORDER_IN_ANOTHER_OPPORTUNITY",
                    orderNo=order_no,
                )
            sets += ["erp_order_no=:order_no", "closed_at=clock_timestamp()"]
            params["order_no"] = order_no
        elif to == "LOST":
            reason = values.get("lost_reason")
            if not reason:
                raise _invalid("lost_reason", "실주 사유를 고르세요.")
            sets += [
                "lost_reason=:reason",
                "competitor=:competitor",
                "closed_at=clock_timestamp()",
            ]
            params["reason"] = reason
            params["competitor"] = (values.get("competitor") or "").strip() or None
        connection.execute(
            text(f"UPDATE crm.opportunity SET {', '.join(sets)} WHERE {_S} AND id=:id"),
            params,
        )
        _history(connection, scoped, head["id"], to, head["stage"])
        return _opportunity(connection, scoped, opp_no), "crm_opportunity", head["id"]

    body = {"opp": opp_no, **values}
    return action(MODULE, context, "crm.opportunity.move", key, body, run)


# ---- 기회 품목 (CR-04) ----
def add_item(context: AuthContext, opp_no: str, values: dict[str, Any], key: str):
    """관심 품목 한 줄. 줄 번호는 서버가 센다. 품목 코드는 ERP 코드의 스냅샷이다."""

    def run(connection: Connection, scoped: AuthContext):
        head = _opportunity(connection, scoped, opp_no)
        _open_only(head)
        code = values["item_code"]
        if _row(
            connection,
            scoped,
            f"SELECT 1 one FROM crm.opportunity_item WHERE {_S} "
            "AND opportunity_id=:opp AND item_code=:code",
            opp=head["id"],
            code=code,
        ):
            raise _invalid("item_code", "이미 넣은 품목입니다. 수량을 고치세요.")
        line_no = connection.execute(
            text(
                f"SELECT COALESCE(max(line_no), 0) + 1 FROM crm.opportunity_item "
                f"WHERE {_S} AND opportunity_id=:opp"
            ),
            {**_scope(scoped), "opp": head["id"]},
        ).scalar_one()
        connection.execute(
            text(
                "INSERT INTO crm.opportunity_item (workspace_id, generation_id, "
                "opportunity_id, line_no, item_code, item_name, qty, target_price) "
                "VALUES (:w, :g, :opp, :line_no, :code, :name, :qty, :price)"
            ),
            {
                **_scope(scoped),
                "opp": head["id"],
                "line_no": line_no,
                "code": code,
                "name": values["item_name"],
                "qty": values["qty"],
                "price": values.get("target_price"),
            },
        )
        return (
            _rows(connection, scoped, _ITEM_SQL, id=head["id"]),
            "crm_opportunity_item",
            head["id"],
        )

    body = {"opp": opp_no, **values}
    return action(MODULE, context, "crm.opportunity_item.add", key, body, run, 201)


def _item(connection: Connection, scoped: AuthContext, item_id: int):
    found = _row(
        connection,
        scoped,
        f"SELECT id, opportunity_id FROM crm.opportunity_item WHERE {_S} AND id=:id",
        id=item_id,
    )
    if found is None:
        raise _missing("기회 품목을 찾을 수 없습니다.")
    return found


def update_item(context: AuthContext, item_id: int, values: dict[str, Any], key: str):
    def run(connection: Connection, scoped: AuthContext):
        found = _item(connection, scoped, item_id)
        changed = {
            k: v for k, v in values.items() if k in ("item_name", "qty", "target_price")
        }
        if changed:
            sets = ", ".join(f"{column}=:{column}" for column in changed)
            connection.execute(
                text(f"UPDATE crm.opportunity_item SET {sets} WHERE {_S} AND id=:id"),
                {**_scope(scoped), "id": item_id, **changed},
            )
        return (
            _rows(connection, scoped, _ITEM_SQL, id=found["opportunity_id"]),
            "crm_opportunity_item",
            item_id,
        )

    return action(
        MODULE,
        context,
        "crm.opportunity_item.update",
        key,
        {"id": item_id, **values},
        run,
    )


def delete_item(context: AuthContext, item_id: int, key: str):
    def run(connection: Connection, scoped: AuthContext):
        found = _item(connection, scoped, item_id)
        connection.execute(
            text(f"DELETE FROM crm.opportunity_item WHERE {_S} AND id=:id"),
            {**_scope(scoped), "id": item_id},
        )
        return (
            _rows(connection, scoped, _ITEM_SQL, id=found["opportunity_id"]),
            "crm_opportunity_item",
            item_id,
        )

    return action(
        MODULE, context, "crm.opportunity_item.delete", key, {"id": item_id}, run
    )


# ---- 견적 요청 (CR-04 → ERP) ----
def create_request(context: AuthContext, opp_no: str, values: dict[str, Any], key: str):
    """견적 단계에서만. 그때의 품목을 **스냅샷**으로 떠서 ERP가 가져가게 둔다(Q2)."""

    def run(connection: Connection, scoped: AuthContext):
        head = _opportunity(connection, scoped, opp_no)
        if head["stage"] != "QUOTE":
            raise _conflict(
                "견적 단계에서만 견적을 요청합니다.",
                "NOT_QUOTE_STAGE",
                current=head["stage"],
            )
        if head["openRequestNo"]:
            raise _conflict(
                "아직 열린 견적 요청이 있습니다. 먼저 취소하세요.",
                "REQUEST_ALREADY_OPEN",
                requestNo=head["openRequestNo"],
            )
        items = _rows(connection, scoped, _ITEM_SQL, id=head["id"])
        if not items:
            raise _conflict(
                "관심 품목이 없습니다. 먼저 넣으세요.", "NO_ITEMS", oppNo=opp_no
            )
        no = next_no(connection, scoped, "crm.quote_request", "request_no", "QR")
        request_id = connection.execute(
            text(
                "INSERT INTO crm.quote_request (workspace_id, generation_id, "
                "request_no, opportunity_id, requested_at, note) VALUES "
                "(:w, :g, :no, :opp, clock_timestamp(), :note) RETURNING id"
            ),
            {
                **_scope(scoped),
                "no": no,
                "opp": head["id"],
                "note": values.get("note"),
            },
        ).scalar_one()
        connection.execute(
            text(
                "INSERT INTO crm.quote_request_line (workspace_id, generation_id, "
                "quote_request_id, line_no, item_code, item_name, qty, target_price) "
                "VALUES (:w, :g, :request, :line_no, :code, :name, :qty, :price)"
            ),
            [
                {
                    **_scope(scoped),
                    "request": request_id,
                    "line_no": item["lineNo"],
                    "code": item["itemCode"],
                    "name": item["itemName"],
                    "qty": item["qty"],
                    "price": item["targetPrice"],
                }
                for item in items
            ],
        )
        return (
            _rows(connection, scoped, _REQUEST_SQL, id=head["id"]),
            "crm_quote_request",
            request_id,
        )

    body = {"opp": opp_no, **values}
    return action(MODULE, context, "crm.quote_request.create", key, body, run, 201)


def cancel_request(context: AuthContext, request_id: int, key: str):
    """취소하면 ERP 후보에서 빠진다. 품목 스냅샷은 기록으로 남긴다."""

    def run(connection: Connection, scoped: AuthContext):
        found = _row(
            connection,
            scoped,
            f"SELECT id, opportunity_id, status FROM crm.quote_request WHERE {_S} "
            "AND id=:id",
            id=request_id,
        )
        if found is None:
            raise _missing("견적 요청을 찾을 수 없습니다.")
        if found["status"] != "OPEN":
            raise _conflict(
                "이미 취소한 요청입니다.", "REQUEST_NOT_OPEN", current=found["status"]
            )
        connection.execute(
            text(
                "UPDATE crm.quote_request SET status='CANCELLED', "
                f"cancelled_at=clock_timestamp() WHERE {_S} AND id=:id"
            ),
            {**_scope(scoped), "id": request_id},
        )
        return (
            _rows(connection, scoped, _REQUEST_SQL, id=found["opportunity_id"]),
            "crm_quote_request",
            request_id,
        )

    return action(
        MODULE, context, "crm.quote_request.cancel", key, {"id": request_id}, run
    )


# ---- 파이프라인 (CR-05) ----
def pipeline(context: AuthContext, month: str | None = None) -> dict[str, Any]:
    """단계 칸반. **열린 기회만** 세우고, 한 단계에 30일 넘게 머문 것을 정체로 표시한다.

    아무것도 저장하지 않는다. `month`를 주면 그 달에 마감 예정인 것만 본다.
    """
    with read() as connection:
        scoped = read_scope(connection, context, MODULE)
        where = " AND o.stage = ANY(:stages)"
        params: dict[str, Any] = {"stages": list(OPEN_STAGES)}
        if month:
            where += " AND to_char(o.expected_close_on, 'YYYY-MM') = :month"
            params["month"] = month
        rows = _rows(
            connection,
            scoped,
            _OPP_SQL + where + " ORDER BY o.expected_close_on, o.opp_no",
            **params,
        )
        today = business_today()
        for row in rows:
            since = row.get("stageSince")
            days = (
                None if since is None else (today - date.fromisoformat(since[:10])).days
            )
            row["stageDays"] = days
            row["stale"] = days is not None and days >= STALE_DAYS
        return {
            "month": month,
            "staleDays": STALE_DAYS,
            "stages": [
                {
                    "stage": stage,
                    "probability": PROBABILITY[stage],
                    "rows": [row for row in rows if row["stage"] == stage],
                }
                for stage in OPEN_STAGES
            ],
        }
