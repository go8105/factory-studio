"""MES의 "PLM에서 가져오기" — 품목과 E-BOM (DSN-24 F41·Q1·Q4, 화면 M-12·M-15).

**MES만 둘을 가져온다.** 품목은 다른 솔루션과 같은 조각(`fs.common.plm_import`)을 쓰고,
BOM은 여기서 따로 한다 — PLM의 E-BOM을 **제조 BOM의 초안**으로 베껴 오는 일이기 때문이다.

가져온 BOM은 **작성 중(draft)으로 들어온다.** PLM은 공정 투입을 모른다(Q4). 어느 공정에서
무엇을 내리는지, 손실률이 얼마인지는 생산이 채우고 그다음 게시한다. 바로 게시해 버리면
공정이 비어 있는 BOM이 작업지시에 걸린다.

`plm_bom_ref`가 `'부품번호:리비전'`이라 **같은 리비전을 두 번 가져오지 않는다**.
"""

from __future__ import annotations

from typing import Any

from sqlalchemy import Connection, text

from fs.common.auth import AuthContext
from fs.common.engine import action, read
from fs.common.errors import ApiError
from fs.common.plm_import import apply, candidates
from fs.common.scope import read_scope
from fs.plm import interface as plm

MODULE = "mes"
TABLE = "mes.item"
FIELDS = {
    "base_unit": "unit",
    "material": "material",
    "color": "color",
    "unit_weight_kg": "unitWeightKg",
    "spec": "dimensions",
}
CONSTANTS: dict[str, Any] = {}
# mes.item의 기준 단위 CHECK. 밖의 단위는 가져오기에서 막고 이유를 말한다.
UNITS = ("EA", "BOX", "KG", "M", "L", "SET")
_S = "workspace_id=:w AND generation_id=:g"


def _scope(scoped: AuthContext) -> dict[str, int]:
    return {"w": scoped.workspace_id, "g": scoped.generation_id}


def _conflict(message: str, reason: str, **details: Any) -> ApiError:
    return ApiError(409, "PRECONDITION_NOT_MET", message, {"reason": reason, **details})


# ---- 품목 (M-12) ----
def plm_candidates(context: AuthContext) -> dict[str, Any]:
    with read() as connection:
        scoped = read_scope(connection, context, MODULE)
        return candidates(connection, scoped, TABLE, UNITS)


def import_parts(context: AuthContext, part_nos: list[str], key: str):
    def run(connection: Connection, scoped: AuthContext):
        done = apply(
            connection,
            scoped,
            TABLE,
            part_nos,
            fields=FIELDS,
            constants=CONSTANTS,
            units=UNITS,
        )
        return done, "mes_item", 0

    return action(MODULE, context, "mes.item.plm_import", key, {"parts": part_nos}, run)


# ---- BOM (M-15) ----
def _items(connection: Connection, scoped: AuthContext, codes: list[str]):
    rows = connection.execute(
        text(
            f"SELECT id, item_code FROM mes.item WHERE {_S} AND item_code = ANY(:codes)"
        ),
        {**_scope(scoped), "codes": codes},
    )
    return {row.item_code: row.id for row in rows}


def _taken(connection: Connection, scoped: AuthContext) -> dict[str, str]:
    """이미 가져온 BOM — `'부품번호:리비전'` → `'BOM코드:버전'`."""
    rows = connection.execute(
        text(
            f"SELECT plm_bom_ref, bom_code, version_no FROM mes.bom_version "
            f"WHERE {_S} AND plm_bom_ref IS NOT NULL"
        ),
        _scope(scoped),
    )
    return {row.plm_bom_ref: f"{row.bom_code}:{row.version_no}" for row in rows}


def _bom_rows(connection: Connection, scoped: AuthContext) -> list[dict[str, Any]]:
    """배포 BOM이 있는 품목만. 품목 수만큼 BOM을 읽는다 — 설계 품목은 몇 안 된다."""
    parts = plm.released_parts(connection, scoped)
    if parts is None:
        return []
    taken = _taken(connection, scoped)
    here = _items(connection, scoped, [p["partNo"] for p in parts])
    rows = []
    for part in parts:
        bom = plm.released_bom(connection, scoped, part["partNo"])
        if bom is None or not bom["lines"]:
            continue
        ref = f"{bom['partNo']}:{bom['rev']}"
        missing = [
            line["childPartNo"]
            for line in bom["lines"]
            if line["childPartNo"] not in here
        ]
        rows.append(
            {
                "partNo": bom["partNo"],
                "name": part["name"],
                "rev": bom["rev"],
                "releasedAt": bom["releasedAt"],
                "lineCount": len(bom["lines"]),
                "localCode": taken.get(ref),
                # 상위·하위가 MES 품목으로 있어야 BOM을 만들 수 있다. 없는 것을 이름으로 말한다.
                "missingItems": ([] if bom["partNo"] in here else [bom["partNo"]])
                + missing,
                "state": "SAME" if ref in taken else "NEW",
            }
        )
    return rows


def plm_bom_candidates(context: AuthContext) -> dict[str, Any]:
    with read() as connection:
        scoped = read_scope(connection, context, MODULE)
        if not plm.enabled(connection, scoped):
            return {"sourceOff": "plm", "rows": []}
        return {"sourceOff": None, "rows": _bom_rows(connection, scoped)}


def import_bom(context: AuthContext, part_no: str, key: str):
    """배포 E-BOM 한 건을 제조 BOM 초안으로. 품목이 없으면 거절한다 — 먼저 가져오라고 말한다."""

    def run(connection: Connection, scoped: AuthContext):
        bom = plm.released_bom(connection, scoped, part_no)
        if bom is None:
            raise _conflict(
                "그 부품의 배포 BOM이 없습니다.", "NO_RELEASED_BOM", partNo=part_no
            )
        if not bom["lines"]:
            raise _conflict("구성이 없는 BOM입니다.", "BOM_EMPTY", partNo=part_no)
        ref = f"{bom['partNo']}:{bom['rev']}"
        taken = _taken(connection, scoped)
        if ref in taken:
            # 멱등 — 같은 리비전을 다시 눌러도 버전이 늘지 않는다.
            return (
                {"ref": ref, "bom": taken[ref], "created": False},
                "mes_bom_version",
                0,
            )
        codes = [bom["partNo"]] + [line["childPartNo"] for line in bom["lines"]]
        here = _items(connection, scoped, codes)
        missing = [code for code in codes if code not in here]
        if missing:
            raise _conflict("품목을 먼저 가져오세요.", "ITEMS_MISSING", missing=missing)
        item_id = here[bom["partNo"]]
        version = connection.execute(
            text(
                f"SELECT COALESCE(max(version_no), 0) + 1 FROM mes.bom_version "
                f"WHERE {_S} AND item_id=:item"
            ),
            {**_scope(scoped), "item": item_id},
        ).scalar_one()
        code = f"BOM-{bom['partNo']}-{bom['rev']}"
        version_id = connection.execute(
            text(
                "INSERT INTO mes.bom_version (workspace_id, generation_id, bom_code, "
                "item_id, version_no, plm_bom_ref) VALUES "
                "(:w, :g, :code, :item, :version, :ref) RETURNING id"
            ),
            {
                **_scope(scoped),
                "code": code,
                "item": item_id,
                "version": version,
                "ref": ref,
            },
        ).scalar_one()
        connection.execute(
            text(
                "INSERT INTO mes.bom_line (workspace_id, generation_id, "
                "bom_version_id, line_no, material_item_id, qty_per_unit, unit) "
                "VALUES (:w, :g, :version, :line_no, :material, :qty, :unit)"
            ),
            [
                {
                    **_scope(scoped),
                    "version": version_id,
                    "line_no": line["lineNo"],
                    "material": here[line["childPartNo"]],
                    "qty": line["qty"],
                    "unit": line["unit"],
                }
                for line in bom["lines"]
            ],
        )
        return (
            {"ref": ref, "bom": f"{code}:{version}", "created": True},
            "mes_bom_version",
            version_id,
        )

    body = {"partNo": part_no}
    return action(MODULE, context, "mes.bom_version.plm_import", key, body, run, 201)
