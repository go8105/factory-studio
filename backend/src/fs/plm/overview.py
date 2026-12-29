"""PLM 개요와 가져가기 현황 (DSN-24 F42, 화면 PD-01·PD-11).

**아무것도 저장하지 않는다.** 둘 다 조회 계산이다.

가져가기 현황은 **각 솔루션에게 물어서** 만든다 — PLM은 누가 가져갔는지 적어 두지 않는다
(Q1: 자동 동기화 없음, PLM은 남의 스키마에 쓰지 않는다). 그래서 꺼진 솔루션은 '안 가져감'이
아니라 **'모름'** 이다. 둘을 같은 칸에 그리면 거짓말이 된다.
"""

from __future__ import annotations

from typing import Any

from sqlalchemy import Connection, text

from fs.common.auth import AuthContext
from fs.common.clock import business_today
from fs.common.engine import read
from fs.common.scope import read_scope
from fs.erp import interface as erp
from fs.mes import interface as mes
from fs.plm import interface as plm
from fs.plm.service import MODULE, _scope
from fs.qms import interface as qms
from fs.wms import interface as wms

# 품목을 가져가는 셋. QMS는 품목이 아니라 ECO를 가져가므로 여기 없다.
PART_TAKERS = (("mes", mes), ("erp", erp), ("wms", wms))

_COUNTS = """
SELECT (SELECT count(*) FROM plm.part WHERE workspace_id=:w AND generation_id=:g
         AND is_active) part_count,
       (SELECT count(*) FROM plm.part_revision r WHERE r.workspace_id=:w
         AND r.generation_id=:g AND r.status='RELEASED') released_count,
       (SELECT count(*) FROM plm.part_revision r WHERE r.workspace_id=:w
         AND r.generation_id=:g AND r.status IN ('WORKING','REVIEW')) draft_count,
       (SELECT count(*) FROM plm.document WHERE workspace_id=:w
         AND generation_id=:g) document_count,
       (SELECT count(*) FROM plm.ecr WHERE workspace_id=:w AND generation_id=:g
         AND status='OPEN') open_ecr_count,
       (SELECT count(*) FROM plm.eco WHERE workspace_id=:w AND generation_id=:g
         AND status IN ('DRAFT','REVIEW','APPROVED')) open_eco_count,
       (SELECT count(*) FROM plm.project WHERE workspace_id=:w AND generation_id=:g
         AND status='ACTIVE') active_project_count,
       (SELECT count(*) FROM plm.gate t JOIN plm.project j
          ON j.workspace_id=t.workspace_id AND j.generation_id=t.generation_id
         AND j.id=t.project_id
        WHERE t.workspace_id=:w AND t.generation_id=:g AND t.status='OPEN'
          AND j.status='ACTIVE' AND t.planned_on <= CURRENT_DATE) overdue_gate_count,
       (SELECT count(*) FROM plm.cost_rollup WHERE workspace_id=:w
         AND generation_id=:g AND status='confirmed') confirmed_cost_count
"""
# 승인까지 왔는데 아직 배포하지 않은 지시. 개요에서 제일 먼저 눈에 띄어야 한다.
_WAITING = """
SELECT e.eco_no, e.title, e.status, e.effective_on,
       (SELECT count(*) FROM plm.eco_item i
         WHERE i.workspace_id=e.workspace_id AND i.generation_id=e.generation_id
           AND i.eco_id=e.id) item_count
FROM plm.eco e
WHERE e.workspace_id=:w AND e.generation_id=:g AND e.status='APPROVED'
ORDER BY e.eco_no
"""


def _rows(connection: Connection, scoped: AuthContext, sql: str) -> list[dict]:
    found = connection.execute(text(sql), _scope(scoped)).mappings()
    return [dict(row) for row in found]


def overview(context: AuthContext) -> dict[str, Any]:
    """PD-01 — 설계 상태 한 장. 이달 배포 수는 `monthly_summary()`와 같은 셈이다."""
    with read() as connection:
        scoped = read_scope(connection, context, MODULE)
        counts = connection.execute(text(_COUNTS), _scope(scoped)).mappings().one()
        month = f"{business_today():%Y-%m}"
        summary = plm.monthly_summary(connection, scoped, month) or {}
        waiting = _rows(connection, scoped, _WAITING)
        return {
            "month": month,
            "partCount": counts["part_count"],
            "releasedCount": counts["released_count"],
            "draftCount": counts["draft_count"],
            "documentCount": counts["document_count"],
            "openEcrCount": counts["open_ecr_count"],
            "openEcoCount": counts["open_eco_count"],
            "activeProjectCount": counts["active_project_count"],
            "overdueGateCount": counts["overdue_gate_count"],
            "confirmedCostCount": counts["confirmed_cost_count"],
            "releasedThisMonth": summary.get("releasedPartCount", 0),
            "releasedEcoThisMonth": summary.get("releasedEcoCount", 0),
            "waitingEcos": [
                {
                    "ecoNo": row["eco_no"],
                    "title": row["title"],
                    "effectiveOn": None
                    if row["effective_on"] is None
                    else str(row["effective_on"]),
                    "itemCount": row["item_count"],
                }
                for row in waiting
            ],
        }


def takeaway(context: AuthContext) -> dict[str, Any]:
    """PD-11 — 어느 솔루션이 어느 리비전까지 반영했는가.

    각 솔루션의 `plm_imports()`를 읽어 맞춘다. 꺼진 솔루션은 `sourceOff`에 담고 그 칸은
    **'모름'** 으로 둔다 — 0이 아니다.
    """
    with read() as connection:
        scoped = read_scope(connection, context, MODULE)
        parts = plm.released_parts(connection, scoped) or []
        ecos = plm.eco_releases(connection, scoped) or []
        off: list[str] = []
        taken: dict[str, dict[str, dict[str, Any]]] = {}
        boms: dict[str, dict[str, Any]] = {}
        for key, module in PART_TAKERS:
            rows = module.plm_imports(connection, scoped)
            if rows is None:
                off.append(key)
                continue
            taken[key] = {r["ref"]: r for r in rows if r["kind"] == "PART"}
            if key == "mes":
                # 같은 부품의 BOM을 여러 리비전 가져왔으면 나중 글자가 이긴다(ref 순 정렬).
                boms = {r["ref"]: r for r in rows if r["kind"] == "BOM"}

        def mark(key: str, part: dict[str, Any]) -> dict[str, Any] | None:
            if key in off:
                return None
            here = taken[key].get(part["partNo"])
            if here is None:
                return None
            return {
                "localCode": here["localCode"],
                "revision": here["revision"],
                "current": here["revision"] == part["rev"],
            }

        qms_rows = qms.plm_imports(connection, scoped)
        if qms_rows is None:
            off.append("qms")
            qms_rows = []
        by_eco: dict[str, list[str]] = {}
        for row in qms_rows:
            by_eco.setdefault(row["ref"], []).append(row["localCode"])
        return {
            "sourceOff": off,
            "parts": [
                {
                    "partNo": part["partNo"],
                    "name": part["name"],
                    "rev": part["rev"],
                    "releasedAt": part["releasedAt"],
                    "mes": mark("mes", part),
                    "erp": mark("erp", part),
                    "wms": mark("wms", part),
                    "bom": None
                    if "mes" in off
                    else (
                        {
                            "localCode": boms[part["partNo"]]["localCode"],
                            "revision": boms[part["partNo"]]["revision"],
                            "current": boms[part["partNo"]]["revision"] == part["rev"],
                        }
                        if part["partNo"] in boms
                        else None
                    ),
                }
                for part in parts
            ],
            "ecos": [
                {
                    "ecoNo": eco["ecoNo"],
                    "title": eco["title"],
                    "releasedAt": eco["releasedAt"],
                    "partCount": len(eco["parts"]),
                    "noticeCodes": by_eco.get(eco["ecoNo"], []),
                }
                for eco in ecos
            ],
        }
