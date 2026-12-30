"""CRM-1b: CRM이 소비·제공하는 교차 조회 함수 (DSN-25 §6).

CRM은 ERP 수주·매출·채권과 QMS 클레임·TMS 배송을 읽어 고객 360을 그리고, **거래처로 만들
고객사**와 **견적 요청**, **QMS로 넘긴 품질 문의**를 내준다. **CRM은 남의 스키마에 쓰지
않는다**(Q1·Q2) — ERP와 QMS가 "가져오기"로 자기 마스터를 만든다.

여기서 보는 것은 그 계약이다. 꺼진 솔루션은 None이고, 어느 함수도 상대의 행을 건드리지 않는다.
"""

from datetime import UTC, date, datetime

import pytest
from fs.common.auth import AuthContext
from fs.crm import interface as crm
from fs.erp import interface as erp
from fs.qms import interface as qms
from fs.tms import interface as tms
from sqlalchemy import text

# CRM 시드는 1f에 생긴다. 받는 쪽 셋은 시드가 필요하다(거래처·수주·매출·클레임·배송).
# CRM은 **빈 채로 열어 둔다** — 복사 표시가 없으면 module_available이 '꺼짐'으로 본다(W0-1).
SEEDS = ("erp", "qms", "tms")
EMPTY_MODULES = ("crm",)

MONTH = "2026-12"
CLOSE_ON = date(2026, 12, 20)
REQUESTED = datetime(2026, 12, 10, 3, 0, tzinfo=UTC)
LATER = datetime(2026, 12, 20, 3, 0, tzinfo=UTC)


@pytest.fixture
def scoped(guest_space):
    _, created, engine = guest_space
    context = AuthContext(
        actor_kind="GUEST",
        actor_key="test",
        workspace_id=created["workspaceId"],
        generation_id=created["generationId"],
        user_id=None,
        roles=("GUEST",),
        token=None,
    )
    return engine, context


def _scope(context):
    return {"w": context.workspace_id, "g": context.generation_id}


def _disable(connection, context, module: str) -> None:
    connection.execute(
        text(
            "UPDATE core.workspace_module SET enabled=false "
            "WHERE workspace_id=:w AND module_key=:m"
        ),
        {"w": context.workspace_id, "m": module},
    )


def _insert(connection, context, table: str, **values) -> int:
    columns = ", ".join(["workspace_id", "generation_id", *values])
    binds = ", ".join([":w", ":g", *(f":{k}" for k in values)])
    return connection.execute(
        text(f"INSERT INTO {table} ({columns}) VALUES ({binds}) RETURNING id"),
        {**_scope(context), **values},
    ).scalar_one()


def _account(connection, context, code, name, erp_partner_code=None) -> int:
    return _insert(
        connection,
        context,
        "crm.account",
        code=code,
        name=name,
        industry="전자부품",
        business_no="000-00-00000",
        address="합성시 가로 1",
        erp_partner_code=erp_partner_code,
        is_active=True,
    )


def _rep(connection, context, code="R-001", hr_employee_code="E-001") -> int:
    return _insert(
        connection,
        context,
        "crm.sales_rep",
        code=code,
        name="영업 가",
        hr_employee_code=hr_employee_code,
        is_active=True,
    )


def _opportunity(
    connection, context, no, account_id, rep_id, stage="QUOTE", amount="1000000"
):
    """기회는 담당자가 반드시 있다(rep_id NOT NULL) — 주인 없는 기회를 만들지 않는다."""
    return _insert(
        connection,
        context,
        "crm.opportunity",
        opp_no=no,
        account_id=account_id,
        title=f"{no} 기회",
        rep_id=rep_id,
        stage=stage,
        probability=60,
        amount=amount,
        currency="KRW",
        expected_close_on=CLOSE_ON,
    )


def test_a_off_modules_answer_none_not_empty(scoped):
    """꺼진 솔루션은 빈 목록이 아니라 None이다 — '없다'와 '모른다'는 다른 말이다."""
    engine, context = scoped
    with engine.begin() as connection:
        _disable(connection, context, "crm")
        assert crm.enabled(connection, context) is False
        assert crm.accounts(connection, context) is None
        assert crm.quote_requests(connection, context) is None
        assert crm.quality_inquiries(connection, context) is None
        assert crm.pipeline_summary(connection, context, MONTH) is None
        assert crm.pending_tasks(connection, context, "E-001") is None
        assert crm.lookup(connection, context, "OPP-1") is None
    with engine.begin() as connection:
        _disable(connection, context, "erp")
        assert erp.crm_imports(connection, context) is None
        assert erp.sales_orders_for_crm(connection, context) is None
        assert erp.partner_summary(connection, context, ["C-001"]) is None


def test_b_accounts_hold_back_the_ones_erp_already_has(scoped):
    """이미 거래처가 있는 고객사는 내주지 않는다 — 또 만들지 않게."""
    engine, context = scoped
    with engine.begin() as connection:
        fresh = _account(connection, context, "A-NEW", "신규 고객사")
        _insert(
            connection,
            context,
            "crm.contact",
            account_id=fresh,
            name="담당 가",
            title="구매팀장",
            phone="02-000-0001",
            is_primary=True,
        )
        _account(connection, context, "A-OLD", "기존 고객사", erp_partner_code="C-001")

        ready = crm.accounts(connection, context)
        assert [a["code"] for a in ready] == ["A-NEW"]
        assert ready[0]["contactName"] == "담당 가"
        assert ready[0]["erpPartnerCode"] is None

        every = crm.accounts(connection, context, ready_for_erp=False)
        assert [a["code"] for a in every] == ["A-NEW", "A-OLD"]
        assert every[1]["erpPartnerCode"] == "C-001"


def test_c_quote_requests_carry_a_frozen_item_snapshot(scoped):
    """견적 요청은 그때의 품목 스냅샷을 들고 나간다. 취소한 요청은 빠진다."""
    engine, context = scoped
    with engine.begin() as connection:
        rep = _rep(connection, context)
        account = _account(connection, context, "A-001", "고객사 가", "C-001")
        opportunity = _opportunity(connection, context, "OPP-001", account, rep)
        request = _insert(
            connection,
            context,
            "crm.quote_request",
            request_no="QR-001",
            opportunity_id=opportunity,
            requested_at=REQUESTED,
            note="납기 4주 희망",
            status="OPEN",
        )
        _insert(
            connection,
            context,
            "crm.quote_request_line",
            quote_request_id=request,
            line_no=1,
            item_code="FG-C100",
            item_name="커넥터 C100",
            qty="1000",
            target_price="800",
        )
        cancelled_opp = _opportunity(connection, context, "OPP-002", account, rep)
        _insert(
            connection,
            context,
            "crm.quote_request",
            request_no="QR-002",
            opportunity_id=cancelled_opp,
            requested_at=REQUESTED,
            status="CANCELLED",
            cancelled_at=LATER,
        )

        rows = crm.quote_requests(connection, context)
        assert [r["requestNo"] for r in rows] == ["QR-001"]
        assert rows[0]["accountCode"] == "A-001"
        assert rows[0]["erpPartnerCode"] == "C-001"
        assert rows[0]["lines"] == [
            {
                "lineNo": 1,
                "itemCode": "FG-C100",
                "itemName": "커넥터 C100",
                "qty": "1000.000",
                "targetPrice": "800.0000",
            }
        ]
        # since는 그 시각 **뒤에** 생긴 것만 — 같은 시각은 빠진다.
        assert crm.quote_requests(connection, context, REQUESTED) == []


def test_d_only_transferred_quality_inquiries_leave_crm(scoped):
    """사람이 전환을 누른 품질 문의만 QMS로 나간다. 답변·종결은 CRM이 들고 있는다."""
    engine, context = scoped
    with engine.begin() as connection:
        account = _account(connection, context, "A-001", "고객사 가", "C-001")
        _insert(
            connection,
            context,
            "crm.inquiry",
            inquiry_no="INQ-001",
            account_id=account,
            kind="QUALITY",
            subject="치수 불량",
            content="핀 간격이 규격을 벗어납니다.",
            item_code="FG-C100",
            lot_no="LT-0001",
            received_at=REQUESTED,
            status="TRANSFERRED",
            closed_at=LATER,
        )
        _insert(
            connection,
            context,
            "crm.inquiry",
            inquiry_no="INQ-002",
            account_id=account,
            kind="DELIVERY",
            subject="납기 문의",
            content="언제 나가나요?",
            received_at=REQUESTED,
            status="OPEN",
        )

        rows = crm.quality_inquiries(connection, context)
        assert [r["inquiryNo"] for r in rows] == ["INQ-001"]
        assert rows[0]["lotNo"] == "LT-0001"
        assert rows[0]["erpPartnerCode"] == "C-001"
        # 클레임은 QMS가 소유한다 — CRM은 읽기만 하고, 이 계약은 반대 방향이다.
        assert qms.claims(connection, context, "C-001") is not None


def test_e_pipeline_counts_open_stages_and_weights_by_probability(scoped):
    """파이프라인은 열린 단계만 세고, 예측은 Σ(금액 × 확률)이다(Q3). 수주는 따로 센다."""
    engine, context = scoped
    with engine.begin() as connection:
        rep = _rep(connection, context)
        account = _account(connection, context, "A-001", "고객사 가")
        _opportunity(connection, context, "OPP-001", account, rep, "QUOTE", "1000000")
        _opportunity(
            connection, context, "OPP-002", account, rep, "PROPOSAL", "2000000"
        )
        _insert(
            connection,
            context,
            "crm.opportunity",
            opp_no="OPP-003",
            account_id=account,
            title="수주한 기회",
            rep_id=rep,
            stage="WON",
            probability=100,
            amount="500000",
            currency="KRW",
            expected_close_on=CLOSE_ON,
            erp_order_no="SO-0001",
            closed_at=LATER,
        )

        found = crm.pipeline_summary(connection, context, MONTH)
        assert found["openCount"] == 2
        assert found["openAmount"] == "3000000.00"
        # 1,000,000×60% + 2,000,000×60% = 1,800,000
        assert found["weightedAmount"] == "1800000"
        assert found["wonCount"] == 1 and found["wonAmount"] == "500000.00"
        assert found["byStage"]["QUOTE"]["count"] == 1
        # 다른 달은 비어 있다 — 예상 마감월 기준이다.
        assert crm.pipeline_summary(connection, context, "2026-11")["openCount"] == 0


def test_f_erp_tells_crm_what_it_already_took(scoped):
    """ERP가 가져간 것을 되물어 본다 — CRM은 누가 가져갔는지 적어 두지 않는다."""
    engine, context = scoped
    with engine.begin() as connection:
        partner = connection.execute(
            text(
                "SELECT id, partner_code FROM erp.partner "
                "WHERE workspace_id=:w AND generation_id=:g AND partner_kind IN "
                "('CUSTOMER','BOTH') ORDER BY id LIMIT 1"
            ),
            _scope(context),
        ).one()
        connection.execute(
            text(
                "UPDATE erp.partner SET crm_account_code='A-001' "
                "WHERE workspace_id=:w AND generation_id=:g AND id=:id"
            ),
            {**_scope(context), "id": partner.id},
        )
        quote = connection.execute(
            text(
                "SELECT id, quote_no FROM erp.quotation "
                "WHERE workspace_id=:w AND generation_id=:g AND revision_no=1 "
                "ORDER BY id LIMIT 1"
            ),
            _scope(context),
        ).one()
        connection.execute(
            text(
                "UPDATE erp.quotation SET crm_quote_request_no='QR-001' "
                "WHERE workspace_id=:w AND generation_id=:g AND id=:id"
            ),
            {**_scope(context), "id": quote.id},
        )

        taken = erp.crm_imports(connection, context)
        by_kind = {r["kind"]: r for r in taken}
        assert by_kind["ACCOUNT"]["ref"] == "A-001"
        assert by_kind["ACCOUNT"]["localCode"] == partner.partner_code
        assert by_kind["QUOTE_REQUEST"]["ref"] == "QR-001"
        assert by_kind["QUOTE_REQUEST"]["localCode"] == quote.quote_no


def test_g_sales_orders_and_partner_summary_feed_customer_360(scoped):
    """수주는 '수주 확인' 제안의 근거이고, 거래 요약은 고객 360과 등급의 근거다."""
    engine, context = scoped
    with engine.begin() as connection:
        orders = erp.sales_orders_for_crm(connection, context)
        assert orders, "시드에 수주가 있어야 한다"
        assert set(orders[0]) >= {
            "orderNo",
            "partnerCode",
            "orderedOn",
            "amount",
            "status",
            "crmQuoteRequestNo",
        }
        codes = sorted({o["partnerCode"] for o in orders})

        summary = erp.partner_summary(connection, context, codes)
        assert set(summary) <= set(codes)
        first = summary[codes[0]]
        assert first["orderCount"] >= 1 and first["lastOrderedOn"]
        # 거래가 없는 거래처는 **키가 없다** — 0원과 구분한다.
        assert erp.partner_summary(connection, context, ["NO-SUCH"]) == {}
        assert erp.partner_summary(connection, context, []) == {}
        # TMS 배송은 고객 360이 읽는다(계약이 이미 있다).
        assert tms.deliveries(connection, context) is not None


def test_h_pending_tasks_and_lookup_answer_eip(scoped):
    """EIP가 읽는 둘 — 사람별 남은 할 일과 번호 하나로 찾기(DSN-28)."""
    engine, context = scoped
    with engine.begin() as connection:
        rep = _rep(connection, context)
        account = _account(connection, context, "A-001", "고객사 가")
        opportunity = _opportunity(connection, context, "OPP-001", account, rep)
        # 사람은 있는데 할 일이 없으면 빈 목록이다 — None이 아니다.
        assert crm.pending_tasks(connection, context, "E-001") == []
        _insert(
            connection,
            context,
            "crm.task",
            title="견적 회신",
            due_on=CLOSE_ON,
            rep_id=rep,
            account_id=account,
            opportunity_id=opportunity,
            status="OPEN",
        )
        tasks = crm.pending_tasks(connection, context, "E-001")
        assert tasks[0]["kind"] == "TASK" and tasks[0]["count"] == 1
        assert crm.pending_tasks(connection, context, "E-999") == []

        assert crm.lookup(connection, context, "OPP-001")["kind"] == "opportunity"
        assert crm.lookup(connection, context, "A-001")["caption"] == "고객사 가"
        assert crm.lookup(connection, context, "없는번호") is None
