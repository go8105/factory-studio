"""ERP의 "CRM에서 가져오기" — 거래처와 견적 초안 (DSN-25 Q1·Q2, 화면 E-02·E-03).

**CRM은 남의 스키마에 쓰지 않는다.** 영업이 딴 고객사와 견적 요청을 ERP가 여기서 **직접
복사해 넣는다**. 자동 동기화는 없다 — 사람이 누를 때만, 그때의 값을 스냅샷으로 가져온다.

가져오기는 **멱등**이다. 같은 것을 다시 눌러도 아무것도 바뀌지 않고 '그대로'로 센다
(`erp.partner.crm_account_code`와 `erp.quotation.crm_quote_request_no`에 부분 유니크가 있다).

`plm_import`와 달리 **고치지 않는다.** 거래처와 견적은 ERP가 소유한 전표라서, 한 번 만든
뒤 CRM이 이름을 바꿔도 따라가지 않는다 — 고치는 것은 ERP에서 한다.
"""

from __future__ import annotations

import re
from datetime import date
from typing import Any

from sqlalchemy import Connection, text

from fs.common.auth import AuthContext
from fs.common.clock import business_today
from fs.common.engine import action, read
from fs.common.scope import read_scope
from fs.crm import interface as crm

MODULE = "erp"
_S = "workspace_id=:w AND generation_id=:g"
NEW, SAME, BLOCKED = "NEW", "SAME", "BLOCKED"
# erp.partner.business_no의 CHECK. CRM 쪽에는 이 검사가 없어 형식이 다를 수 있다.
BUSINESS_NO = re.compile(r"^[0-9]{3}-[0-9]{2}-[0-9]{5}$")


def _s(scoped: AuthContext) -> dict[str, int]:
    return {"w": scoped.workspace_id, "g": scoped.generation_id}


def _codes(connection: Connection, scoped: AuthContext, sql: str) -> dict[str, str]:
    return {row[0]: row[1] for row in connection.execute(text(sql), _s(scoped))}


def _off() -> dict[str, Any]:
    return {"sourceOff": "crm", "rows": []}


# ---- 거래처 (Q1) ----
def _account_rows(connection: Connection, scoped: AuthContext) -> dict[str, Any]:
    found = crm.accounts(connection, scoped, ready_for_erp=False)
    if found is None:
        return _off()
    taken = _codes(
        connection,
        scoped,
        f"SELECT crm_account_code, partner_code FROM erp.partner "
        f"WHERE {_S} AND crm_account_code IS NOT NULL",
    )
    # 거래처 코드는 고객사 코드를 그대로 쓴다. 다른 거래처가 이미 쓰고 있으면 가져올 수 없다.
    used = _codes(
        connection,
        scoped,
        f"SELECT partner_code, coalesce(crm_account_code, '') FROM erp.partner WHERE {_S}",
    )
    rows = []
    for account in found:
        code = account["code"]
        here = taken.get(code)
        collision = here is None and code in used
        rows.append(
            {
                "ref": code,
                "name": account["name"],
                "caption": account["industry"] or "업종 미지정",
                "detail": account["contactName"] or "담당자 없음",
                "localCode": here,
                "note": None
                if here
                else "사업자번호 형식이 달라 비워 둡니다."
                if account["businessNo"]
                and not BUSINESS_NO.match(account["businessNo"])
                else None,
                "blockedReason": f"거래처 코드 {code}를 이미 다른 거래처가 씁니다."
                if collision
                else None,
                "state": BLOCKED if collision else SAME if here else NEW,
            }
        )
    return {"sourceOff": None, "rows": rows}


def account_candidates(context: AuthContext) -> dict[str, Any]:
    with read() as connection:
        return _account_rows(connection, read_scope(connection, context, MODULE))


def import_accounts(context: AuthContext, codes: list[str], key: str):
    """고른 고객사를 거래처로 만든다. 고객 유형으로 시작하고 나머지는 ERP에서 채운다."""

    def run(connection: Connection, scoped: AuthContext):
        found = _account_rows(connection, scoped)
        if found["sourceOff"]:
            return {"sourceOff": "crm", "created": 0, "same": 0, "blocked": 0}, "erp", 0
        source = {a["code"]: a for a in crm.accounts(connection, scoped, False) or []}
        counts = {"created": 0, "same": 0, "blocked": 0}
        for row in found["rows"]:
            if row["ref"] not in set(codes):
                continue
            if row["state"] != NEW:
                counts["same" if row["state"] == SAME else "blocked"] += 1
                continue
            account = source[row["ref"]]
            business_no = account["businessNo"]
            connection.execute(
                text(
                    "INSERT INTO erp.partner (workspace_id, generation_id, partner_code, "
                    "partner_name, partner_kind, business_no, address, contact_name, "
                    "phone, crm_account_code) VALUES (:w, :g, :code, :name, 'CUSTOMER', "
                    ":business_no, :address, :contact, :phone, :code)"
                ),
                {
                    **_s(scoped),
                    "code": account["code"],
                    "name": account["name"],
                    # ERP의 사업자번호 형식에 맞는 것만 옮긴다 — 안 맞으면 사람이 채운다.
                    "business_no": business_no
                    if business_no and BUSINESS_NO.match(business_no)
                    else None,
                    "address": account["address"],
                    "contact": account["contactName"],
                    "phone": account["contactPhone"],
                },
            )
            counts["created"] += 1
        return {"sourceOff": None, **counts}, "erp_partner", 0

    return action(MODULE, context, "erp.partner.crm_import", key, {"codes": codes}, run)


# ---- 견적 초안 (Q2) ----
def _quote_rows(connection: Connection, scoped: AuthContext) -> dict[str, Any]:
    requests = crm.quote_requests(connection, scoped)
    if requests is None:
        return _off()
    taken = _codes(
        connection,
        scoped,
        f"SELECT crm_quote_request_no, quote_no FROM erp.quotation "
        f"WHERE {_S} AND crm_quote_request_no IS NOT NULL AND revision_no = 1",
    )
    # 거래처 짝짓기는 **ERP가 안다** — CRM이 아직 코드를 안 이었어도 여기서 만든 거래처면 된다.
    mine = _codes(
        connection,
        scoped,
        f"SELECT crm_account_code, partner_code FROM erp.partner "
        f"WHERE {_S} AND crm_account_code IS NOT NULL",
    )
    partners = {
        row[0]
        for row in connection.execute(
            text(f"SELECT partner_code FROM erp.partner WHERE {_S}"), _s(scoped)
        )
    }
    items = {
        row[0]
        for row in connection.execute(
            text(f"SELECT item_code FROM erp.item WHERE {_S}"), _s(scoped)
        )
    }
    rows = []
    for request in requests:
        here = taken.get(request["requestNo"])
        partner = mine.get(request["accountCode"]) or request["erpPartnerCode"]
        missing = [
            line["itemCode"]
            for line in request["lines"]
            if line["itemCode"] not in items
        ]
        reason = None
        if here is None:
            if partner is None or partner not in partners:
                reason = "거래처를 먼저 가져오세요."
            elif missing:
                reason = f"ERP에 없는 품목입니다: {', '.join(sorted(set(missing)))}"
            elif not request["lines"]:
                reason = "품목이 없는 요청입니다."
        rows.append(
            {
                "ref": request["requestNo"],
                "name": request["oppTitle"],
                "caption": f"{request['accountCode']} {request['accountName']}",
                "detail": f"{len(request['lines'])}개 품목",
                "localCode": here,
                "note": None,
                "blockedReason": reason,
                "state": SAME if here else BLOCKED if reason else NEW,
            }
        )
    return {"sourceOff": None, "rows": rows}


def quote_candidates(context: AuthContext) -> dict[str, Any]:
    with read() as connection:
        return _quote_rows(connection, read_scope(connection, context, MODULE))


def _next_quote_no(connection: Connection, scoped: AuthContext, today: date) -> str:
    used = connection.execute(
        text(
            f"SELECT quote_no FROM erp.quotation WHERE {_S} AND quote_no LIKE :like "
            "ORDER BY quote_no DESC LIMIT 1"
        ),
        {**_s(scoped), "like": f"QT-{today:%Y%m%d}-%"},
    ).scalar_one_or_none()
    return f"QT-{today:%Y%m%d}-{(int(used.rsplit('-', 1)[1]) + 1) if used else 1:03d}"


def import_quotes(context: AuthContext, request_nos: list[str], key: str):
    """고른 견적 요청을 **작성 중 견적**으로 만든다. 단가는 희망가로 시작하고 영업이 고친다."""

    def run(connection: Connection, scoped: AuthContext):
        found = _quote_rows(connection, scoped)
        if found["sourceOff"]:
            return {"sourceOff": "crm", "created": 0, "same": 0, "blocked": 0}, "erp", 0
        source = {
            q["requestNo"]: q for q in crm.quote_requests(connection, scoped) or []
        }
        linked = _codes(
            connection,
            scoped,
            f"SELECT crm_account_code, partner_code FROM erp.partner "
            f"WHERE {_S} AND crm_account_code IS NOT NULL",
        )
        partner_of = {
            q["requestNo"]: linked.get(q["accountCode"]) or q["erpPartnerCode"]
            for q in source.values()
        }
        today = business_today()
        counts = {"created": 0, "same": 0, "blocked": 0}
        for row in found["rows"]:
            if row["ref"] not in set(request_nos):
                continue
            if row["state"] != NEW:
                counts["same" if row["state"] == SAME else "blocked"] += 1
                continue
            request = source[row["ref"]]
            partner = partner_of[row["ref"]]
            quote_id = connection.execute(
                text(
                    "INSERT INTO erp.quotation (workspace_id, generation_id, quote_no, "
                    "partner_id, quoted_on, remark, crm_quote_request_no) SELECT :w, :g, "
                    ":quote_no, p.id, :today, :remark, :request_no FROM erp.partner p "
                    "WHERE p.workspace_id=:w AND p.generation_id=:g AND p.partner_code=:partner RETURNING id"
                ),
                {
                    **_s(scoped),
                    "quote_no": _next_quote_no(connection, scoped, today),
                    "today": today,
                    "remark": f"CRM {request['requestNo']} ({request['oppNo']})",
                    "request_no": request["requestNo"],
                    "partner": partner,
                },
            ).scalar_one()
            connection.execute(
                text(
                    "INSERT INTO erp.quotation_status_history (workspace_id, "
                    "generation_id, quotation_id, status, changed_at, reason) "
                    "VALUES (:w, :g, :id, 'draft', clock_timestamp(), :reason)"
                ),
                {**_s(scoped), "id": quote_id, "reason": "CRM 견적 요청에서 가져옴"},
            )
            for line in request["lines"]:
                connection.execute(
                    text(
                        "INSERT INTO erp.quotation_line (workspace_id, generation_id, "
                        "quotation_id, line_no, item_id, quote_qty, unit, unit_price) "
                        "SELECT :w, :g, :quote, :line_no, i.id, :qty, i.base_unit, :price "
                        "FROM erp.item i WHERE i.workspace_id=:w AND i.generation_id=:g AND i.item_code=:item"
                    ),
                    {
                        **_s(scoped),
                        "quote": quote_id,
                        "line_no": line["lineNo"],
                        "qty": line["qty"],
                        # 희망가는 고객이 부른 값이다 — 없으면 0으로 두고 영업이 매긴다.
                        "price": line["targetPrice"] or 0,
                        "item": line["itemCode"],
                    },
                )
            counts["created"] += 1
        return {"sourceOff": None, **counts}, "erp_quotation", 0

    return action(
        MODULE, context, "erp.quotation.crm_import", key, {"requests": request_nos}, run
    )
