"""PLM 설계 예제 (DSN-24, PLM-1g).

**부품 번호를 코드북 품목 코드와 같게 둔다.** 그래야 각 솔루션의 "PLM에서 가져오기"가
빈 목록이 아니라 실제 품목과 맞물린다 — 부품 번호가 다른 솔루션 품목 코드의 원천이라는
규칙(F01)이 화면에서 바로 보인다.

**가져오기는 하나도 해 두지 않는다.** `plm_part_no`를 미리 채워 두면 PD-11이 처음부터 다
차 있고 방문자가 누를 것이 없다. 비워 두면 M-12·E-16·W-07·Q-12에서 직접 가져와 보고,
PD-11에서 그 결과가 차오르는 것을 볼 수 있다.

남겨 둔 것(직접 해 볼 것):
- **FG-C100 리비전 B가 작업 중**이고 `ECO-…-001`(작성 중)에 대상으로 들어 있다 — 검토 →
  승인 → 배포까지 눌러 볼 수 있다. 배포하면 A가 폐기되고 PD-11에 '옛 리비전'이 뜬다.
- **FG-T300 리비전 A는 검토 중**이다. 아직 배포 전이라 밖으로 나가지 않는다.
- **열린 설계 변경 요청 한 건**이 남아 있다 — 그 요청으로 새 지시를 만들어 볼 수 있다.
- **설계 원가는 계산해 두지 않는다.** 확정해 두면 그 리비전의 원가가 처음부터 잠긴다.
- 개발 프로젝트의 **설계 게이트가 열려 있고 필수 산출물 하나가 남아** 있다.

번호 속 날짜(`ECR-/ECO-/PRJ-YYYYMMDD-NNN`)는 복사할 때 함께 옮긴다(`seed/copy.py`).
"""

from __future__ import annotations

from decimal import Decimal
from typing import Any

from seed.common import at, calendar_date

# (코드, 이름, 상위 코드)
CLASSES = (
    ("MECH", "기구", None),
    ("MECH-CONN", "커넥터", "MECH"),
    ("MECH-HOUS", "하우징", "MECH"),
    ("RAW", "원자재", None),
)
# (부품 번호, 이름, 단위, 분류). 번호는 코드북 품목 코드와 같다.
PARTS = (
    ("FG-C100", "커넥터 C100", "EA", "MECH-CONN"),
    ("FG-C200", "커넥터 C200", "EA", "MECH-CONN"),
    ("FG-T300", "터미널블록 T300", "EA", "MECH-CONN"),
    ("SF-H100", "사출 하우징 H100", "EA", "MECH-HOUS"),
    ("RM-PBT", "PBT 수지", "KG", "RAW"),
    ("RM-PIN", "단자 핀", "EA", "RAW"),
    # PLM에만 있는 부품 — 가져오기 목록에서 '새로 들어옴'으로 보인다.
    ("RM-PIN-ALT", "단자 핀(대체품)", "EA", "RAW"),
)
# 배포한 리비전의 사양. (부품 번호, 재질, 단위 중량, 치수, 색상, 표면 처리)
SPECS = {
    "FG-C100": ("PBT GF30", "0.0180", "30x20x10", "흑색", "무도금"),
    "FG-C200": ("PBT GF30", "0.0240", "34x22x10", "흑색", "무도금"),
    "SF-H100": ("PBT GF30", "0.0120", "28x18x9", "흑색", "무도금"),
    "RM-PBT": ("PBT 수지", None, None, "백색", None),
    "RM-PIN": ("황동", "0.0004", "12x1x1", "금색", "주석 도금"),
    "RM-PIN-ALT": ("인청동", "0.0004", "12x1x1", "금색", "주석 도금"),
}
# 상위 부품 → ((하위 부품, 수량, 단위), …)
BOMS = {
    "FG-C100": (("SF-H100", "1", "EA"), ("RM-PIN", "2", "EA")),
    "FG-C200": (("SF-H100", "1", "EA"), ("RM-PIN", "4", "EA")),
    "SF-H100": (("RM-PBT", "0.012", "KG"),),
}
# (문서 번호, 제목, 종류, 설명)
DOCUMENTS = (
    ("DWG-C100", "커넥터 C100 조립도", "DRAWING", "조립 치수와 공차"),
    ("SPEC-C100", "커넥터 C100 사양서", "SPEC", "재질·표면 처리·시험 조건"),
    ("STD-PLATE", "주석 도금 표준", "STANDARD", "도금 두께와 검사 방법"),
)
# (산출물, 필수 여부, 끝났는가)
GATE_ITEMS = {
    "PLAN": (("개발 기획서", True, True), ("원가 목표", True, True)),
    "DESIGN": (("설계 도면", True, True), ("설계 검증 보고서", True, False)),
    "PROTO": (("시작품 검사 성적서", True, False),),
    "MASS": (("양산 이관 체크리스트", True, False),),
}
GATE_DAYS = {"PLAN": -40, "DESIGN": -5, "PROTO": 30, "MASS": 90}


def _no(prefix: str, seed_date, day: int) -> str:
    return f"{prefix}-{calendar_date(seed_date, day):%Y%m%d}-001"


def seed_plm(writer: Any) -> None:
    day = writer.seed_date
    released_at = at(day, -60, 10)

    # 상위 분류를 먼저 넣어야 하위가 그 id를 가리킬 수 있다.
    roots = writer.add(
        "plm.part_class",
        [
            {"code": code, "name": name, "parent_id": None}
            for code, name, parent in CLASSES
            if parent is None
        ],
        "code",
    )
    classes = {
        **roots,
        **writer.add(
            "plm.part_class",
            [
                {"code": code, "name": name, "parent_id": roots[parent]}
                for code, name, parent in CLASSES
                if parent is not None
            ],
            "code",
        ),
    }
    parts = writer.add(
        "plm.part",
        [
            {
                "part_no": no,
                "name": name,
                "unit": unit,
                "class_id": classes[klass],
                "is_active": True,
            }
            for no, name, unit, klass in PARTS
        ],
        "part_no",
    )

    # 초판을 배포한 지시. 배포 리비전은 ECO 없이 성립하지 않는다(DB CHECK).
    first_ecr = writer.add(
        "plm.ecr",
        [
            {
                "ecr_no": _no("ECR", day, -70),
                "title": "커넥터 C100 초판 설계 확정",
                "reason": "양산 이관을 위해 설계를 확정하고 배포한다.",
                "requested_by": "설계 가",
                "requested_on": calendar_date(day, -70),
                "status": "ACCEPTED",
                "decided_at": at(day, -65, 9),
            },
            {
                # 열린 요청 — 방문자가 이것으로 새 지시를 만들어 볼 수 있다.
                "ecr_no": _no("ECR", day, -10),
                "title": "단자 핀 대체품 승인 요청",
                "reason": "주 공급사 납기가 길어 대체 핀을 설계 승인 대체품으로 올리고 싶다.",
                "requested_by": "구매 나",
                "requested_on": calendar_date(day, -10),
                "status": "OPEN",
                "decided_at": None,
            },
        ],
        "ecr_no",
    )
    first_eco_no = _no("ECO", day, -60)
    open_eco_no = _no("ECO", day, -5)
    ecos = writer.add(
        "plm.eco",
        [
            {
                "eco_no": first_eco_no,
                "ecr_id": first_ecr[_no("ECR", day, -70)],
                "title": "커넥터 C100 계열 초판 배포",
                "description": "커넥터·하우징·자재 리비전 A를 한꺼번에 배포한다.",
                "effective_on": calendar_date(day, -60),
                "status": "RELEASED",
                "reviewer_name": "설계팀장",
                "approved_at": at(day, -61, 15),
                "released_at": released_at,
                "impact_note": "초판이라 상위 구성 영향 없음.",
            },
            {
                # 작성 중 — 검토 → 승인 → 배포를 직접 눌러 볼 수 있다.
                "eco_no": open_eco_no,
                "ecr_id": None,
                "title": "커넥터 C100 하우징 두께 변경",
                "description": "성형 수축을 줄이려고 하우징 두께를 0.2mm 올린다.",
                "effective_on": calendar_date(day, 20),
                "status": "DRAFT",
                "reviewer_name": None,
                "approved_at": None,
                "released_at": None,
                "impact_note": None,
            },
        ],
        "eco_no",
    )

    # 리비전 A는 모두 배포본. FG-T300만 검토 중이고, FG-C100은 작업 중 B가 하나 더 있다.
    rows = []
    for no, *_ in PARTS:
        spec = SPECS.get(no)
        released = no != "FG-T300"
        rows.append(
            {
                "part_id": parts[no],
                "rev": "A",
                "status": "RELEASED" if released else "REVIEW",
                "material": None if spec is None else spec[0],
                "unit_weight_kg": None
                if spec is None or spec[1] is None
                else Decimal(spec[1]),
                "dimensions": None if spec is None else spec[2],
                "color": None if spec is None else spec[3],
                "surface": None if spec is None else spec[4],
                "spec_note": None,
                "eco_id": ecos[first_eco_no] if released else None,
                "released_at": released_at if released else None,
                "obsoleted_at": None,
            }
        )
    rows.append(
        {
            "part_id": parts["FG-C100"],
            "rev": "B",
            "status": "WORKING",
            "material": "PBT GF30",
            "unit_weight_kg": Decimal("0.0185"),
            "dimensions": "30x20x10.2",
            "color": "흑색",
            "surface": "무도금",
            "spec_note": "하우징 두께 0.2mm 증가",
            "eco_id": None,
            "released_at": None,
            "obsoleted_at": None,
        }
    )
    revisions = writer.add("plm.part_revision", rows, ("part_id", "rev"))

    lines = []
    for parent, children in BOMS.items():
        for index, (child, qty, unit) in enumerate(children, 1):
            lines.append(
                {
                    "parent_revision_id": revisions[(parts[parent], "A")],
                    "line_no": index,
                    "child_part_id": parts[child],
                    "qty": Decimal(qty),
                    "unit": unit,
                    "note": None,
                }
            )
    # 작업 중 B도 같은 구성으로 시작한다 — 비교 화면이 "달라진 것 없음"에서 출발한다.
    for index, (child, qty, unit) in enumerate(BOMS["FG-C100"], 1):
        lines.append(
            {
                "parent_revision_id": revisions[(parts["FG-C100"], "B")],
                "line_no": index,
                "child_part_id": parts[child],
                "qty": Decimal(qty),
                "unit": unit,
                "note": None,
            }
        )
    bom_lines = writer.add(
        "plm.bom_line", lines, ("parent_revision_id", "child_part_id")
    )
    writer.add(
        "plm.substitute",
        [
            {
                "bom_line_id": bom_lines[
                    (revisions[(parts["FG-C100"], "A")], parts["RM-PIN"])
                ],
                "substitute_part_id": parts["RM-PIN-ALT"],
                "priority": 1,
                "note": "주 공급사 납기 지연 시",
            }
        ],
    )

    documents = writer.add(
        "plm.document",
        [
            {"doc_no": no, "title": title, "doc_kind": kind}
            for no, title, kind, _ in DOCUMENTS
        ],
        "doc_no",
    )
    doc_revisions = writer.add(
        "plm.document_revision",
        [
            {
                "document_id": documents[no],
                "rev": "A",
                "status": "RELEASED",
                "description": note,
                "eco_id": ecos[first_eco_no],
                "released_at": released_at,
            }
            for no, _, _, note in DOCUMENTS
        ],
        "document_id",
    )
    writer.add(
        "plm.part_document",
        [
            {
                "part_revision_id": revisions[(parts["FG-C100"], "A")],
                "document_revision_id": doc_revisions[documents[no]],
            }
            for no in ("DWG-C100", "SPEC-C100")
        ],
    )

    writer.add(
        "plm.eco_item",
        [
            {
                "eco_id": ecos[first_eco_no],
                "part_revision_id": revisions[(parts[no], "A")],
                "document_revision_id": None,
                "change_note": "초판",
            }
            for no, *_ in PARTS
            if no != "FG-T300"
        ]
        + [
            {
                "eco_id": ecos[first_eco_no],
                "part_revision_id": None,
                "document_revision_id": doc_revisions[documents[no]],
                "change_note": "초판",
            }
            for no, _, _, _ in DOCUMENTS
        ]
        + [
            {
                "eco_id": ecos[open_eco_no],
                "part_revision_id": revisions[(parts["FG-C100"], "B")],
                "document_revision_id": None,
                "change_note": "하우징 두께 0.2mm 증가",
            }
        ],
    )

    project_no = _no("PRJ", day, -80)
    projects = writer.add(
        "plm.project",
        [
            {
                "project_no": project_no,
                "name": "커넥터 T300 신제품 개발",
                "target_part_id": parts["FG-T300"],
                "owner_name": "설계 가",
                "start_on": calendar_date(day, -80),
                "target_on": calendar_date(day, 90),
                "status": "ACTIVE",
            }
        ],
        "project_no",
    )
    gates = writer.add(
        "plm.gate",
        [
            {
                "project_id": projects[project_no],
                "gate_kind": kind,
                "seq": seq,
                "planned_on": calendar_date(day, GATE_DAYS[kind]),
                "status": "PASSED" if kind == "PLAN" else "OPEN",
                "decided_at": at(day, -40, 16) if kind == "PLAN" else None,
                "note": "원가 목표 승인" if kind == "PLAN" else None,
            }
            for seq, kind in enumerate(("PLAN", "DESIGN", "PROTO", "MASS"), 1)
        ],
        "gate_kind",
    )
    writer.add(
        "plm.gate_deliverable",
        [
            {
                "gate_id": gates[kind],
                "seq": index,
                "name": name,
                "is_required": required,
                "done_at": at(day, GATE_DAYS[kind] - 2, 14) if done else None,
                "document_revision_id": None,
            }
            for kind, items in GATE_ITEMS.items()
            for index, (name, required, done) in enumerate(items, 1)
        ],
    )
