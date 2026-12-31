#!/usr/bin/env python3
"""SCM-1a: 승인된 목표 설계(schema-target.json)의 SCM을 제품 설계(schema.json)로 옮긴다.

W4(설계·영업)의 셋째 솔루션. 목표 설계에서 **그대로** 복사하므로 설계와 제품이 갈라지지 않는다.
  - scm 9테이블 (DSN-26): 계획 품목·공급처 품목·수요 이력·수요 예측·예측 명세·
    S&OP 계획·S&OP 명세·재고 정책·공급처 성과
  - 모듈 키 'scm' (core.workspace_module · core.app_review)
  - `erp.sales_plan`의 `scm_forecast_ref`(Q3) — **이 하나만 기존 표를 고친다**

**SCM은 계획·분석만 한다**(DSN-26 Q1). 품목·공급처 코드는 ERP·MES 스냅샷이고 실행은
ERP·MES·WMS가 "SCM에서 가져오기"로 받는다. 그래서 FK는 scm 안과 `core.data_generation`뿐이다.

설계서 §4-2는 "다른 스키마 변경 1건"(core 모듈 키 CHECK)이라고만 적었지만 목표 스키마에는
`erp.sales_plan.scm_forecast_ref`가 함께 있다 — CRM-1a·PLM-1a와 같은 틀림이고 **목표가 맞다**.
받는 쪽 칸은 추적용이라 유니크를 달지 않는다(확정 예측 한 건이 여러 월 판매계획을 낳는다).
나중에 넣으면 `scm2`를 따로 만들어야 한다.

본보기는 `apply_crm1.py`다. 마이그레이션은 tools/build_migration.py가 이 결과로 만든다. 멱등.
"""

from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CURRENT = ROOT / "docs/db/schema-metadata/schema.json"
TARGET = ROOT / "docs/db/schema-metadata/schema-target.json"
VERSION = "0.41.0"
TASK = "SCM-1a"
DATE = "2026-12-31"
NEW_SCHEMAS = ("scm",)
MODULE_KEY = "scm"
# 기존 표에 더하는 칸. 목표 설계에서 그대로 가져오고, 그 표의 새 제약도 함께 옮긴다.
EXTRA_COLUMNS = {
    "erp.sales_plan": ("scm_forecast_ref",),
}
CHANGE = (
    "SCM 9테이블(계획 품목·공급처 품목·수요 이력·수요 예측·예측 명세·S&OP 계획·"
    "S&OP 명세·재고 정책·공급처 성과)과 모듈 키 scm, "
    "erp.sales_plan의 SCM 확정 예측 참조. 목표 설계 DSN-26에서 그대로 옮김"
)
STATUS = "마이그레이션 scm1 적용 대상"


def wanted(name: str) -> bool:
    return name.split(".", 1)[0] in NEW_SCHEMAS


def add_module_key(current: dict) -> None:
    """모듈 키 'scm'만 더한다. 아직 만들지 않은 솔루션 키는 제품에 넣지 않는다."""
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
                "scm": sum(t["name"].startswith("scm.") for t in current["tables"]),
                "constraints": len(current["constraints"]),
                "relations": len(current["relations"]),
            },
            ensure_ascii=False,
        )
    )


if __name__ == "__main__":
    main()
