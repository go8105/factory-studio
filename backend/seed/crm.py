"""CRM 영업 예제 (DSN-25, CRM-1f).

**고객사는 아직 ERP 거래처가 아닌 신규 고객이다.** 코드(`CR-00n`)는 ERP 거래처 코드와 겹치지
않게 두었다 — 겹치면 E-15가 "그 코드를 이미 다른 거래처가 씁니다"로 막고 눌러 볼 것이 없어진다.
가져오면 고객사 코드가 그대로 거래처 코드가 된다(Q1: 거래처 1건 = 고객사 1건).

**거래처 연결은 하나도 해 두지 않는다.** `erp_partner_code`를 미리 채우면 CR-03이 처음부터
다 이어져 있고 방문자가 누를 것이 없다. 비워 두면 E-15에서 가져오고, CR-03에서 잇고,
고객 360에 ERP 거래가 차오르는 것을 볼 수 있다.

남겨 둔 것(직접 해 볼 것):
- **견적 단계 기회 하나에 열린 견적 요청**이 있다 — E-02에서 견적 초안으로 가져올 수 있다.
  품목은 ERP 품목표에 있는 코드라 막히지 않는다.
- **자격 확인한 리드 하나**가 남아 있다 — 전환하면 고객사와 주 담당자가 함께 생긴다.
- **넘긴 품질 문의 하나**가 Q-09에서 기다린다 — 수량·심각도를 적어 클레임으로 받는다.
- **협상 단계 기회 하나가 40일째 멈춰** 있고 **내일 마감 예정**이다 — CR-01의 이번 달 파이프라인과
  정체 기회에 함께 잡힌다.
- **수주도 실주도 미리 해 두지 않는다.** 그래야 전환율이 '없음'으로 시작하고, 첫 수주를
  처리했을 때 숫자가 생기는 것이 보인다.

번호 속 날짜(`LD-/OPP-/QR-/INQ-YYYYMMDD-NNN`)는 복사할 때 함께 옮긴다(`seed/copy.py`).
"""

from __future__ import annotations

from typing import Any

from seed.common import at, calendar_date

# (코드, 이름, HR 사번). 사번은 EIP가 사람별 할 일을 찾는 열쇠다(문자열이지 FK가 아니다).
REPS = (
    ("SR-01", "박영업", "E-1007"),
    ("SR-02", "정수주", "E-1008"),
)
# (코드, 이름, 업종, 사업자번호, 주소, 태그, 담당). 코드는 ERP 거래처 코드와 같다.
ACCOUNTS = (
    (
        "CR-001",
        "가온전자",
        "전자부품",
        "124-81-00001",
        "경기도 수원시 영통구 가온로 11",
        "커넥터,연간계약",
        "SR-01",
    ),
    (
        "CR-002",
        "한빛모터스",
        "자동차부품",
        "130-81-00002",
        "충청남도 아산시 한빛대로 22",
        "하우징",
        "SR-01",
    ),
    (
        "CR-003",
        "미래로보틱스",
        "로봇",
        "220-81-00003",
        "인천광역시 남동구 미래로 33",
        "터미널블록,신규",
        "SR-02",
    ),
)
# (고객사, 이름, 직위, 전화, 메일, 주 담당 여부)
CONTACTS = (
    ("CR-001", "김구매", "구매팀장", "010-2000-0001", "buy@gaon.example", True),
    ("CR-001", "이기술", "기술과장", "010-2000-0002", "tech@gaon.example", False),
    ("CR-002", "박자재", "자재팀장", "010-2000-0003", "mat@hanbit.example", True),
    ("CR-003", "최개발", "선행개발", "010-2000-0004", "dev@mirae.example", True),
)
# (코드, 이름, 종류, 시작 D-, 끝 D-, 예산)
CAMPAIGNS = (
    ("CP-EXPO26", "2026 산업전시회", "EXHIBITION", 120, 117, "8000000"),
    ("CP-WEB26", "웹 자료 다운로드", "WEB", 90, None, "1500000"),
)
# (회사, 담당자, 전화, 출처, 캠페인, 관심, 담당, 상태, D-)
LEADS = (
    (
        "세움정밀",
        "오대표",
        "010-3000-0001",
        "EXHIBITION",
        "CP-EXPO26",
        "커넥터 소량",
        "SR-01",
        "QUALIFIED",
        100,
    ),
    (
        "다온시스템",
        "한과장",
        "010-3000-0002",
        "WEB",
        "CP-WEB26",
        "터미널블록",
        "SR-02",
        "CONTACTED",
        40,
    ),
    (
        "너울전기",
        "유차장",
        "010-3000-0003",
        "REFERRAL",
        None,
        "하우징",
        "SR-01",
        "NEW",
        12,
    ),
)
# (고객사, 제목, 담당, 단계, 확률, 금액, 예상 마감 D+, 캠페인, 단계 이동 D-)
OPPORTUNITIES = (
    (
        "CR-001",
        "커넥터 C100 연간 계약",
        "SR-01",
        "QUOTE",
        60,
        "48000000",
        25,
        "CP-EXPO26",
        6,
    ),
    (
        "CR-002",
        "하우징 H100 2차 물량",
        "SR-01",
        "NEGOTIATION",
        80,
        "21000000",
        1,
        None,
        40,
    ),
    (
        "CR-003",
        "터미널블록 T300 신규 도입",
        "SR-02",
        "PROPOSAL",
        40,
        "15000000",
        55,
        "CP-WEB26",
        9,
    ),
    (
        "CR-001",
        "커넥터 C200 추가 검토",
        "SR-01",
        "DISCOVERY",
        10,
        "9000000",
        80,
        None,
        3,
    ),
)
# 기회 제목 → ((품목 코드, 품목명, 수량, 희망가), …). 코드는 ERP 품목표와 같다.
ITEMS = {
    "커넥터 C100 연간 계약": (
        ("FG-C100", "커넥터 C100", "40000", "1150"),
        ("SF-H100", "사출 하우징 H100", "40000", "50"),
    ),
    "하우징 H100 2차 물량": (("SF-H100", "사출 하우징 H100", "60000", "350"),),
    "터미널블록 T300 신규 도입": (("FG-T300", "터미널블록 T300", "6000", "2400"),),
}
# 견적 요청을 올려 둔 기회(견적 단계 하나만). ERP가 E-02에서 가져간다.
QUOTE_REQUEST = "커넥터 C100 연간 계약"
# (종류, 제목, 메모, 담당, 고객사, 기회, 잠재 고객, D-). 셋 중 하나 이상에 걸려야 한다(DB CHECK).
ACTIVITIES = (
    (
        "VISIT",
        "연간 단가 협의 방문",
        "구매팀장·기술과장 동석. 물량 4만 개 전제로 단가 재검토 요청.",
        "SR-01",
        "CR-001",
        "커넥터 C100 연간 계약",
        None,
        6,
    ),
    (
        "CALL",
        "2차 물량 납기 확인",
        "3월 말 입고 희망. 경쟁사 견적도 받는 중이라고 함.",
        "SR-01",
        "CR-002",
        "하우징 H100 2차 물량",
        None,
        40,
    ),
    (
        "MEETING",
        "신규 도입 기술 검토",
        "선행개발팀과 사양 검토. 샘플 요청 예정.",
        "SR-02",
        "CR-003",
        "터미널블록 T300 신규 도입",
        None,
        9,
    ),
    (
        "MAIL",
        "전시회 후속 자료 발송",
        "카탈로그와 단가표 보냄.",
        "SR-01",
        None,
        None,
        # 고객사도 기회도 없는 활동은 거절된다 — 전시회에서 만난 리드에 건다.
        "세움정밀",
        100,
    ),
)
# (제목, 기한 D+, 담당, 고객사)
TASKS = (
    ("견적 회신 받기", 4, "SR-01", "CR-001"),
    ("샘플 발송 준비", 9, "SR-02", "CR-003"),
    ("경쟁사 단가 확인", -3, "SR-01", "CR-002"),  # 기한 지난 할 일 하나
)
# (고객사, 종류, 제목, 내용, 품목, LOT, 상태, D-)
INQUIRIES = (
    (
        "CR-001",
        "DELIVERY",
        "3월 납기 가능 여부",
        "3월 둘째 주까지 1만 개 받을 수 있는지 확인 부탁드립니다.",
        None,
        None,
        "OPEN",
        3,
    ),
    (
        "CR-002",
        "TECH",
        "하우징 내열 사양",
        "120도 환경에서 변형이 없는지 자료를 주실 수 있나요?",
        None,
        None,
        "ANSWERED",
        14,
    ),
    (
        "CR-001",
        "QUALITY",
        "핀 간격 치수 산포",
        "입고분 일부에서 핀 간격이 규격 상한을 벗어납니다. 확인 부탁드립니다.",
        "FG-C100",
        "LOT-C100-0007",
        "TRANSFERRED",
        5,
    ),
)
ANSWER = "120도 24시간 시험 성적서를 메일로 보냈습니다. 변형량은 규격 이내입니다."


def _no(prefix: str, seed_date, day: int) -> str:
    """`<접두어>-YYYYMMDD-001`. 복사할 때 날짜만 옮긴다(`seed/copy.py`)."""
    return f"{prefix}-{calendar_date(seed_date, day):%Y%m%d}-001"


def seed_crm(writer: Any) -> None:
    day = writer.seed_date

    reps = writer.add(
        "crm.sales_rep",
        [
            {"code": code, "name": name, "hr_employee_code": hr, "is_active": True}
            for code, name, hr in REPS
        ],
        "code",
    )
    campaigns = writer.add(
        "crm.campaign",
        [
            {
                "code": code,
                "name": name,
                "kind": kind,
                "start_on": calendar_date(day, -start),
                "end_on": None if end is None else calendar_date(day, -end),
                "budget": budget,
                "currency": "KRW",
            }
            for code, name, kind, start, end, budget in CAMPAIGNS
        ],
        "code",
    )
    accounts = writer.add(
        "crm.account",
        [
            {
                "code": code,
                "name": name,
                "industry": industry,
                "business_no": business_no,
                "address": address,
                "tags": tags,
                # ERP 거래처는 아직 없다 — E-15에서 가져오고 CR-03에서 잇는다(Q1).
                "erp_partner_code": None,
                "rep_id": reps[rep],
                "is_active": True,
            }
            for code, name, industry, business_no, address, tags, rep in ACCOUNTS
        ],
        "code",
    )
    writer.add(
        "crm.contact",
        [
            {
                "account_id": accounts[account],
                "name": name,
                "title": title,
                "phone": phone,
                "email": email,
                "is_primary": primary,
            }
            for account, name, title, phone, email, primary in CONTACTS
        ],
    )
    lead_nos = {company: _no("LD", day, -since) for company, *_, since in LEADS}
    leads = writer.add(
        "crm.lead",
        [
            {
                "lead_no": lead_nos[company],
                "company_name": company,
                "contact_name": contact,
                "phone": phone,
                "source": source,
                "campaign_id": None if campaign is None else campaigns[campaign],
                "interest": interest,
                "rep_id": reps[rep],
                "status": status,
            }
            for company, contact, phone, source, campaign, interest, rep, status, since in LEADS
        ],
        "lead_no",
    )

    opportunities = writer.add(
        "crm.opportunity",
        [
            {
                "opp_no": _no("OPP", day, -moved),
                "account_id": accounts[account],
                "title": title,
                "rep_id": reps[rep],
                "stage": stage,
                "probability": probability,
                "amount": amount,
                "currency": "KRW",
                "expected_close_on": calendar_date(day, close),
                "campaign_id": None if campaign is None else campaigns[campaign],
            }
            for account, title, rep, stage, probability, amount, close, campaign, moved in OPPORTUNITIES
        ],
        "title",
    )
    # 단계 이력이 있어야 정체 기간이 센다 — 마지막 이동 시각이 그 출발점이다(CR-05·CR-09).
    writer.add(
        "crm.stage_history",
        [
            {
                "opportunity_id": opportunities[title],
                "from_stage": None,
                "to_stage": "DISCOVERY",
                "changed_at": at(
                    day, -(moved + 30 if stage != "DISCOVERY" else moved), 9
                ),
            }
            for _, title, _, stage, _, _, _, _, moved in OPPORTUNITIES
        ]
        + [
            {
                "opportunity_id": opportunities[title],
                "from_stage": "DISCOVERY",
                "to_stage": stage,
                "changed_at": at(day, -moved, 14),
            }
            for _, title, _, stage, _, _, _, _, moved in OPPORTUNITIES
            if stage != "DISCOVERY"
        ],
    )
    writer.add(
        "crm.opportunity_item",
        [
            {
                "opportunity_id": opportunities[title],
                "line_no": index,
                "item_code": code,
                "item_name": name,
                "qty": qty,
                "target_price": price,
            }
            for title, items in ITEMS.items()
            for index, (code, name, qty, price) in enumerate(items, start=1)
        ],
    )

    request = writer.add(
        "crm.quote_request",
        [
            {
                "request_no": _no("QR", day, -6),
                "opportunity_id": opportunities[QUOTE_REQUEST],
                "status": "OPEN",
                "requested_at": at(day, -6, 15),
                "note": "연간 4만 개 전제 단가로 견적 부탁드립니다.",
            }
        ],
        "request_no",
    )
    writer.add(
        "crm.quote_request_line",
        [
            {
                "quote_request_id": request[_no("QR", day, -6)],
                "line_no": index,
                "item_code": code,
                "item_name": name,
                "qty": qty,
                "target_price": price,
            }
            for index, (code, name, qty, price) in enumerate(
                ITEMS[QUOTE_REQUEST], start=1
            )
        ],
    )

    writer.add(
        "crm.activity",
        [
            {
                "kind": kind,
                "subject": subject,
                "note": note,
                "rep_id": reps[rep],
                "account_id": None if account is None else accounts[account],
                "opportunity_id": None if opp is None else opportunities[opp],
                "lead_id": None if lead is None else leads[lead_nos[lead]],
                "occurred_at": at(day, -since, 11),
            }
            for kind, subject, note, rep, account, opp, lead, since in ACTIVITIES
        ],
    )
    writer.add(
        "crm.task",
        [
            {
                "title": title,
                "due_on": calendar_date(day, due),
                "rep_id": reps[rep],
                "account_id": accounts[account],
                "status": "OPEN",
            }
            for title, due, rep, account in TASKS
        ],
    )
    writer.add(
        "crm.inquiry",
        [
            {
                "inquiry_no": _no("INQ", day, -since),
                "account_id": accounts[account],
                "kind": kind,
                "subject": subject,
                "content": content,
                "item_code": item,
                "lot_no": lot,
                "received_at": at(day, -since, 10),
                "status": status,
                "answer": ANSWER if status == "ANSWERED" else None,
                "answered_at": at(day, -since + 1, 16)
                if status == "ANSWERED"
                else None,
                # 넘긴 문의는 CRM에서 닫힌다 — 그 뒤는 QMS가 소유한다(Q4).
                "closed_at": at(day, -since + 1, 9)
                if status == "TRANSFERRED"
                else None,
            }
            for account, kind, subject, content, item, lot, status, since in INQUIRIES
        ],
        "inquiry_no",
    )
