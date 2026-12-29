"""PLM 읽기 전용 조회 인터페이스 (DSN-24 §6).

PLM은 **남의 스키마에 쓰지 않는다**(Q1). 배포한 리비전을 여기로 내주면 MES·ERP·WMS·QMS가
"PLM에서 가져오기"로 자기 마스터에 반영한다 — 자동 동기화는 없다. PLM이 꺼져 있으면 None이다
(빈 목록 '아직 배포한 것이 없다'와 구분하라고 그렇게 한다).

**배포(RELEASED)만 내준다.** 작업 중·검토 중 리비전은 설계가 아직 손대는 중이라 밖으로 나가지 않는다.

`since`를 주면 그 시각 **뒤에** 배포한 것만 준다. 안 주면 전부다.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import Connection, text

from fs.common.auth import AuthContext
from fs.common.scope import module_available


def enabled(connection: Connection, scoped: AuthContext) -> bool:
    """PLM 사용 여부. None 반환이 '꺼짐'인지 '대상 없음'인지 구분할 때 쓴다."""
    return module_available(connection, scoped.workspace_id, "plm")


def _s(scoped: AuthContext) -> dict[str, Any]:
    return {"w": scoped.workspace_id, "g": scoped.generation_id}


def _iso(value: Any) -> str | None:
    return None if value is None else value.isoformat()


def _num(value: Any) -> str | None:
    return None if value is None else str(value)


_SINCE = " AND (CAST(:since AS timestamptz) IS NULL OR {column} > :since)"

# 배포 리비전 = 품목당 하나. 사양 속성은 리비전에 붙는다(DSN-24 F03).
_RELEASED_PARTS = """
SELECT p.part_no, p.name, p.unit, k.code class_code, k.name class_name,
       r.rev, r.material, r.unit_weight_kg, r.dimensions, r.color, r.surface,
       r.spec_note, r.released_at, e.eco_no
FROM plm.part_revision r
JOIN plm.part p ON p.workspace_id=r.workspace_id
 AND p.generation_id=r.generation_id AND p.id=r.part_id
LEFT JOIN plm.part_class k ON k.workspace_id=p.workspace_id
 AND k.generation_id=p.generation_id AND k.id=p.class_id
LEFT JOIN plm.eco e ON e.workspace_id=r.workspace_id
 AND e.generation_id=r.generation_id AND e.id=r.eco_id
WHERE r.workspace_id=:w AND r.generation_id=:g AND r.status='RELEASED'
"""


def released_parts(
    connection: Connection, scoped: AuthContext, since: datetime | None = None
) -> list[dict[str, Any]] | None:
    """배포 품목 리비전 `[{partNo, name, unit, classCode, rev, material, …, releasedAt}]`.

    PLM이 꺼져 있으면 None. MES·ERP·WMS·QMS의 "PLM에서 가져오기"가 읽는다(Q1).
    **부품 번호가 각 솔루션 품목 코드의 원천이다** — 가져올 때 같은 코드를 쓴다.
    """
    if not enabled(connection, scoped):
        return None
    rows = connection.execute(
        text(
            _RELEASED_PARTS
            + _SINCE.format(column="r.released_at")
            + " ORDER BY p.part_no"
        ),
        {**_s(scoped), "since": since},
    ).mappings()
    return [
        {
            "partNo": r["part_no"],
            "name": r["name"],
            "unit": r["unit"],
            "classCode": r["class_code"],
            "className": r["class_name"],
            "rev": r["rev"],
            "material": r["material"],
            "unitWeightKg": _num(r["unit_weight_kg"]),
            "dimensions": r["dimensions"],
            "color": r["color"],
            "surface": r["surface"],
            "specNote": r["spec_note"],
            "ecoNo": r["eco_no"],
            "releasedAt": _iso(r["released_at"]),
        }
        for r in rows
    ]


def released_bom(
    connection: Connection, scoped: AuthContext, part_no: str, rev: str | None = None
) -> dict[str, Any] | None:
    """배포 E-BOM `{partNo, rev, releasedAt, lines:[{lineNo, childPartNo, qty, unit, substitutes}]}`.

    PLM이 꺼져 있거나 그 부품의 배포 리비전이 없으면 None — 구분은 `enabled()`로 한다.
    `rev`를 주면 그 리비전(폐기본 포함), 안 주면 **현재 배포본**이다.
    MES가 읽어 제조 BOM으로 만든다(Q4) — PLM은 공정 투입을 모른다.
    """
    if not enabled(connection, scoped):
        return None
    head = (
        connection.execute(
            text(
                "SELECT r.id, p.part_no, r.rev, r.released_at "
                "FROM plm.part_revision r JOIN plm.part p "
                " ON p.workspace_id=r.workspace_id AND p.generation_id=r.generation_id "
                " AND p.id=r.part_id "
                "WHERE r.workspace_id=:w AND r.generation_id=:g AND p.part_no=:no "
                " AND (CAST(:rev AS varchar) IS NULL AND r.status='RELEASED' "
                "      OR r.rev=:rev AND r.status IN ('RELEASED','OBSOLETE'))"
            ),
            {**_s(scoped), "no": part_no, "rev": rev},
        )
        .mappings()
        .first()
    )
    if head is None:
        return None
    lines = (
        connection.execute(
            text(
                "SELECT b.id, b.line_no, c.part_no child_part_no, c.name child_name, "
                "       b.qty, b.unit, b.note "
                "FROM plm.bom_line b JOIN plm.part c "
                " ON c.workspace_id=b.workspace_id AND c.generation_id=b.generation_id "
                " AND c.id=b.child_part_id "
                "WHERE b.workspace_id=:w AND b.generation_id=:g "
                " AND b.parent_revision_id=:id ORDER BY b.line_no"
            ),
            {**_s(scoped), "id": head["id"]},
        )
        .mappings()
        .all()
    )
    subs = (
        connection.execute(
            text(
                "SELECT s.bom_line_id, p.part_no, p.name, s.priority "
                "FROM plm.substitute s JOIN plm.part p "
                " ON p.workspace_id=s.workspace_id AND p.generation_id=s.generation_id "
                " AND p.id=s.substitute_part_id "
                "WHERE s.workspace_id=:w AND s.generation_id=:g "
                " AND s.bom_line_id = ANY(:ids) ORDER BY s.bom_line_id, s.priority"
            ),
            {**_s(scoped), "ids": [line["id"] for line in lines]},
        )
        .mappings()
        .all()
    )
    return {
        "partNo": head["part_no"],
        "rev": head["rev"],
        "releasedAt": _iso(head["released_at"]),
        "lines": [
            {
                "lineNo": line["line_no"],
                "childPartNo": line["child_part_no"],
                "childName": line["child_name"],
                "qty": _num(line["qty"]),
                "unit": line["unit"],
                "note": line["note"],
                "substitutes": [
                    {
                        "partNo": s["part_no"],
                        "name": s["name"],
                        "priority": s["priority"],
                    }
                    for s in subs
                    if s["bom_line_id"] == line["id"]
                ],
            }
            for line in lines
        ],
    }


def eco_releases(
    connection: Connection, scoped: AuthContext, since: datetime | None = None
) -> list[dict[str, Any]] | None:
    """배포한 ECO `[{ecoNo, title, effectiveOn, releasedAt, parts:[{partNo, rev, changeNote}]}]`.

    PLM이 꺼져 있으면 None. QMS가 **4M 변경 신고 후보**로 읽는다(Q3) — PLM은 QMS에 쓰지 않는다.
    문서만 바뀐 ECO도 올라온다. 그때 `parts`는 비어 있다.
    """
    if not enabled(connection, scoped):
        return None
    heads = (
        connection.execute(
            text(
                "SELECT id, eco_no, title, description, effective_on, released_at "
                "FROM plm.eco WHERE workspace_id=:w AND generation_id=:g "
                " AND status='RELEASED'"
                + _SINCE.format(column="released_at")
                + " ORDER BY released_at, eco_no"
            ),
            {**_s(scoped), "since": since},
        )
        .mappings()
        .all()
    )
    items = (
        connection.execute(
            text(
                "SELECT i.eco_id, p.part_no, r.rev, i.change_note "
                "FROM plm.eco_item i JOIN plm.part_revision r "
                " ON r.workspace_id=i.workspace_id AND r.generation_id=i.generation_id "
                " AND r.id=i.part_revision_id "
                "JOIN plm.part p ON p.workspace_id=r.workspace_id "
                " AND p.generation_id=r.generation_id AND p.id=r.part_id "
                "WHERE i.workspace_id=:w AND i.generation_id=:g "
                " AND i.eco_id = ANY(:ids) ORDER BY p.part_no"
            ),
            {**_s(scoped), "ids": [h["id"] for h in heads]},
        )
        .mappings()
        .all()
    )
    return [
        {
            "ecoNo": h["eco_no"],
            "title": h["title"],
            "description": h["description"],
            "effectiveOn": None
            if h["effective_on"] is None
            else str(h["effective_on"]),
            "releasedAt": _iso(h["released_at"]),
            "parts": [
                {
                    "partNo": i["part_no"],
                    "rev": i["rev"],
                    "changeNote": i["change_note"],
                }
                for i in items
                if i["eco_id"] == h["id"]
            ],
        }
        for h in heads
    ]


_SUMMARY = """
SELECT (SELECT count(*) FROM plm.part_revision r
        WHERE r.workspace_id=:w AND r.generation_id=:g AND r.status='RELEASED'
          AND to_char(r.released_at AT TIME ZONE 'Asia/Seoul', 'YYYY-MM') = :month
       ) released_parts,
       (SELECT count(*) FROM plm.eco e
        WHERE e.workspace_id=:w AND e.generation_id=:g AND e.status='RELEASED'
          AND to_char(e.released_at AT TIME ZONE 'Asia/Seoul', 'YYYY-MM') = :month
       ) released_ecos,
       (SELECT count(*) FROM plm.ecr c
        WHERE c.workspace_id=:w AND c.generation_id=:g AND c.status='OPEN'
       ) open_ecrs,
       (SELECT count(*) FROM plm.project j
        WHERE j.workspace_id=:w AND j.generation_id=:g AND j.status='ACTIVE'
       ) active_projects,
       (SELECT count(*) FROM plm.gate t JOIN plm.project j
          ON j.workspace_id=t.workspace_id AND j.generation_id=t.generation_id
         AND j.id=t.project_id
        WHERE t.workspace_id=:w AND t.generation_id=:g AND t.status='OPEN'
          AND j.status='ACTIVE' AND t.planned_on <= CURRENT_DATE
       ) overdue_gates
"""


def monthly_summary(
    connection: Connection, scoped: AuthContext, month: str
) -> dict[str, Any] | None:
    """그 달 설계 요약 `{month, releasedPartCount, releasedEcoCount, openEcrCount, …}`.

    PLM이 꺼져 있으면 None. EIP 타일이 읽는다. 배포는 **배포 시각의 한국 날짜** 기준이고,
    열린 ECR·진행 프로젝트·지난 게이트는 달과 무관한 **지금 상태**다.
    """
    if not enabled(connection, scoped):
        return None
    row = (
        connection.execute(text(_SUMMARY), {**_s(scoped), "month": month})
        .mappings()
        .one()
    )
    return {
        "month": month,
        "releasedPartCount": row["released_parts"],
        "releasedEcoCount": row["released_ecos"],
        "openEcrCount": row["open_ecrs"],
        "activeProjectCount": row["active_projects"],
        "overdueGateCount": row["overdue_gates"],
    }
