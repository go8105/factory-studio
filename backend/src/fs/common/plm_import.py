"""PLM 배포 품목 가져오기 — MES·ERP·WMS가 함께 쓰는 조각 (DSN-24 F41·Q1).

**PLM은 남의 스키마에 쓰지 않는다.** 각 솔루션이 자기 품목표에 **직접 복사해 넣는다**. 자동
동기화는 없다 — 사람이 누를 때만, 그때의 배포 리비전을 **스냅샷**으로 가져온다.

맞추는 열쇠는 **부품 번호 = 품목 코드**다(F01 — 부품 번호가 다른 솔루션 코드의 원천).
같은 코드가 이미 있으면 덮어쓰지 않고 **PLM이 주는 칸만** 고친다. 그 솔루션이 따로 채운 칸
(과세 구분·안전 재고·창고 같은 것)은 건드리지 않는다.

가져오기는 **멱등**이다. 같은 리비전을 다시 누르면 아무것도 바뀌지 않고 '그대로' 로 센다.
"""

from __future__ import annotations

from typing import Any

from sqlalchemy import Connection, text

from fs.common.auth import AuthContext
from fs.plm import interface as plm

# 가져올 수 있는 상태. 화면이 이 글자로 배지를 만든다.
NEW, UPDATE, SAME, BLOCKED = "NEW", "UPDATE", "SAME", "BLOCKED"
_S = "workspace_id=:w AND generation_id=:g"


def _scope(scoped: AuthContext) -> dict[str, int]:
    return {"w": scoped.workspace_id, "g": scoped.generation_id}


def _local(
    connection: Connection, scoped: AuthContext, table: str, codes: list[str]
) -> dict[str, Any]:
    if not codes:
        return {}
    rows = connection.execute(
        text(
            f"SELECT item_code, name, plm_part_no, plm_revision FROM {table} "
            f"WHERE {_S} AND item_code = ANY(:codes)"
        ),
        {**_scope(scoped), "codes": codes},
    ).mappings()
    return {row["item_code"]: dict(row) for row in rows}


def candidates(
    connection: Connection,
    scoped: AuthContext,
    table: str,
    units: tuple[str, ...] | None = None,
) -> dict[str, Any]:
    """가져올 수 있는 배포 품목. PLM이 꺼져 있으면 `sourceOff`가 'plm'이고 목록은 비어 있다.

    이미 같은 리비전을 가져왔으면 `SAME`으로 남겨 둔다 — 목록에서 지우면 "가져왔다"는 사실이
    화면에서 사라진다.

    `units`를 주면 그 솔루션이 받는 단위만 가져올 수 있다. PLM의 단위 칸은 자유 글자라서
    받는 쪽 CHECK에 걸릴 수 있는데, **왜 못 가져오는지 화면이 말해야** 한다 — 저장하다 터지면
    아무도 모른다.
    """
    parts = plm.released_parts(connection, scoped)
    if parts is None:
        return {"sourceOff": "plm", "rows": []}
    local = _local(connection, scoped, table, [p["partNo"] for p in parts])
    rows = []
    for part in parts:
        here = local.get(part["partNo"])
        blocked = units is not None and part["unit"] not in units
        rows.append(
            {
                **part,
                "localCode": None if here is None else here["item_code"],
                "localName": None if here is None else here["name"],
                "localRevision": None if here is None else here["plm_revision"],
                "blockedReason": f"단위는 {', '.join(units)} 중 하나여야 합니다."
                if blocked and units is not None
                else None,
                "state": BLOCKED
                if blocked
                else NEW
                if here is None
                else SAME
                if here["plm_revision"] == part["rev"]
                else UPDATE,
            }
        )
    return {"sourceOff": None, "rows": rows}


def apply(
    connection: Connection,
    scoped: AuthContext,
    table: str,
    part_nos: list[str],
    *,
    fields: dict[str, str],
    constants: dict[str, Any],
    units: tuple[str, ...] | None = None,
) -> dict[str, Any]:
    """고른 부품 번호를 품목표에 넣거나 고친다.

    `fields`는 **목적 칸 → PLM 값 이름**이고, `constants`는 새로 넣을 때만 쓰는 고정값이다
    (PLM은 과세 구분이나 재고 분류를 모른다 — 그 솔루션의 기본값으로 시작하고 사람이 고친다).
    """
    found = candidates(connection, scoped, table, units)
    if found["sourceOff"]:
        return {
            "sourceOff": found["sourceOff"],
            "created": 0,
            "updated": 0,
            "same": 0,
            "blocked": 0,
        }
    wanted = set(part_nos)
    counts = {"created": 0, "updated": 0, "same": 0, "blocked": 0}
    for row in found["rows"]:
        if row["partNo"] not in wanted:
            continue
        if row["state"] in (SAME, BLOCKED):
            counts["same" if row["state"] == SAME else "blocked"] += 1
            continue
        values = {
            column: row[source] for column, source in fields.items() if source in row
        }
        if row["state"] == NEW:
            columns = {
                "item_code": row["partNo"],
                "name": row["name"],
                "plm_part_no": row["partNo"],
                "plm_revision": row["rev"],
                **constants,
                **values,
            }
            names = ", ".join(columns)
            binds = ", ".join(f":{name}" for name in columns)
            connection.execute(
                text(
                    f"INSERT INTO {table} (workspace_id, generation_id, {names}) "
                    f"VALUES (:w, :g, {binds})"
                ),
                {**_scope(scoped), **columns},
            )
            counts["created"] += 1
        else:
            # 그 솔루션이 따로 채운 칸은 건드리지 않는다 — PLM이 주는 것만 덮어쓴다.
            columns = {
                "name": row["name"],
                "plm_part_no": row["partNo"],
                "plm_revision": row["rev"],
                **values,
            }
            sets = ", ".join(f"{name}=:{name}" for name in columns)
            connection.execute(
                text(f"UPDATE {table} SET {sets} WHERE {_S} AND item_code=:item_code"),
                {**_scope(scoped), **columns, "item_code": row["partNo"]},
            )
            counts["updated"] += 1
    return {"sourceOff": None, **counts}
