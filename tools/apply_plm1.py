#!/usr/bin/env python3
"""PLM-1a: 승인된 목표 설계(schema-target.json)의 PLM을 제품 설계(schema.json)로 옮긴다.

W4(설계·영업)의 첫 솔루션. 목표 설계에서 **그대로** 복사하므로 설계와 제품이 갈라지지 않는다.
  - plm 16테이블 (DSN-24): 부품 분류·설계 품목·품목 리비전·문서·문서 리비전·품목 문서 연결·
    E-BOM 구성·대체 부품·ECR·ECO·변경 대상·개발 프로젝트·게이트·게이트 산출물·설계 원가·원가 명세
  - 모듈 키 'plm' (core.workspace_module · core.app_review)
  - `erp.item`에 `plm_part_no`·`plm_revision`(DSN-90) — **이것만 기존 표를 고친다**

**PLM은 업무 스키마 밖을 참조하지 않는다.** ERP 표준 단가와 MES 진행 작업지시는 조회 스냅샷이고,
배포 리비전은 각 솔루션이 "PLM에서 가져오기"로 받는다(DSN-24 Q1). FK는 plm 안과
`core.data_generation`뿐이다.

받는 쪽 칸은 대부분 이미 깔려 있다 — `mes.item`·`wms.item`의 plm 칸, `mes.bom_version.plm_bom_ref`,
`qms.change_notice.plm_eco_no`는 그 솔루션을 만들 때 함께 들어갔다. **`erp.item`만 빠져 있어서**
여기서 같이 넣는다. 나중에 넣으면 `plm2`를 따로 만들어야 한다(CMMS가 그랬다).

본보기는 `apply_tms1.py`다. 마이그레이션은 tools/build_migration.py가 이 결과로 만든다. 멱등.
"""

from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CURRENT = ROOT / "docs/db/schema-metadata/schema.json"
TARGET = ROOT / "docs/db/schema-metadata/schema-target.json"
VERSION = "0.39.0"
TASK = "PLM-1a"
DATE = "2026-12-29"
NEW_SCHEMAS = ("plm",)
MODULE_KEY = "plm"
# 기존 표에 더하는 칸. 목표 설계에서 그대로 가져오고, 그 표의 새 제약도 함께 옮긴다.
EXTRA_COLUMNS = {"erp.item": ("plm_part_no", "plm_revision")}
CHANGE = (
    "PLM 16테이블(부품 분류·설계 품목·품목 리비전·도면 문서·문서 리비전·품목 문서 연결·"
    "E-BOM 구성·대체 부품·설계 변경 요청·설계 변경 지시·변경 대상·개발 프로젝트·단계 게이트·"
    "게이트 산출물·설계 원가·설계 원가 명세)과 모듈 키 plm, erp.item의 PLM 가져오기 칸 둘. "
    "목표 설계 DSN-24에서 그대로 옮김"
)
STATUS = "마이그레이션 plm1 적용 대상"


def wanted(name: str) -> bool:
    return name.split(".", 1)[0] in NEW_SCHEMAS


def add_module_key(current: dict) -> None:
    """모듈 키 'plm'만 더한다. 아직 만들지 않은 솔루션 키는 제품에 넣지 않는다."""
    for table in ("core.workspace_module", "core.app_review"):
        for c in current["constraints"]:
            if (
                c["table"] == table
                and c["kind"] == "CHECK"
                and "module_key IN" in c["expression"]
                and f"'{MODULE_KEY}'" not in c["expression"]
            ):
                c["expression"] = c["expression"].rstrip(")") + f", '{MODULE_KEY}')"
        for code in current["code_lists"]:
            if (
                code["target"] == table
                and code["column"] == "module_key"
                and MODULE_KEY not in code["values"]
            ):
                code["values"] = [*code["values"], MODULE_KEY]


def add_extra_columns(current: dict, target: dict) -> bool:
    """기존 표에 칸을 더한다. 그 표의 **새 제약도** 목표에서 가져온다(칸만 더하면 짝 검사가 빠진다)."""
    changed = False
    for name, columns in EXTRA_COLUMNS.items():
        here = next(t for t in current["tables"] if t["name"] == name)
        there = next(t for t in target["tables"] if t["name"] == name)
        have = {c["name"] for c in here["columns"]}
        for wanted_name in columns:
            if wanted_name in have:
                continue
            here["columns"].append(
                next(c for c in there["columns"] if c["name"] == wanted_name)
            )
            changed = True
        mine = [c for c in current["constraints"] if c["table"] == name]
        for c in target["constraints"]:
            if c["table"] == name and c not in mine:
                current["constraints"].append(c)
                changed = True
    return changed


def apply(current: dict, target: dict) -> bool:
    """current를 제자리에서 바꾸고, 바뀌었으면 True."""
    have = {t["name"] for t in current["tables"]}
    add = [t for t in target["tables"] if wanted(t["name"]) and t["name"] not in have]
    extra = add_extra_columns(current, target)
    if not add and not extra:
        return False
    names = {t["name"] for t in add}
    current["tables"].extend(add)
    # 제약·관계는 **배열 끝에 붙인다** — 순번이 곧 DB 제약 이름이라 끼워 넣으면 기존 DB와 어긋난다.
    current["constraints"].extend(
        c for c in target["constraints"] if c["table"] in names
    )
    current["relations"].extend(r for r in target["relations"] if r["source"] in names)
    current["states"].extend(s for s in target.get("states", []) if s["table"] in names)
    current["code_lists"].extend(
        c for c in target.get("code_lists", []) if c["target"] in names
    )
    add_module_key(current)
    current.update(version=VERSION, task=TASK, date=DATE)
    current["change_log"].append(
        {
            "version": VERSION,
            "task": TASK,
            "date": DATE,
            "change": CHANGE,
            "status": STATUS,
        }
    )
    # 목표 설계는 base_task로 "지금 제품이 어디까지 왔는지"를 가리킨다. 안 옮기면
    # 목표 파일이 옛 작업 기준으로 검사돼 tools/test_dsn00.py가 막는다.
    target["base_task"] = TASK
    return True


def main() -> None:
    current = json.loads(CURRENT.read_text(encoding="utf-8"))
    target = json.loads(TARGET.read_text(encoding="utf-8"))
    changed = apply(current, target)
    if changed:
        CURRENT.write_text(
            json.dumps(current, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )
        TARGET.write_text(
            json.dumps(target, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )
    print(
        json.dumps(
            {
                "changed": changed,
                "version": current["version"],
                "task": current["task"],
                "tables": len(current["tables"]),
                "plm": sum(t["name"].startswith("plm.") for t in current["tables"]),
                "constraints": len(current["constraints"]),
                "relations": len(current["relations"]),
            },
            ensure_ascii=False,
        )
    )


if __name__ == "__main__":
    main()
