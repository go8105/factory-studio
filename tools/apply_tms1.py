#!/usr/bin/env python3
"""TMS-1a: 승인된 목표 설계(schema-target.json)의 TMS를 제품 설계(schema.json)로 옮긴다.

W3(현장·물류)의 마지막 솔루션. 목표 설계에서 **그대로** 복사하므로 설계와 제품이 갈라지지 않는다.
  - tms 10테이블 (DSN-23): 운송사·차량·기사·권역·배송지·운임표·배차·방문·운행 비용·정산
  - 모듈 키 'tms' (core.workspace_module · core.app_review)

**TMS는 업무 스키마 밖을 참조하지 않는다.** ERP 출하지시·발주·거래처와 WMS 입고 예정은
**번호·코드 스냅샷**이고, 상차·배송·정산 결과는 ERP·WMS가 TMS 조회로 읽는다(FS-013 §6, DSN-23 0장).
그래서 FK는 tms 안과 `core.data_generation`뿐이다.

본보기는 `apply_pop1.py`다(POP도 새 스키마 하나를 통째로 옮겼다). 기존 표를 고치지 않으므로
제자리 교체(`REPLACEMENTS`)·nullable 동기화는 없다.

마이그레이션은 tools/build_migration.py가 이 결과로 만든다. 멱등(두 번 돌려도 같다).
"""

from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CURRENT = ROOT / "docs/db/schema-metadata/schema.json"
TARGET = ROOT / "docs/db/schema-metadata/schema-target.json"
VERSION = "0.38.0"
TASK = "TMS-1a"
DATE = "2026-12-25"
NEW_SCHEMAS = ("tms",)
MODULE_KEY = "tms"
CHANGE = (
    "TMS 10테이블(운송사·차량·기사·권역·배송지·운임표·배차·배송지 방문·운행 비용·"
    "운송사 정산)과 모듈 키 tms. 목표 설계 DSN-23에서 그대로 옮김"
)
STATUS = "마이그레이션 tms1 적용 대상"


def wanted(name: str) -> bool:
    return name.split(".", 1)[0] in NEW_SCHEMAS


def add_module_key(current: dict) -> None:
    """모듈 키 'tms'만 더한다. 아직 만들지 않은 솔루션 키는 제품에 넣지 않는다."""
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


def apply(current: dict, target: dict) -> bool:
    """current를 제자리에서 바꾸고, 바뀌었으면 True."""
    have = {t["name"] for t in current["tables"]}
    add = [t for t in target["tables"] if wanted(t["name"]) and t["name"] not in have]
    if not add:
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
                "tms": sum(t["name"].startswith("tms.") for t in current["tables"]),
            },
            ensure_ascii=False,
        )
    )


if __name__ == "__main__":
    main()
