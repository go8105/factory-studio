"""POP 현장 단말 예제 (DSN-22, POP-1g).

**단말과 작업자만 깔아 둔다.** 스캔 원장과 확정 입력은 일부러 비운다 — 그것은 그 공간에서
실제로 찍은 것만 쌓여야 하는 기록이고, 가짜 입력을 미리 넣으면 MES·WMS의 반영 결과와
어긋난 채로 "대기"가 영원히 남는다(가져오기는 멱등 키로 한 번만 반영한다).

호출은 둘만 둔다: 끝난 것 하나(걸린 시간이 보인다)와 기다리는 것 하나(현황판이 빈 칸이
아니다). **둘 다 방문자가 쓸 사출 단말을 비워 둔다** — 단말·종류당 진행 호출은 하나뿐이라,
사출에 열린 호출을 깔아 두면 T-16에서 그 단추를 누를 수 없다.
"""

from __future__ import annotations

from typing import Any

from seed.common import at

# (코드, 이름, 종류, 모드, 설치 위치). 설치 위치는 MES 공정 코드·WMS 위치 코드의 스냅샷이다.
TERMINALS = (
    ("T-INJ1", "사출 키오스크", "KIOSK", "PRODUCTION", "INJ"),
    ("T-ASM1", "조립 태블릿", "TABLET", "PRODUCTION", "ASM"),
    ("T-WH1", "창고 핸디", "HANDY", "WAREHOUSE", "R-A01"),
)
# 역할 BOTH는 생산·창고 어느 단말에나 설 수 있다.
OPERATORS = (
    ("OP-1001", "현장 가", "PRODUCTION"),
    ("OP-1002", "현장 나", "BOTH"),
    ("OP-2001", "창고 다", "WAREHOUSE"),
)


def seed_pop(writer: Any) -> None:
    day = writer.seed_date
    terminals = writer.add(
        "pop.terminal",
        [
            {
                "code": code,
                "name": name,
                "kind": kind,
                "mode": mode,
                "location_code": where,
                "is_active": True,
            }
            for code, name, kind, mode, where in TERMINALS
        ],
        "code",
    )
    operators = writer.add(
        "pop.operator",
        [
            {
                "code": code,
                "name": name,
                "role": role,
                "hr_employee_code": None,
                "is_active": True,
            }
            for code, name, role in OPERATORS
        ],
        "code",
    )
    # 생산 단말 둘에 사람이 서 있다 — 방문자는 T-01을 거치지 않고 바로 찍어 볼 수 있다.
    # **창고 단말은 비워 둔다**: 시작·교대 화면도 할 일이 없으면 빈 화면이고, 교대는
    # 거기서 해 봐야 한다.
    writer.add(
        "pop.session",
        [
            {
                "terminal_id": terminals[terminal],
                "operator_id": operators[operator],
                "started_at": at(day, 0, 8),
                "ended_at": None,
            }
            for terminal, operator in (("T-INJ1", "OP-1001"), ("T-ASM1", "OP-1002"))
        ],
    )
    writer.add(
        "pop.call",
        [
            {
                "call_no": f"CL-{day:%Y%m%d}-001",
                "terminal_id": terminals["T-INJ1"],
                "operator_id": operators["OP-1001"],
                "call_kind": "MATERIAL",
                "raised_at": at(day, -1, 14),
                "status": "DONE",
                "acked_at": at(day, -1, 14, 3),
                "done_at": at(day, -1, 14, 15),
                "responder_name": "자재 반장",
                "note": "PBT 수지가 떨어졌습니다",
            },
            {
                "call_no": f"CL-{day:%Y%m%d}-002",
                "terminal_id": terminals["T-ASM1"],
                "operator_id": operators["OP-1002"],
                "call_kind": "QUALITY",
                "raised_at": at(day, 0, 9, 40),
                "status": "OPEN",
                "acked_at": None,
                "done_at": None,
                "responder_name": None,
                "note": "조립 치수가 들쭉날쭉합니다",
            },
        ],
        "call_no",
    )
