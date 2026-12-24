"""POP-1c: 단말·작업자 기준정보(T-20)와 단말 세션(T-01) — DSN-22 F01·F02.

현장은 로그인 화면이 아니라 **작업자 바코드**로 단말을 연다. 여기서 보는 것은 그 규칙이다:
단말 하나에 열린 세션은 하나, 다른 사람이 찍으면 교대, 역할이 맞지 않으면 거부.
"""

from uuid import uuid4

import pytest

# POP 시드(단말·작업자·호출)는 쓰지 않는다 — 이 검사가 같은 코드를 직접 깐다.
# SEEDS에서 빼야 복사되지 않고, EMPTY_MODULES로 표시해야 지연 복사도 막는다.
SEEDS = ("mes", "wms")
EMPTY_MODULES = ("pop",)

BASE = "/api/v1/pop"


def _headers(data):
    return {"X-CSRF-Token": data["csrfToken"], "Idempotency-Key": uuid4().hex}


def _call(client, data, method, path, body=None):
    return client.request(method, f"{BASE}{path}", json=body, headers=_headers(data))


def _get(client, path):
    return client.get(f"{BASE}{path}").json()["data"]


@pytest.fixture
def pop(guest_space):
    client, created = guest_space[0], guest_space[1]
    made = _call(
        client,
        created,
        "POST",
        "/terminals",
        {
            "code": "T-INJ1",
            "name": "사출 키오스크",
            "kind": "KIOSK",
            "mode": "PRODUCTION",
            "locationCode": "INJ",
        },
    )
    assert made.status_code == 201, made.text
    for code, name, role in (
        ("OP-1001", "현장 가", "PRODUCTION"),
        ("OP-1002", "현장 나", "PRODUCTION"),
        ("OP-2001", "창고 다", "WAREHOUSE"),
    ):
        answer = _call(
            client,
            created,
            "POST",
            "/operators",
            {"code": code, "name": name, "role": role},
        )
        assert answer.status_code == 201, answer.text
    return client, created


def _start(client, created, operator="OP-1001", terminal="T-INJ1"):
    return _call(
        client,
        created,
        "POST",
        "/sessions",
        {"terminalCode": terminal, "operatorCode": operator},
    )


# ---- T-20 단말·작업자 ----
def test_a_terminal_code_must_look_like_a_barcode(pop):
    client, created = pop
    bad = _call(
        client,
        created,
        "POST",
        "/terminals",
        {"code": "소문자", "name": "x", "locationCode": "INJ"},
    )
    # 본문 검사 실패는 400으로 바꿔 돌려준다(fs.common.errors) — 칸 이름을 함께 준다.
    assert bad.status_code == 400
    assert "body.code" in bad.json()["error"]["details"]["fields"]


def test_the_same_terminal_code_cannot_be_registered_twice(pop):
    client, created = pop
    again = _call(
        client,
        created,
        "POST",
        "/terminals",
        {"code": "T-INJ1", "name": "또 하나", "locationCode": "INJ"},
    )
    assert again.status_code == 400
    assert "code" in again.json()["error"]["details"]["fields"]


def test_a_terminal_with_a_session_cannot_be_deleted(pop):
    client, created = pop
    assert _start(client, created).status_code == 201
    row = next(t for t in _get(client, "/terminals") if t["code"] == "T-INJ1")
    blocked = _call(client, created, "DELETE", f"/terminals/{row['id']}")
    assert blocked.status_code == 409
    assert blocked.json()["error"]["details"]["reason"] == "REFERENCED_BY_OTHERS"


def test_operators_can_be_filtered_by_role(pop):
    client, _ = pop
    warehouse = _get(client, "/operators?role=WAREHOUSE")
    assert [o["code"] for o in warehouse] == ["OP-2001"]


# ---- T-01 시작·교대·종료 ----
def test_no_session_is_null_not_an_error(pop):
    """아무도 서 있지 않은 단말은 오류가 아니다 — 화면은 바코드를 찍으라고 말한다."""
    client, _ = pop
    assert _get(client, "/sessions/current?terminal=T-INJ1") is None


def test_an_unknown_terminal_is_not_found(pop):
    client, _ = pop
    assert client.get(f"{BASE}/sessions/current?terminal=T-NONE").status_code == 404


def test_scanning_a_worker_badge_opens_the_terminal(pop):
    client, created = pop
    made = _start(client, created)
    assert made.status_code == 201, made.text
    body = made.json()["data"]
    assert body["operatorCode"] == "OP-1001" and body["terminalCode"] == "T-INJ1"
    assert body["handover"] is False and body["endedAt"] is None
    assert (
        _get(client, "/sessions/current?terminal=T-INJ1")["operatorCode"] == "OP-1001"
    )


def test_another_badge_hands_over_and_leaves_one_open_session(pop):
    """교대는 한 트랜잭션이다 — 아무도 서 있지 않은 순간이 생기면 안 된다."""
    client, created = pop
    _start(client, created, "OP-1001")
    second = _start(client, created, "OP-1002")
    assert second.status_code == 201
    assert second.json()["data"]["handover"] is True
    assert (
        _get(client, "/sessions/current?terminal=T-INJ1")["operatorCode"] == "OP-1002"
    )


def test_a_warehouse_worker_cannot_stand_at_a_production_terminal(pop):
    client, created = pop
    blocked = _start(client, created, "OP-2001")
    assert blocked.status_code == 400
    assert "생산" in blocked.json()["error"]["details"]["fields"]["operatorCode"]


def test_a_worker_who_is_switched_off_is_refused(pop):
    client, created = pop
    row = next(o for o in _get(client, "/operators") if o["code"] == "OP-1002")
    assert (
        _call(
            client, created, "PATCH", f"/operators/{row['id']}", {"isActive": False}
        ).status_code
        == 200
    )
    blocked = _start(client, created, "OP-1002")
    assert blocked.status_code == 400
    assert "operatorCode" in blocked.json()["error"]["details"]["fields"]


def test_an_unknown_badge_is_refused_with_the_field_named(pop):
    client, created = pop
    blocked = _start(client, created, "OP-9999")
    assert blocked.status_code == 400
    assert "operatorCode" in blocked.json()["error"]["details"]["fields"]


def test_ending_twice_says_there_was_nothing_to_end(pop):
    client, created = pop
    _start(client, created)
    assert (
        _call(
            client, created, "POST", "/sessions/end", {"terminalCode": "T-INJ1"}
        ).status_code
        == 200
    )
    assert _get(client, "/sessions/current?terminal=T-INJ1") is None
    again = _call(client, created, "POST", "/sessions/end", {"terminalCode": "T-INJ1"})
    assert again.status_code == 404
