"""설계 변경 — ECR·ECO (DSN-24 F21~F26·Q3, 화면 PD-06·PD-07).

    요청(ECR) → 수락 → 지시(ECO) → 검토 → 승인 → **배포**

**배포는 여기서만 일어난다.** 1c·1d 화면이 만들 수 있는 것은 작업 중·검토 리비전까지였고,
그것을 실제로 내보내는 것은 ECO 하나뿐이다(F23). 배포할 때 **이전 배포본을 먼저 폐기**하고
새 것을 올린다 — 품목당 배포 리비전은 하나라는 부분 유니크가 반대 순서를 거부한다.

**ECR 수락은 따로 누르지 않는다** — 그 요청으로 ECO를 만들면 수락이다. 반려만 단추가 있다.

PLM은 QMS·GW에 쓰지 않는다. 배포한 ECO를 QMS가 `eco_releases()`로 읽어 4M 신고 후보로 삼고(F25),
GW 결재 상태는 **배지로만** 보여 준다(F26) — 결재가 없어도 ECO는 그대로 돈다.
"""

from __future__ import annotations

from typing import Any

from sqlalchemy import Connection, text

from fs.common.auth import AuthContext
from fs.common.engine import action, read
from fs.common.master import present
from fs.common.scope import read_scope
from fs.gw import interface as gw
from fs.mes import interface as mes
from fs.plm.service import (
    _S,
    MODULE,
    _conflict,
    _invalid,
    _missing,
    _row,
    _scope,
    next_no,
)

DRAFT_REVISION = ("WORKING", "REVIEW")
# 옮길 수 있는 길. 되돌릴 수 있는 것은 승인 전까지다.
MOVES = {
    ("DRAFT", "REVIEW"),
    ("REVIEW", "DRAFT"),
    ("REVIEW", "APPROVED"),
    ("APPROVED", "REVIEW"),
    ("APPROVED", "RELEASED"),
    ("DRAFT", "CANCELLED"),
    ("REVIEW", "CANCELLED"),
    ("APPROVED", "CANCELLED"),
}

_ECR_SQL = """
SELECT c.id, c.ecr_no, c.title, c.reason, c.requested_by, c.requested_on,
       c.status, c.decided_at, c.decision_note,
       (SELECT e.eco_no FROM plm.eco e
         WHERE e.workspace_id=c.workspace_id AND e.generation_id=c.generation_id
           AND e.ecr_id=c.id ORDER BY e.id LIMIT 1) eco_no
FROM plm.ecr c
WHERE c.workspace_id=:w AND c.generation_id=:g
"""
_ECO_SQL = """
SELECT e.id, e.eco_no, e.ecr_id, e.title, e.description, e.effective_on,
       e.status, e.reviewer_name, e.approved_at, e.released_at, e.impact_note,
       e.cancel_reason, c.ecr_no,
       (SELECT count(*) FROM plm.eco_item i
         WHERE i.workspace_id=e.workspace_id AND i.generation_id=e.generation_id
           AND i.eco_id=e.id) item_count
FROM plm.eco e
LEFT JOIN plm.ecr c ON c.workspace_id=e.workspace_id
 AND c.generation_id=e.generation_id AND c.id=e.ecr_id
WHERE e.workspace_id=:w AND e.generation_id=:g
"""
# 대상은 품목 리비전이거나 문서 리비전이다(둘 중 하나, DB CHECK).
_ITEM_SQL = """
SELECT i.id, i.part_revision_id, i.document_revision_id, i.change_note,
       p.part_no, p.name part_name, r.rev part_rev, r.status part_status,
       d.doc_no, d.title doc_title, v.rev doc_rev, v.status doc_status
FROM plm.eco_item i
LEFT JOIN plm.part_revision r ON r.workspace_id=i.workspace_id
 AND r.generation_id=i.generation_id AND r.id=i.part_revision_id
LEFT JOIN plm.part p ON p.workspace_id=r.workspace_id
 AND p.generation_id=r.generation_id AND p.id=r.part_id
LEFT JOIN plm.document_revision v ON v.workspace_id=i.workspace_id
 AND v.generation_id=i.generation_id AND v.id=i.document_revision_id
LEFT JOIN plm.document d ON d.workspace_id=v.workspace_id
 AND d.generation_id=v.generation_id AND d.id=v.document_id
WHERE i.workspace_id=:w AND i.generation_id=:g AND i.eco_id=:id
ORDER BY i.id
"""
# F24 영향 분석 — 대상 품목을 쓰는 상위 구성. 작업 중 리비전도 센다.
_IMPACT_SQL = """
WITH RECURSIVE target AS (
  SELECT DISTINCT r.part_id
  FROM plm.eco_item i
  JOIN plm.part_revision r ON r.workspace_id=i.workspace_id
   AND r.generation_id=i.generation_id AND r.id=i.part_revision_id
  WHERE i.workspace_id=:w AND i.generation_id=:g AND i.eco_id=:id
), up AS (
  SELECT 1 AS level, pr.part_id FROM target t
  JOIN plm.bom_line b ON b.workspace_id=:w AND b.generation_id=:g
   AND b.child_part_id=t.part_id
  JOIN plm.part_revision pr ON pr.workspace_id=:w AND pr.generation_id=:g
   AND pr.id=b.parent_revision_id
  UNION
  SELECT u.level + 1, pr.part_id FROM up u
  JOIN plm.bom_line b ON b.workspace_id=:w AND b.generation_id=:g
   AND b.child_part_id=u.part_id
  JOIN plm.part_revision pr ON pr.workspace_id=:w AND pr.generation_id=:g
   AND pr.id=b.parent_revision_id
  WHERE u.level < 6
)
SELECT DISTINCT p.id, p.part_no, p.name, min(u.level) OVER (PARTITION BY p.id) level
FROM up u JOIN plm.part p ON p.workspace_id=:w AND p.generation_id=:g AND p.id=u.part_id
ORDER BY level, p.part_no
"""


def _rows(connection: Connection, scoped: AuthContext, sql: str, **params: Any):
    found = connection.execute(text(sql), {**_scope(scoped), **params}).mappings()
    return [present(row) for row in found]


# ---- ECR (PD-06) ----
def ecrs(context: AuthContext) -> list[dict[str, Any]]:
    with read() as connection:
        scoped = read_scope(connection, context, MODULE)
        return _rows(connection, scoped, _ECR_SQL + " ORDER BY c.ecr_no DESC")


def create_ecr(context: AuthContext, values: dict[str, Any], key: str):
    """설계 변경 요청. 번호는 서버가 센다."""

    def run(connection: Connection, scoped: AuthContext):
        no = next_no(connection, scoped, "plm.ecr", "ecr_no", "ECR")
        ecr_id = connection.execute(
            text(
                "INSERT INTO plm.ecr (workspace_id, generation_id, ecr_no, title, "
                "reason, requested_by, requested_on) VALUES "
                "(:w, :g, :no, :title, :reason, :by, :on) RETURNING id"
            ),
            {
                **_scope(scoped),
                "no": no,
                "title": values["title"],
                "reason": values["reason"],
                "by": values["requested_by"],
                "on": values["requested_on"],
            },
        ).scalar_one()
        return _ecr(connection, scoped, ecr_id), "plm_ecr", ecr_id

    return action(MODULE, context, "plm.ecr.create", key, values, run, 201)


def _ecr(connection: Connection, scoped: AuthContext, ecr_id: int) -> dict[str, Any]:
    found = _row(connection, scoped, _ECR_SQL + " AND c.id=:id", id=ecr_id)
    if found is None:
        raise _missing("설계 변경 요청을 찾을 수 없습니다.")
    return present(found)


def reject_ecr(context: AuthContext, ecr_id: int, note: str, key: str):
    """반려. **수락은 단추가 없다** — 그 요청으로 ECO를 만들면 수락이다."""

    def run(connection: Connection, scoped: AuthContext):
        found = _ecr(connection, scoped, ecr_id)
        if found["status"] != "OPEN":
            raise _conflict(
                "이미 결정한 요청입니다.", "ECR_DECIDED", current=found["status"]
            )
        connection.execute(
            text(
                "UPDATE plm.ecr SET status='REJECTED', decided_at=clock_timestamp(), "
                f"decision_note=:note WHERE {_S} AND id=:id"
            ),
            {**_scope(scoped), "id": ecr_id, "note": note},
        )
        return _ecr(connection, scoped, ecr_id), "plm_ecr", ecr_id

    body = {"id": ecr_id, "note": note}
    return action(MODULE, context, "plm.ecr.reject", key, body, run)


# ---- ECO (PD-07) ----
def ecos(context: AuthContext) -> dict[str, Any]:
    """목록과 GW 결재 배지. GW가 꺼져 있으면 `approvals`가 None이다 — 배지 없이 돈다."""
    with read() as connection:
        scoped = read_scope(connection, context, MODULE)
        rows = _rows(connection, scoped, _ECO_SQL + " ORDER BY e.eco_no DESC")
        badges = gw.approvals(connection, scoped, [("ECO", r["ecoNo"]) for r in rows])
        return {"rows": rows, "approvals": badges}


def _eco(connection: Connection, scoped: AuthContext, eco_no: str) -> dict[str, Any]:
    found = _row(connection, scoped, _ECO_SQL + " AND e.eco_no=:no", no=eco_no)
    if found is None:
        raise _missing("설계 변경 지시를 찾을 수 없습니다.")
    return present(found)


def eco(context: AuthContext, eco_no: str) -> dict[str, Any]:
    """상세 — 대상과 영향 분석. 영향은 **조회 스냅샷**이고 저장하지 않는다(F24)."""
    with read() as connection:
        scoped = read_scope(connection, context, MODULE)
        head = _eco(connection, scoped, eco_no)
        items = _rows(connection, scoped, _ITEM_SQL, id=head["id"])
        parents = _rows(connection, scoped, _IMPACT_SQL, id=head["id"])
        codes = [i["partNo"] for i in items if i["partNo"]]
        # 진행 중 작업지시는 MES가 센다. MES를 끄면 0이 아니라 '모름'이다.
        orders = mes.open_work_orders_by_item(connection, scoped, codes)
        badges = gw.approvals(connection, scoped, [("ECO", eco_no)])
        return {
            **head,
            "items": items,
            "impact": {
                "parents": parents,
                "workOrders": orders,
                "sourceOff": None if orders is not None else "mes",
            },
            "approval": None if badges is None else badges.get(eco_no),
        }


def create_eco(context: AuthContext, values: dict[str, Any], key: str):
    """지시 한 건. 요청에서 만들면 그 요청이 **수락**된다."""

    def run(connection: Connection, scoped: AuthContext):
        ecr_id = values.get("ecr_id")
        if ecr_id is not None:
            found = _ecr(connection, scoped, ecr_id)
            if found["status"] == "REJECTED":
                raise _conflict(
                    "반려한 요청으로는 지시를 만들 수 없습니다.", "ECR_REJECTED"
                )
            connection.execute(
                text(
                    "UPDATE plm.ecr SET status='ACCEPTED', "
                    f"decided_at=COALESCE(decided_at, clock_timestamp()) WHERE {_S} "
                    "AND id=:id"
                ),
                {**_scope(scoped), "id": ecr_id},
            )
        no = next_no(connection, scoped, "plm.eco", "eco_no", "ECO")
        connection.execute(
            text(
                "INSERT INTO plm.eco (workspace_id, generation_id, eco_no, ecr_id, "
                "title, description, effective_on) VALUES "
                "(:w, :g, :no, :ecr, :title, :description, :on)"
            ),
            {
                **_scope(scoped),
                "no": no,
                "ecr": ecr_id,
                "title": values["title"],
                "description": values["description"],
                "on": values.get("effective_on"),
            },
        )
        found = _eco(connection, scoped, no)
        return found, "plm_eco", found["id"]

    return action(MODULE, context, "plm.eco.create", key, values, run, 201)


def _open_eco(connection: Connection, scoped: AuthContext, eco_no: str):
    """대상을 더하거나 뺄 수 있는 상태인지. 승인 뒤에는 묶음을 바꾸지 않는다."""
    head = _eco(connection, scoped, eco_no)
    if head["status"] not in ("DRAFT", "REVIEW"):
        raise _conflict(
            "승인·배포·취소한 지시의 대상은 바꿀 수 없습니다.",
            "ECO_NOT_OPEN",
            current=head["status"],
        )
    return head


def add_item(context: AuthContext, eco_no: str, values: dict[str, Any], key: str):
    """배포할 리비전을 묶음에 넣는다. **리비전은 ECO 하나에만 들어간다**(부분 유니크)."""

    def run(connection: Connection, scoped: AuthContext):
        head = _open_eco(connection, scoped, eco_no)
        part_revision = values.get("part_revision_id")
        document_revision = values.get("document_revision_id")
        if (part_revision is None) == (document_revision is None):
            raise _invalid(
                "part_revision_id", "품목 리비전이나 문서 리비전 하나를 고르세요."
            )
        table, column, field = (
            ("plm.part_revision", "part_revision_id", part_revision)
            if part_revision is not None
            else ("plm.document_revision", "document_revision_id", document_revision)
        )
        target = _row(
            connection,
            scoped,
            f"SELECT id, status FROM {table} WHERE {_S} AND id=:id",
            id=field,
        )
        if target is None:
            raise _invalid(column, "현재 공간의 리비전을 고르세요.")
        if target["status"] not in DRAFT_REVISION:
            raise _conflict(
                "작업 중·검토 중인 리비전만 배포 대상이 됩니다.",
                "REVISION_NOT_DRAFT",
                current=target["status"],
            )
        if _row(
            connection,
            scoped,
            f"SELECT 1 one FROM plm.eco_item WHERE {_S} AND {column}=:id",
            id=field,
        ):
            raise _conflict(
                "그 리비전은 이미 다른 지시에 들어 있습니다.", "REVISION_IN_ANOTHER_ECO"
            )
        connection.execute(
            text(
                "INSERT INTO plm.eco_item (workspace_id, generation_id, eco_id, "
                f"{column}, change_note) VALUES (:w, :g, :eco, :target, :note)"
            ),
            {
                **_scope(scoped),
                "eco": head["id"],
                "target": field,
                "note": values.get("change_note"),
            },
        )
        return (
            _rows(connection, scoped, _ITEM_SQL, id=head["id"]),
            "plm_eco_item",
            head["id"],
        )

    body = {"eco": eco_no, **values}
    return action(MODULE, context, "plm.eco_item.add", key, body, run, 201)


def remove_item(context: AuthContext, eco_no: str, item_id: int, key: str):
    def run(connection: Connection, scoped: AuthContext):
        head = _open_eco(connection, scoped, eco_no)
        removed = connection.execute(
            text(f"DELETE FROM plm.eco_item WHERE {_S} AND id=:id AND eco_id=:eco"),
            {**_scope(scoped), "id": item_id, "eco": head["id"]},
        ).rowcount
        if not removed:
            raise _missing("대상을 찾을 수 없습니다.")
        return (
            _rows(connection, scoped, _ITEM_SQL, id=head["id"]),
            "plm_eco_item",
            head["id"],
        )

    body = {"eco": eco_no, "item": item_id}
    return action(MODULE, context, "plm.eco_item.remove", key, body, run)


def _release(connection: Connection, scoped: AuthContext, eco_id: int) -> None:
    """대상을 일괄 배포한다. **이전 배포본을 먼저 폐기**한다 — 품목당 배포는 하나다.

    `plm.part_revision`에만 `obsoleted_at`이 있다. 문서 리비전은 상태만 바꾼다.
    """
    items = _rows(connection, scoped, _ITEM_SQL, id=eco_id)
    if not items:
        raise _conflict("배포할 대상이 없습니다.", "ECO_EMPTY")
    for table, key, owner, stamp in (
        (
            "plm.part_revision",
            "partRevisionId",
            "part_id",
            ", obsoleted_at=clock_timestamp()",
        ),
        ("plm.document_revision", "documentRevisionId", "document_id", ""),
    ):
        targets = [i[key] for i in items if i[key]]
        if not targets:
            continue
        # 순서가 거꾸로면 부분 유니크(품목당 배포 1건)가 거부한다.
        connection.execute(
            text(
                f"UPDATE {table} SET status='OBSOLETE'{stamp} "
                f"WHERE {_S} AND status='RELEASED' AND {owner} IN ("
                f"  SELECT {owner} FROM {table} WHERE {_S} AND id = ANY(:ids))"
            ),
            {**_scope(scoped), "ids": targets},
        )
        connection.execute(
            text(
                f"UPDATE {table} SET status='RELEASED', eco_id=:eco, "
                f"released_at=clock_timestamp() WHERE {_S} AND id = ANY(:ids)"
            ),
            {**_scope(scoped), "eco": eco_id, "ids": targets},
        )


def move_eco(context: AuthContext, eco_no: str, values: dict[str, Any], key: str):
    """상태를 옮긴다. **배포는 이 길의 끝에서만 일어난다**(승인 → 배포)."""

    def run(connection: Connection, scoped: AuthContext):
        head = _eco(connection, scoped, eco_no)
        to = values["to"]
        if (head["status"], to) not in MOVES:
            raise _conflict(
                "그 상태로는 옮길 수 없습니다.",
                "ECO_MOVE_NOT_ALLOWED",
                current=head["status"],
            )
        sets = ["status=:to"]
        params: dict[str, Any] = {**_scope(scoped), "id": head["id"], "to": to}
        if to == "APPROVED":
            reviewer = (values.get("reviewer_name") or "").strip()
            if not reviewer:
                raise _invalid("reviewer_name", "검토자 이름을 적으세요.")
            if not _rows(connection, scoped, _ITEM_SQL, id=head["id"]):
                raise _conflict("대상이 없는 지시는 승인할 수 없습니다.", "ECO_EMPTY")
            sets += ["reviewer_name=:reviewer", "approved_at=clock_timestamp()"]
            params["reviewer"] = reviewer
        if to == "REVIEW" and head["status"] == "APPROVED":
            # 승인을 물리면 검토자·승인 시각도 지운다(DB CHECK가 짝을 요구한다).
            sets += ["reviewer_name=NULL", "approved_at=NULL"]
        if to == "CANCELLED":
            reason = (values.get("cancel_reason") or "").strip()
            if not reason:
                raise _invalid("cancel_reason", "취소 사유를 적으세요.")
            sets.append("cancel_reason=:reason")
            params["reason"] = reason
        if to == "RELEASED":
            _release(connection, scoped, head["id"])
            sets.append("released_at=clock_timestamp()")
        connection.execute(
            text(f"UPDATE plm.eco SET {', '.join(sets)} WHERE {_S} AND id=:id"), params
        )
        return _eco(connection, scoped, eco_no), "plm_eco", head["id"]

    body = {"eco": eco_no, **values}
    return action(MODULE, context, "plm.eco.move", key, body, run)


def update_eco(context: AuthContext, eco_no: str, values: dict[str, Any], key: str):
    """제목·설명·적용일·영향 메모. 승인 전까지만."""

    def run(connection: Connection, scoped: AuthContext):
        head = _open_eco(connection, scoped, eco_no)
        changed = {
            k: v
            for k, v in values.items()
            if k in ("title", "description", "effective_on", "impact_note")
        }
        if changed:
            sets = ", ".join(f"{column}=:{column}" for column in changed)
            connection.execute(
                text(f"UPDATE plm.eco SET {sets} WHERE {_S} AND id=:id"),
                {**_scope(scoped), "id": head["id"], **changed},
            )
        return _eco(connection, scoped, eco_no), "plm_eco", head["id"]

    body = {"eco": eco_no, **values}
    return action(MODULE, context, "plm.eco.update", key, body, run)


def draft_revisions(context: AuthContext) -> list[dict[str, Any]]:
    """ECO 대상으로 고를 수 있는 리비전 — 작업 중·검토 중이고 아직 어느 지시에도 없는 것."""
    with read() as connection:
        scoped = read_scope(connection, context, MODULE)
        return _rows(
            connection,
            scoped,
            """
SELECT r.id, 'PART' kind, p.part_no code, p.name, r.rev, r.status
FROM plm.part_revision r
JOIN plm.part p ON p.workspace_id=r.workspace_id
 AND p.generation_id=r.generation_id AND p.id=r.part_id
WHERE r.workspace_id=:w AND r.generation_id=:g AND r.status IN ('WORKING','REVIEW')
  AND NOT EXISTS (SELECT 1 FROM plm.eco_item i
                   WHERE i.workspace_id=r.workspace_id
                     AND i.generation_id=r.generation_id AND i.part_revision_id=r.id)
UNION ALL
SELECT v.id, 'DOCUMENT', d.doc_no, d.title, v.rev, v.status
FROM plm.document_revision v
JOIN plm.document d ON d.workspace_id=v.workspace_id
 AND d.generation_id=v.generation_id AND d.id=v.document_id
WHERE v.workspace_id=:w AND v.generation_id=:g AND v.status IN ('WORKING','REVIEW')
  AND NOT EXISTS (SELECT 1 FROM plm.eco_item i
                   WHERE i.workspace_id=v.workspace_id
                     AND i.generation_id=v.generation_id
                     AND i.document_revision_id=v.id)
ORDER BY 2, 3, 5
""",
        )
