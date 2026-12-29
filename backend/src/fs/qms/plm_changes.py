"""QMS의 "PLM에서 가져오기" — 배포 ECO를 4M 변경 신고로 (DSN-24 F25·Q3, 화면 Q-12).

**QMS가 PLM에서 받는 것은 품목이 아니라 설계 변경이다.** 배포한 ECO가 4M 변경 신고의
**후보**가 되고, 사람이 고른 것만 신고로 들어온다 — PLM은 QMS에 쓰지 않는다.

ECO 하나에 품목이 여럿이면 **품목마다 신고 한 건**이다. 4M은 품목 단위로 초품 검사를 걸기
때문이다. 품목 대상이 없는(문서만 바뀐) ECO는 신고를 만들 수 없다.

**4M 구분은 사람이 고른다.** PLM은 그 변경이 자재인지 방법인지 모른다.
반려한 신고는 다시 후보로 돌아온다(부분 유니크가 반려를 비워 둔다).
"""

from __future__ import annotations

from datetime import date
from typing import Any

from sqlalchemy import Connection, text

from fs.common.auth import AuthContext
from fs.common.clock import business_today
from fs.common.engine import action, read
from fs.common.errors import ApiError
from fs.common.scope import read_scope
from fs.plm import interface as plm
from fs.qms.service import _S, MODULE, _next_no, _s


def _conflict(message: str, reason: str, **details: Any) -> ApiError:
    return ApiError(409, "PRECONDITION_NOT_MET", message, {"reason": reason, **details})


def _taken(connection: Connection, scoped: AuthContext) -> dict[tuple[str, str], str]:
    """이미 신고한 (ECO, 품목) → 신고 번호. 반려한 것은 세지 않는다."""
    rows = connection.execute(
        text(
            f"SELECT cn_no, plm_eco_no, item_code FROM qms.change_notice "
            f"WHERE {_S} AND plm_eco_no IS NOT NULL AND status <> 'REJECTED'"
        ),
        _s(scoped),
    )
    return {(row.plm_eco_no, row.item_code): row.cn_no for row in rows}


def _rows(connection: Connection, scoped: AuthContext) -> list[dict[str, Any]]:
    ecos = plm.eco_releases(connection, scoped)
    if ecos is None:
        return []
    taken = _taken(connection, scoped)
    rows = []
    for eco in ecos:
        made = [taken.get((eco["ecoNo"], part["partNo"])) for part in eco["parts"]]
        rows.append(
            {
                "ecoNo": eco["ecoNo"],
                "title": eco["title"],
                "description": eco["description"],
                "effectiveOn": eco["effectiveOn"],
                "releasedAt": eco["releasedAt"],
                "parts": eco["parts"],
                "localCodes": [no for no in made if no],
                "blockedReason": None
                if eco["parts"]
                else "품목 대상이 없는 지시라 4M 신고를 만들 수 없습니다.",
                "state": "BLOCKED"
                if not eco["parts"]
                else "SAME"
                if all(made)
                else "NEW",
            }
        )
    return rows


def plm_candidates(context: AuthContext) -> dict[str, Any]:
    """배포 ECO 후보. PLM이 꺼져 있으면 `sourceOff`가 'plm'이다."""
    with read() as connection:
        scoped = read_scope(connection, context, MODULE)
        if not plm.enabled(connection, scoped):
            return {"sourceOff": "plm", "rows": []}
        return {"sourceOff": None, "rows": _rows(connection, scoped)}


def import_eco(context: AuthContext, values: dict[str, Any], key: str):
    """ECO 한 건을 품목별 4M 신고로. 이미 신고한 품목은 건너뛴다(멱등)."""

    def run(connection: Connection, scoped: AuthContext):
        eco_no = values["eco_no"]
        ecos = plm.eco_releases(connection, scoped)
        if ecos is None:
            raise _conflict("PLM을 사용하지 않습니다.", "SOURCE_OFF", source="plm")
        found = next((e for e in ecos if e["ecoNo"] == eco_no), None)
        if found is None:
            raise _conflict(
                "배포한 설계 변경 지시가 아닙니다.", "ECO_NOT_RELEASED", ecoNo=eco_no
            )
        if not found["parts"]:
            raise _conflict(
                "품목 대상이 없는 지시입니다.", "ECO_NO_PARTS", ecoNo=eco_no
            )
        taken = _taken(connection, scoped)
        requested_on = business_today()
        # 적용일이 지났어도 신고일보다 앞설 수는 없다(DB CHECK). 그때는 오늘로 맞춘다.
        effective = (
            date.fromisoformat(found["effectiveOn"])
            if found["effectiveOn"]
            else requested_on
        )
        made: list[str] = []
        for part in found["parts"]:
            if (eco_no, part["partNo"]) in taken:
                continue
            note = part["changeNote"] or found["description"]
            cn_no = _next_no(connection, scoped, "qms.change_notice", "cn_no", "CN")
            connection.execute(
                text(
                    "INSERT INTO qms.change_notice (workspace_id, generation_id, "
                    "cn_no, change_type, item_code, description, requested_on, "
                    "effective_on, plm_eco_no) VALUES "
                    "(:w, :g, :no, :kind, :item, :desc, :on, :eff, :eco)"
                ),
                {
                    **_s(scoped),
                    "no": cn_no,
                    "kind": values["change_type"],
                    "item": part["partNo"],
                    "desc": f"[{eco_no}] {found['title']} · {part['rev']} — {note}"[
                        :1000
                    ],
                    "on": requested_on,
                    "eff": max(effective, requested_on),
                    "eco": eco_no,
                },
            )
            made.append(cn_no)
        return (
            {"ecoNo": eco_no, "created": made, "same": len(found["parts"]) - len(made)},
            "change_notice",
            0,
        )

    return action(
        MODULE, context, "qms.change_notice.plm_import", key, values, run, 201
    )
