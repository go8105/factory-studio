"""POP-1b: POP가 소비·제공하는 교차 조회 함수 (DSN-22 6장).

POP는 스캔할 때 MES·WMS에 "이 바코드가 무엇인가"를 묻고(`pop_context`), 확정한 입력을
`confirmed_entries`로 내준다. MES·WMS는 그것을 가져가 자기 규칙으로 반영하고, 결과는
`pop_results`로 되읽는다. 여기서 보는 것은 **계약**이다 — 꺼진 솔루션은 None,
어느 함수도 상대의 행을 바꾸지 않는다(FS-013 §6).
"""

from datetime import UTC, datetime, timedelta

import pytest
from fs.common.auth import AuthContext
from fs.mes import interface as mes
from fs.pop import interface as pop
from fs.wms import interface as wms
from sqlalchemy import text

# POP 시드는 쓰지 않는다 — 이 검사가 단말·작업자·호출을 직접 깔아 경계를 본다.
SEEDS = ("mes", "wms")
EMPTY_MODULES = ("pop",)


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


def _one(connection, context, sql: str):
    return connection.execute(text(sql), _scope(context)).scalar_one_or_none()


def _terminal(connection, context) -> int:
    """단말·작업자·세션을 하나씩 만든다. 1b에는 시드가 없어 검사가 직접 깐다."""
    scope = _scope(context)
    terminal = connection.execute(
        text(
            "INSERT INTO pop.terminal (workspace_id, generation_id, code, name, kind, "
            "mode, location_code) VALUES (:w, :g, 'T-01', '사출 키오스크', 'KIOSK', "
            "'PRODUCTION', 'INJ') RETURNING id"
        ),
        scope,
    ).scalar_one()
    operator = connection.execute(
        text(
            "INSERT INTO pop.operator (workspace_id, generation_id, code, name, role) "
            "VALUES (:w, :g, 'OP-01', '현장 가', 'PRODUCTION') RETURNING id"
        ),
        scope,
    ).scalar_one()
    return connection.execute(
        text(
            "INSERT INTO pop.session (workspace_id, generation_id, terminal_id, "
            "operator_id, started_at) VALUES (:w, :g, :t, :o, now()) RETURNING id"
        ),
        {**scope, "t": terminal, "o": operator},
    ).scalar_one()


def _wms_lot(connection, context, lot_no: str = "WL-0001") -> int:
    """창고 LOT을 하나 만든다. WMS 시드에는 `wms.lot` 행이 없어 검사가 직접 깐다."""
    scope = _scope(context)
    item = _one(
        connection,
        context,
        "SELECT id FROM wms.item WHERE workspace_id=:w AND generation_id=:g "
        "ORDER BY item_code LIMIT 1",
    )
    return connection.execute(
        text(
            "INSERT INTO wms.lot (workspace_id, generation_id, item_id, lot_no, origin, "
            "received_on, status) VALUES (:w, :g, :item, :lot, 'RECEIPT', "
            "DATE '2026-09-01', 'AVAILABLE') RETURNING id"
        ),
        {**scope, "item": item, "lot": lot_no},
    ).scalar_one()


def _entry(connection, context, session: int, **values) -> str:
    scope = _scope(context)
    body = {
        "entry_no": "PE-0001",
        "target_solution": "MES",
        "entry_kind": "COMPLETE",
        "confirmed_at": datetime(2026, 9, 24, 1, 0, tzinfo=UTC),
        **values,
    }
    connection.execute(
        text(
            "INSERT INTO pop.entry (workspace_id, generation_id, entry_no, session_id, "
            "operator_code, terminal_code, target_solution, entry_kind, confirmed_at, "
            "lot_no, good_qty, unit) VALUES (:w, :g, :entry_no, :session, 'OP-01', "
            "'T-01', :target_solution, :entry_kind, :confirmed_at, :lot_no, :good_qty, 'EA')"
        ),
        {
            **scope,
            "session": session,
            "lot_no": body.get("lot_no", "LT-0001"),
            "good_qty": body.get("good_qty", 100),
            **{
                k: body[k]
                for k in ("entry_no", "target_solution", "entry_kind", "confirmed_at")
            },
        },
    )
    return body["entry_no"]


# ---- 꺼진 솔루션 ----
def test_disabled_solutions_answer_none_not_empty(scoped):
    """꺼진 솔루션은 빈 목록이 아니라 None이다 — '없다'와 '못 본다'는 다르다."""
    engine, context = scoped
    with engine.begin() as c:
        for module in ("pop", "mes", "wms"):
            _disable(c, context, module)
    with engine.connect() as c:
        assert pop.confirmed_entries(c, context, "MES") is None
        assert pop.open_calls(c, context) is None
        assert mes.pop_context(c, context, "LT-0001") is None
        assert mes.pop_results(c, context, ["PE-0001"]) is None
        assert wms.pop_context(c, context, "A-01") is None
        assert wms.pop_results(c, context, ["PE-0001"]) is None


# ---- MES·WMS가 주는 pop_context ----
def test_mes_pop_context_tells_what_a_lot_barcode_is(scoped):
    engine, context = scoped
    with engine.connect() as c:
        lot = _one(
            c,
            context,
            "SELECT lot_no FROM mes.lot WHERE workspace_id=:w "
            "AND generation_id=:g ORDER BY lot_no LIMIT 1",
        )
        body = mes.pop_context(c, context, lot)
    assert body["found"] and body["kind"] == "LOT" and body["code"] == lot
    # 상태가 허락하는 동작만 준다. 완료 LOT은 더 만들 수 없고 담을 수만 있다.
    assert set(body["allowed"]) <= {
        "ARRIVE",
        "START",
        "ISSUE",
        "COMPLETE",
        "INSPECT",
        "DOWNTIME",
        "PACK",
    }


def test_unknown_barcode_is_not_found_rather_than_an_error(scoped):
    """모르는 바코드는 오류가 아니다 — 현장에 '이게 뭔지 모른다'고 답해야 한다."""
    engine, context = scoped
    with engine.connect() as c:
        body = mes.pop_context(c, context, "없는바코드")
        warehouse = wms.pop_context(c, context, "없는바코드")
    for answer in (body, warehouse):
        assert answer["found"] is False
        assert answer["kind"] is None and answer["allowed"] == []


def test_wms_pop_context_finds_a_location_and_a_lot(scoped):
    engine, context = scoped
    with engine.begin() as c:
        _wms_lot(c, context)
    with engine.connect() as c:
        location = _one(
            c,
            context,
            "SELECT code FROM wms.storage_location WHERE workspace_id=:w "
            "AND generation_id=:g AND is_active ORDER BY code LIMIT 1",
        )
        place = wms.pop_context(c, context, location)
        stock = wms.pop_context(c, context, "WL-0001")
    assert place["kind"] == "LOCATION" and "PUTAWAY" in place["allowed"]
    assert stock["kind"] == "LOT" and "PICK" in stock["allowed"]
    assert stock["warning"] is None


def test_a_held_lot_warns_but_can_still_be_counted(scoped):
    """보류는 상태가 아니라 따로 쌓이는 기록이다. 경고를 주되 실사는 막지 않는다."""
    engine, context = scoped
    with engine.begin() as c:
        lot_id = _wms_lot(c, context, "WL-0002")
        c.execute(
            text(
                "INSERT INTO wms.lot_hold (workspace_id, generation_id, lot_id, source, "
                "source_ref, held_at, reason) VALUES (:w, :g, :id, 'QMS', 'NCR-T1', "
                "now(), '검사 보류(합성)')"
            ),
            {**_scope(context), "id": lot_id},
        )
    with engine.connect() as c:
        body = wms.pop_context(c, context, "WL-0002")
    assert body["warning"] == "검사 보류(합성)"
    assert "COUNT" in body["allowed"]


# ---- POP가 주는 확정 입력 ----
def test_confirmed_entries_are_split_by_target_and_ordered_by_time(scoped):
    engine, context = scoped
    with engine.begin() as c:
        session = _terminal(c, context)
        _entry(c, context, session, entry_no="PE-0001", target_solution="MES")
        _entry(
            c,
            context,
            session,
            entry_no="PE-0002",
            target_solution="WMS",
            entry_kind="PICK",
            confirmed_at=datetime(2026, 9, 24, 2, 0, tzinfo=UTC),
        )
    with engine.connect() as c:
        for_mes = pop.confirmed_entries(c, context, "MES")
        for_wms = pop.confirmed_entries(c, context, "WMS")
    assert [e["entryNo"] for e in for_mes] == ["PE-0001"]
    assert [e["entryNo"] for e in for_wms] == ["PE-0002"]
    assert for_mes[0]["lotNo"] and for_mes[0]["lines"] == []


def test_since_gives_only_later_entries(scoped):
    """가져간 뒤로 생긴 것만 다시 받을 수 있어야 한다."""
    engine, context = scoped
    with engine.begin() as c:
        session = _terminal(c, context)
        _entry(c, context, session, entry_no="PE-0001")
        _entry(
            c,
            context,
            session,
            entry_no="PE-0002",
            confirmed_at=datetime(2026, 9, 24, 3, 0, tzinfo=UTC),
        )
    with engine.connect() as c:
        later = pop.confirmed_entries(
            c, context, "MES", datetime(2026, 9, 24, 2, 0, tzinfo=UTC)
        )
    assert [e["entryNo"] for e in later] == ["PE-0002"]


def test_a_cancel_entry_points_at_the_original_number(scoped):
    """취소는 지우는 것이 아니라 원 입력을 가리키는 새 입력이다."""
    engine, context = scoped
    with engine.begin() as c:
        session = _terminal(c, context)
        _entry(c, context, session, entry_no="PE-0001")
        original = _one(
            c,
            context,
            "SELECT id FROM pop.entry WHERE workspace_id=:w "
            "AND generation_id=:g AND entry_no='PE-0001'",
        )
        c.execute(
            text(
                "INSERT INTO pop.entry (workspace_id, generation_id, entry_no, "
                "session_id, operator_code, terminal_code, target_solution, entry_kind, "
                "confirmed_at, cancels_entry_id) VALUES (:w, :g, 'PE-0003', :s, 'OP-01', "
                "'T-01', 'MES', 'CANCEL', :at, :original)"
            ),
            {
                **_scope(context),
                "s": session,
                "at": datetime(2026, 9, 24, 4, 0, tzinfo=UTC),
                "original": original,
            },
        )
    with engine.connect() as c:
        entries = pop.confirmed_entries(c, context, "MES")
    cancel = next(e for e in entries if e["entryKind"] == "CANCEL")
    assert cancel["cancelsEntryNo"] == "PE-0001"
    # 원 입력도 그대로 남는다 — 가져가는 쪽이 순서대로 보고 되돌린다.
    assert [e["entryNo"] for e in entries] == ["PE-0001", "PE-0003"]


def test_entry_lines_come_with_their_entry(scoped):
    engine, context = scoped
    with engine.begin() as c:
        session = _terminal(c, context)
        _entry(c, context, session, entry_no="PE-0001")
        entry_id = _one(
            c,
            context,
            "SELECT id FROM pop.entry WHERE workspace_id=:w "
            "AND generation_id=:g AND entry_no='PE-0001'",
        )
        c.execute(
            text(
                "INSERT INTO pop.entry_line (workspace_id, generation_id, entry_id, "
                "line_no, line_kind, code, value) VALUES (:w, :g, :e, 1, 'DEFECT', "
                "'SCRATCH', 3)"
            ),
            {**_scope(context), "e": entry_id},
        )
    with engine.connect() as c:
        entries = pop.confirmed_entries(c, context, "MES")
    assert entries[0]["lines"] == [
        {
            "lineNo": 1,
            "lineKind": "DEFECT",
            "code": "SCRATCH",
            "value": "3.0000",
            "passValue": None,
        }
    ]


def test_an_unknown_target_solution_is_empty_not_everything(scoped):
    engine, context = scoped
    with engine.connect() as c:
        assert pop.confirmed_entries(c, context, "ERP") == []


# ---- 반영 결과 ----
def test_results_leave_out_what_was_not_imported_yet(scoped):
    """가져가지 않은 번호는 목록에 없다 — 거부와 구분된다."""
    engine, context = scoped
    with engine.begin() as c:
        c.execute(
            text(
                "INSERT INTO mes.pop_import (workspace_id, generation_id, "
                "pop_entry_ref, entry_kind, barcode_value, imported_at, result, "
                "reject_reason) VALUES (:w, :g, 'PE-0002', 'COMPLETE', 'LT-0001', "
                "now(), 'REJECTED', '작업지시가 발행되지 않았습니다.')"
            ),
            _scope(context),
        )
    with engine.connect() as c:
        results = mes.pop_results(c, context, ["PE-0001", "PE-0002"])
    assert "PE-0001" not in results
    assert results["PE-0002"]["result"] == "REJECTED"
    assert results["PE-0002"]["rejectReason"].startswith("작업지시")


def test_results_of_an_empty_ask_is_empty_not_everything(scoped):
    engine, context = scoped
    with engine.connect() as c:
        assert mes.pop_results(c, context, []) == {}
        assert wms.pop_results(c, context, []) == {}


def test_open_calls_leave_out_the_finished_ones(scoped):
    engine, context = scoped
    now = datetime(2026, 9, 24, 5, 0, tzinfo=UTC)
    with engine.begin() as c:
        _terminal(c, context)
        terminal_id = _one(
            c,
            context,
            "SELECT id FROM pop.terminal WHERE workspace_id=:w AND generation_id=:g "
            "ORDER BY id LIMIT 1",
        )
        operator_id = _one(
            c,
            context,
            "SELECT id FROM pop.operator WHERE workspace_id=:w AND generation_id=:g "
            "ORDER BY id LIMIT 1",
        )
        for no, kind, status, acked, done in (
            ("CL-0001", "MATERIAL", "OPEN", None, None),
            ("CL-0002", "QUALITY", "DONE", now, now + timedelta(minutes=5)),
        ):
            c.execute(
                text(
                    "INSERT INTO pop.call (workspace_id, generation_id, call_no, "
                    "terminal_id, operator_id, call_kind, raised_at, status, acked_at, "
                    "done_at) VALUES (:w, :g, :no, :t, :o, :kind, :at, :status, :acked, :done)"
                ),
                {
                    **_scope(context),
                    "no": no,
                    "t": terminal_id,
                    "o": operator_id,
                    "kind": kind,
                    "at": now,
                    "status": status,
                    "acked": acked,
                    "done": done,
                },
            )
    with engine.connect() as c:
        calls = pop.open_calls(c, context)
    assert [call["callNo"] for call in calls] == ["CL-0001"]
    assert calls[0]["terminalCode"] == "T-01" and calls[0]["operatorName"] == "현장 가"


def test_reading_pop_changes_nothing_in_mes_or_wms(scoped):
    """조회 함수는 읽기만 한다(FS-013 §6). 상대 표의 행 수가 그대로여야 한다."""
    engine, context = scoped
    counts = (
        "SELECT (SELECT count(*) FROM mes.lot WHERE workspace_id=:w AND generation_id=:g)"
        " + (SELECT count(*) FROM wms.lot WHERE workspace_id=:w AND generation_id=:g)"
        " + (SELECT count(*) FROM mes.pop_import WHERE workspace_id=:w AND generation_id=:g)"
    )
    with engine.connect() as c:
        before = _one(c, context, counts)
        lot = _one(
            c,
            context,
            "SELECT lot_no FROM mes.lot WHERE workspace_id=:w "
            "AND generation_id=:g ORDER BY lot_no LIMIT 1",
        )
        mes.pop_context(c, context, lot)
        wms.pop_context(c, context, lot)
        mes.pop_results(c, context, ["PE-0001"])
        pop.confirmed_entries(c, context, "MES")
        after = _one(c, context, counts)
    assert before == after
