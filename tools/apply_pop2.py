#!/usr/bin/env python3
"""POP-1e: 스캔 원장의 대상 종류에 **품목(ITEM)**을 더한다.

DSN-22 §3의 대상 목록(LOT·박스·팔레트·지시·작업자·설비·위치·자재 LOT)에 품목이 빠져 있었다.
창고 입고 검수(T-10)는 품목 바코드를 찍고, WMS `pop_context`는 그것을 ITEM으로 돌려준다 —
목록에 없으면 스캔 원장에 적는 순간 CHECK에 걸린다. 설계의 구멍이라 목록을 넓힌다.

목표 설계(schema-target.json)와 제품 설계(schema.json) 둘 다 고친다. 멱등이다.
마이그레이션 pop2가 이 결과를 따른다.
"""

from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FILES = (
    ROOT / "docs/db/schema-metadata/schema.json",
    ROOT / "docs/db/schema-metadata/schema-target.json",
)
OLD = (
    "target_kind IN ('LOT', 'BOX', 'PALLET', 'WORK_ORDER', 'WORKER', 'EQUIPMENT', "
    "'LOCATION', 'MATERIAL_LOT', 'UNKNOWN')"
)
NEW = (
    "target_kind IN ('LOT', 'BOX', 'PALLET', 'WORK_ORDER', 'WORKER', 'EQUIPMENT', "
    "'LOCATION', 'MATERIAL_LOT', 'ITEM', 'UNKNOWN')"
)
VERSION = "0.37.1"
TASK = "POP-1e"
DATE = "2026-12-24"


def apply(schema: dict, stamp: bool) -> bool:
    """`stamp`는 제품 설계에만 찍는다 — 목표 설계의 머리말은 목표의 것이다."""
    changed = False
    for c in schema["constraints"]:
        if c.get("table") == "pop.scan" and OLD in c.get("expression", ""):
            c["expression"] = c["expression"].replace(OLD, NEW)
            changed = True
    if changed and stamp:
        schema["version"] = VERSION
        schema["task"] = TASK
        schema["date"] = DATE
    # 목표 설계는 제품 설계의 작업 ID를 base_task로 따라간다(tools/validate_db_design.py).
    if changed and not stamp:
        schema["base_task"] = TASK
    return changed


def main() -> None:
    done = {}
    for path in FILES:
        schema = json.loads(path.read_text(encoding="utf-8"))
        if apply(schema, stamp=not schema.get("target")):
            path.write_text(
                json.dumps(schema, ensure_ascii=False, indent=2) + "\n",
                encoding="utf-8",
            )
            done[path.name] = True
        else:
            done[path.name] = False
    print(json.dumps({"changed": done}, ensure_ascii=False))


if __name__ == "__main__":
    main()
