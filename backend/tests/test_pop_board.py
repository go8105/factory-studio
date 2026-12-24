"""POP-1f: 호출·내 입력·내 작업·일보·현황판 — DSN-22 F32~F35·F42~F44 (T-02·T-16~T-19·T-21·T-22).

여기서 보는 것은 **쌓인 입력을 현장이 다시 쓰는 길**이다: 사람을 부르고(한 단말·한 종류에
하나), 잘못 넣은 것을 취소하고(지우지 않고 취소 입력을 더한다), 지금 할 일을 보고(목표는
MES·WMS에서 오고 실적은 POP에서 온다), 하루를 되돌아본다.
"""

from uuid import uuid4

from test_pop_entries import _call, _lot, _scan, standing, station
from test_wms_pop_import import (
    _confirm,
    _import,
    _line,
    _notice,
    floor,
    receiving_env,
)
from test_wms_pop_import import _scan as _wscan

# POP 시드(단말·작업자·호출)는 쓰지 않는다 — 이 검사가 같은 코드를 직접 깐다.
# SEEDS에서 빼야 복사되지 않고, EMPTY_MODULES로 표시해야 지연 복사도 막는다.
SEEDS = ("mes", "wms")
EMPTY_MODULES = ("pop",)

BASE = "/api/v1/pop"

__all__ = ["floor", "receiving_env", "standing", "station"]


def _get(client, path):
    answer = client.get(f"{BASE}{path}")
    assert answer.status_code == 200, answer.text
    return answer.json()["data"]


def _arrive(client, created):
    """현장 입력 한 건. 취소·일보가 되돌아볼 대상이다."""
    ready = _lot(client, "ready")
    answer = _call(
        client,
        created,
        "POST",
        "/entries",
        {"terminalCode": "T-INJ1", "entryKind": "ARRIVE", "lotNo": ready},
    )
    assert answer.status_code == 201, answer.text
    return answer.json()["data"]


def test_a_a_call_is_raised_once_and_walked_to_done(standing):
    """재촉은 새 호출이 아니다. 단말·종류당 진행 중인 호출은 하나다."""
    client, created = standing
    body = {"terminalCode": "T-INJ1", "callKind": "MATERIAL", "note": "수지 떨어짐"}
    first = _call(client, created, "POST", "/calls", body)
    assert first.status_code == 201, first.text
    call_no = first.json()["data"]["callNo"]
    assert call_no.startswith("CL-")

    again = _call(client, created, "POST", "/calls", body)
    assert again.status_code == 409
    assert "이미 올려 두었습니다" in again.json()["error"]["message"]

    early = _call(client, created, "POST", f"/calls/{call_no}/done")
    assert early.status_code == 400
    assert "먼저 받으세요" in early.json()["error"]["details"]["fields"]["callNo"]

    ack = _call(
        client, created, "POST", f"/calls/{call_no}/ack", {"responderName": "자재 반장"}
    )
    assert ack.status_code == 200, ack.text
    assert ack.json()["data"]["responderName"] == "자재 반장"

    done = _call(client, created, "POST", f"/calls/{call_no}/done")
    assert done.json()["data"]["status"] == "DONE"
    # 끝난 뒤에는 같은 종류를 다시 부를 수 있다.
    assert _call(client, created, "POST", "/calls", body).status_code == 201


def test_b_calls_are_listed_for_the_board(standing):
    client, created = standing
    _call(
        client,
        created,
        "POST",
        "/calls",
        {"terminalCode": "T-INJ1", "callKind": "QUALITY"},
    )
    rows = _get(client, "/calls?terminal=T-INJ1&status=OPEN")
    assert [(r["callKind"], r["status"], r["locationCode"]) for r in rows] == [
        ("QUALITY", "OPEN", "INJ")
    ]


def test_c_cancel_adds_an_entry_and_never_deletes(standing):
    """취소는 지우는 것이 아니다 — 원 입력은 남고 취소 입력이 그것을 가리킨다."""
    client, created = standing
    entry = _arrive(client, created)
    answer = _call(
        client,
        created,
        "POST",
        "/entries/cancel",
        {"terminalCode": "T-INJ1", "entryNo": entry["entryNo"], "note": "잘못 찍음"},
    )
    assert answer.status_code == 201, answer.text
    cancel = answer.json()["data"]
    assert cancel["entryKind"] == "CANCEL"
    assert cancel["cancelsEntryNo"] == entry["entryNo"]

    rows = _get(client, "/entries?terminal=T-INJ1&limit=10")
    original = next(r for r in rows if r["entryNo"] == entry["entryNo"])
    assert original["cancelledByEntryNo"] == cancel["entryNo"]

    twice = _call(
        client,
        created,
        "POST",
        "/entries/cancel",
        {"terminalCode": "T-INJ1", "entryNo": entry["entryNo"]},
    )
    assert twice.status_code == 409
    assert twice.json()["error"]["details"]["reason"] == "ALREADY_CANCELLED"


def test_d_a_resubmit_points_at_the_entry_it_replaces(standing):
    """거부된 입력을 고쳐 다시 내면 원 입력을 가리킨다 — 원 입력은 그대로 남는다."""
    client, created = standing
    first = _arrive(client, created)
    answer = _call(
        client,
        created,
        "POST",
        "/entries",
        {
            "terminalCode": "T-INJ1",
            "entryKind": "ARRIVE",
            "lotNo": first["lotNo"],
            "resubmitOfEntryNo": first["entryNo"],
        },
    )
    assert answer.status_code == 201, answer.text
    assert answer.json()["data"]["resubmitOfEntryNo"] == first["entryNo"]

    missing = _call(
        client,
        created,
        "POST",
        "/entries",
        {
            "terminalCode": "T-INJ1",
            "entryKind": "ARRIVE",
            "lotNo": first["lotNo"],
            "resubmitOfEntryNo": "PE-19700101-0001",
        },
    )
    assert missing.status_code == 404


def test_e_my_tasks_shows_only_this_process(standing):
    """내 작업 목록은 **이 공정의 다음 단계**만 준다. 앞 단계가 남은 LOT은 띄우지 않는다."""
    client, _ = standing
    body = _get(client, "/tasks?terminal=T-INJ1")
    assert (body["mode"], body["locationCode"], body["solutionOff"]) == (
        "PRODUCTION",
        "INJ",
        False,
    )
    assert body["tasks"], "시드에 사출 공정 발행 지시가 있어야 한다"
    assert {t["processCode"] for t in body["tasks"]} == {"INJ"}
    assert all(t["state"] in ("WAITING", "RUNNING") for t in body["tasks"])


def test_f_my_tasks_in_a_warehouse_shows_the_open_orders(floor):
    """창고 단말은 **자기 구역에서 기다리는 지시**를 본다. 검수가 낸 적치가 그 자리에 뜬다."""
    env = floor
    notice = _notice(env, [_line(env, item="RM-PBT", qty="100")])
    _wscan(env, "RM-PBT", ["RECEIVE"])
    _confirm(env, "RECEIVE", itemCode="RM-PBT", docNo=notice["noticeNo"], qty="100")
    assert _import(env)["applied"] == 1

    body = _get(env[0], "/tasks?terminal=T-WH1")
    assert body["mode"] == "WAREHOUSE" and body["solutionOff"] is False
    putaway = [t for t in body["tasks"] if t["entryKind"] == "PUTAWAY"]
    assert [(t["itemCode"], t["qty"]) for t in putaway] == [("RM-PBT", "100.000")]


def test_g_the_daily_report_counts_what_is_still_waiting(standing):
    """일보는 건수만 세지 않는다 — 찍었다고 MES에 들어간 것은 아니다."""
    client, created = standing
    _arrive(client, created)
    body = _get(client, "/daily-report?terminal=T-INJ1")
    row = next(r for r in body["rows"] if r["entryKind"] == "ARRIVE")
    assert (row["operatorCode"], row["entries"]) == ("OP-1001", 1)
    assert (row["applied"], row["rejected"], row["pending"]) == (0, 0, 1)


def test_h_the_line_board_shows_the_target_and_the_open_calls(standing):
    """현황판 한 줄 = 공정 하나. 목표는 MES에서, 호출은 POP에서 온다."""
    client, created = standing
    _call(
        client,
        created,
        "POST",
        "/calls",
        {"terminalCode": "T-INJ1", "callKind": "MAINTENANCE"},
    )
    _arrive(client, created)
    body = _get(client, "/board")
    line = next(one for one in body["lines"] if one["locationCode"] == "INJ")
    assert line["calls"] == 1
    assert line["planQty"] is not None and line["lots"] >= 1
    # 아직 아무것도 가져가지 않았으니 실적은 0이다.
    assert line["goodQty"] == "0.000"


def test_i_the_scan_ledger_keeps_the_refusals(standing):
    """스캔 원장의 본문은 거부다(F41). 왜 못 했는지가 현장의 질문이다."""
    client, created = standing
    _scan(client, created, "NOPE-1", ["ARRIVE"])
    _scan(client, created, _lot(client, "ready"), ["ARRIVE"])
    answer = client.get(f"{BASE}/scans?terminal=T-INJ1&result=REJECT")
    assert answer.status_code == 200, answer.text
    body = answer.json()
    assert body["page"]["total"] == 1
    row = body["data"][0]
    assert (row["barcodeValue"], row["targetKind"]) == ("NOPE-1", "UNKNOWN")
    assert row["operatorName"] == "현장 가"
    assert row["message"] == "등록되지 않은 바코드입니다."
    assert client.get(f"{BASE}/scans?terminal=T-INJ1").json()["page"]["total"] == 2


def test_j_a_call_needs_someone_standing(station):
    """호출도 입력이다 — 누가 불렀는지 모르는 기록은 남기지 않는다."""
    client, created = station
    answer = _call(
        client,
        created,
        "POST",
        "/calls",
        {"terminalCode": "T-INJ1", "callKind": "SUPERVISOR"},
    )
    assert answer.status_code == 409
    assert answer.json()["error"]["details"]["reason"] == "NO_SESSION"


def test_k_unknown_entry_cannot_be_cancelled(standing):
    client, created = standing
    answer = _call(
        client,
        created,
        "POST",
        "/entries/cancel",
        {"terminalCode": "T-INJ1", "entryNo": f"PE-{uuid4().hex[:8].upper()}"},
    )
    assert answer.status_code == 404
