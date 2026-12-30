"""QMS의 "CRM 문의 접수" — 품질 문의를 클레임으로 (DSN-14 Q4 · DSN-25 F32, 화면 Q-10).

**클레임은 QMS가 소유한다.** CRM은 품질 문의를 `TRANSFERRED`로 넘겨 놓을 뿐이고, 접수한
뒤의 조사·회신·종결은 전부 QMS에서 한다 — CRM은 그 진행을 조회로 본다.

**한 건씩 받는다.** 클레임에는 수량과 심각도가 있어야 하는데(DB CHECK: `qty > 0`), 문의에는
그 둘이 없다. 지어내지 않고 접수하는 사람이 적는다. 문의당 클레임은 하나다(부분 유니크).
"""

from __future__ import annotations

from typing import Any

from sqlalchemy import Connection, text

from fs.common.auth import AuthContext
from fs.common.engine import action, read
from fs.common.errors import ApiError
from fs.common.scope import read_scope
from fs.crm import interface as crm
from fs.qms.service import _next_no, business_today

MODULE = "qms"
_S = "workspace_id=:w AND generation_id=:g"
NEW, SAME, BLOCKED = "NEW", "SAME", "BLOCKED"


def _s(scoped: AuthContext) -> dict[str, int]:
    return {"w": scoped.workspace_id, "g": scoped.generation_id}


def _rows(connection: Connection, scoped: AuthContext) -> dict[str, Any]:
    found = crm.quality_inquiries(connection, scoped)
    if found is None:
        return {"sourceOff": "crm", "rows": []}
    taken = {
        row[0]: row[1]
        for row in connection.execute(
            text(
                f"SELECT crm_inquiry_no, claim_no FROM qms.claim "
                f"WHERE {_S} AND crm_inquiry_no IS NOT NULL"
            ),
            _s(scoped),
        )
    }
    rows = []
    for inquiry in found:
        here = taken.get(inquiry["inquiryNo"])
        # 클레임은 품목이 있어야 성립한다(qms.claim.item_code NOT NULL).
        reason = (
            None
            if here or inquiry["itemCode"]
            else "품목 코드가 없는 문의입니다. CRM에서 품목을 적어야 받을 수 있습니다."
        )
        rows.append(
            {
                "ref": inquiry["inquiryNo"],
                "name": inquiry["subject"],
                "caption": f"{inquiry['accountCode']} {inquiry['accountName']}",
                "detail": " · ".join(
                    part for part in (inquiry["itemCode"], inquiry["lotNo"]) if part
                )
                or "품목·LOT 없음",
                "content": inquiry["content"],
                "localCode": here,
                "note": None,
                "blockedReason": reason,
                "state": SAME if here else BLOCKED if reason else NEW,
            }
        )
    return {"sourceOff": None, "rows": rows}


def candidates(context: AuthContext) -> dict[str, Any]:
    with read() as connection:
        return _rows(connection, read_scope(connection, context, MODULE))


def receive(context: AuthContext, values: dict[str, Any], key: str):
    """문의 하나를 클레임으로 접수한다. 수량과 심각도는 받는 사람이 적는다."""

    def run(connection: Connection, scoped: AuthContext):
        found = _rows(connection, scoped)
        if found["sourceOff"]:
            raise ApiError(
                409,
                "SOURCE_OFF",
                "CRM을 사용하지 않습니다.",
                {"reason": "SOURCE_OFF", "module": "crm"},
            )
        no = values["inquiry_no"]
        row = next((r for r in found["rows"] if r["ref"] == no), None)
        if row is None:
            raise ApiError(404, "NOT_FOUND", "넘어온 품질 문의를 찾을 수 없습니다.")
        if row["state"] != NEW:
            raise ApiError(
                409,
                "CONFLICT",
                "이미 접수한 문의입니다."
                if row["state"] == SAME
                else row["blockedReason"],
                {"reason": row["state"], "claimNo": row["localCode"]},
            )
        source = next(
            inquiry
            for inquiry in crm.quality_inquiries(connection, scoped) or []
            if inquiry["inquiryNo"] == no
        )
        claim_no = _next_no(connection, scoped, "qms.claim", "claim_no", "CL")
        claim_id = connection.execute(
            text(
                "INSERT INTO qms.claim (workspace_id, generation_id, claim_no, "
                "customer_code, received_on, item_code, lot_no, qty, severity, "
                "description, crm_inquiry_no) VALUES (:w, :g, :no, :customer, :on, "
                ":item, :lot, :qty, :severity, :desc, :inquiry) RETURNING id"
            ),
            {
                **_s(scoped),
                "no": claim_no,
                # 클레임의 고객 코드는 ERP 거래처 코드다. 아직 없으면 고객사 코드로 받는다.
                "customer": source["erpPartnerCode"] or source["accountCode"],
                "on": business_today(),
                "item": source["itemCode"],
                "lot": source["lotNo"],
                "qty": values["qty"],
                "severity": values["severity"],
                "desc": f"[{no}] {source['subject']} — {source['content']}"[:1000],
                "inquiry": no,
            },
        ).scalar_one()
        return {"claimNo": claim_no, "inquiryNo": no}, "claim", claim_id

    return action(MODULE, context, "qms.claim.crm_receive", key, values, run, 201)
