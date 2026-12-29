"""PLM-1f: 개발 프로젝트·게이트 (DSN-24 F31·F32·Q5, 화면 PD-08).

게이트 넷은 프로젝트와 함께 생긴다. 통과는 **앞 게이트 통과 + 필수 산출물 완료** 둘을 함께
본다. 불합격은 사유를 요구하고 다시 열 수 있다 — 통과는 되돌리지 않는다.
"""

from uuid import uuid4

import pytest

# PLM 시드는 1g에 생긴다.
SEEDS = ()
# PLM 시드는 1g에 생겼다. 이 검사는 빈 대장에서 시작한다.
EMPTY_MODULES = ("plm",)

BASE = "/api/v1/plm"


@pytest.fixture
def space(guest_space):
    return guest_space[0], guest_space[1]


def _headers(created):
    return {"X-CSRF-Token": created["csrfToken"], "Idempotency-Key": uuid4().hex}


def _post(client, created, path, body=None):
    return client.post(f"{BASE}{path}", json=body, headers=_headers(created))


def _made(client, created, path, body=None):
    answer = _post(client, created, path, body)
    assert answer.status_code == 201, answer.text
    return answer.json()["data"]


def _patch(client, created, path, body):
    return client.patch(f"{BASE}{path}", json=body, headers=_headers(created))


@pytest.fixture
def project(space):
    client, created = space
    made = _made(
        client,
        created,
        "/projects",
        {
            "name": "커넥터 신제품",
            "ownerName": "설계 가",
            "startOn": "2026-01-05",
            "targetOn": "2026-05-05",
        },
    )
    return client, created, made


def test_a_gates_come_with_the_project(project):
    """게이트 넷이 함께 생긴다 — 사람이 단계를 적지 않는다. 계획일은 일정 사이에 놓인다."""
    _, _, made = project
    assert made["projectNo"].startswith("PRJ-")
    kinds = [gate["gateKind"] for gate in made["gates"]]
    assert kinds == ["PLAN", "DESIGN", "PROTO", "MASS"]
    assert [gate["status"] for gate in made["gates"]] == ["OPEN"] * 4
    planned = [gate["plannedOn"] for gate in made["gates"]]
    assert planned == sorted(planned)
    assert made["startOn"] < planned[0] and planned[-1] == made["targetOn"]
    assert made["passedCount"] == 0 and made["currentGate"] == "PLAN"


def test_b_target_date_cannot_precede_the_start(space):
    client, created = space
    answer = _post(
        client,
        created,
        "/projects",
        {
            "name": "거꾸로",
            "ownerName": "설계 가",
            "startOn": "2026-05-05",
            "targetOn": "2026-01-05",
        },
    )
    assert answer.status_code == 400
    assert "targetOn" in answer.json()["error"]["details"]["fields"]


def test_c_gates_pass_in_order(project):
    """앞 게이트를 건너뛰고 통과시키지 못한다."""
    client, created, made = project
    design = made["gates"][1]["id"]
    answer = _post(client, created, f"/gates/{design}/move", {"to": "PASSED"})
    assert answer.status_code == 409
    assert answer.json()["error"]["details"]["reason"] == "GATE_OUT_OF_ORDER"


def test_d_required_deliverables_block_the_gate(project):
    """필수 산출물이 남으면 통과하지 못한다. 완료하면 통과한다."""
    client, created, made = project
    plan = made["gates"][0]["id"]
    after = _made(
        client,
        created,
        f"/gates/{plan}/deliverables",
        {"name": "개발 기획서"},
    )
    item = after["gates"][0]["deliverables"][0]
    assert item["seq"] == 1 and item["isRequired"] is True

    blocked = _post(client, created, f"/gates/{plan}/move", {"to": "PASSED"})
    assert blocked.status_code == 409
    assert blocked.json()["error"]["details"]["reason"] == "DELIVERABLE_PENDING"

    done = _patch(client, created, f"/deliverables/{item['id']}", {"done": True})
    assert done.status_code == 200, done.text
    assert done.json()["data"]["gates"][0]["deliverables"][0]["doneAt"]

    passed = _post(client, created, f"/gates/{plan}/move", {"to": "PASSED"})
    assert passed.status_code == 200, passed.text
    body = passed.json()["data"]
    assert body["gates"][0]["status"] == "PASSED"
    assert body["passedCount"] == 1 and body["currentGate"] == "DESIGN"


def test_e_failing_needs_a_reason_and_can_be_reopened(project):
    """불합격은 사유가 필요하다. 다시 열어 재판정한다 — 그동안 산출물은 잠긴다."""
    client, created, made = project
    plan = made["gates"][0]["id"]
    assert (
        _post(client, created, f"/gates/{plan}/move", {"to": "FAILED"}).status_code
        == 400
    )

    failed = _post(
        client, created, f"/gates/{plan}/move", {"to": "FAILED", "note": "자료 부족"}
    )
    assert failed.status_code == 200, failed.text
    gate = failed.json()["data"]["gates"][0]
    assert (
        gate["status"] == "FAILED" and gate["decidedAt"] and gate["note"] == "자료 부족"
    )

    locked = _post(
        client, created, f"/gates/{plan}/deliverables", {"name": "추가 자료"}
    )
    assert locked.status_code == 409
    assert locked.json()["error"]["details"]["reason"] == "GATE_DECIDED"

    reopened = _post(client, created, f"/gates/{plan}/move", {"to": "OPEN"})
    assert reopened.status_code == 200, reopened.text
    assert reopened.json()["data"]["gates"][0]["decidedAt"] is None


def test_f_passed_gates_do_not_go_back(project):
    """통과는 되돌리지 않는다 — 뒤 게이트가 이미 그것을 믿고 지나간다."""
    client, created, made = project
    plan = made["gates"][0]["id"]
    assert (
        _post(client, created, f"/gates/{plan}/move", {"to": "PASSED"}).status_code
        == 200
    )
    answer = _post(client, created, f"/gates/{plan}/move", {"to": "OPEN"})
    assert answer.status_code == 409
    assert answer.json()["error"]["details"]["reason"] == "GATE_MOVE_NOT_ALLOWED"


def test_g_gates_need_an_active_project(project):
    """보류·취소한 프로젝트의 게이트는 다루지 않는다."""
    client, created, made = project
    held = _patch(client, created, f"/projects/{made['id']}", {"status": "ON_HOLD"})
    assert held.status_code == 200, held.text
    answer = _post(
        client, created, f"/gates/{made['gates'][0]['id']}/move", {"to": "PASSED"}
    )
    assert answer.status_code == 409
    assert answer.json()["error"]["details"]["reason"] == "PROJECT_NOT_ACTIVE"


def test_h_optional_deliverables_do_not_block(project):
    """선택 산출물은 막지 않는다. 지우면 체크리스트에서 빠진다."""
    client, created, made = project
    plan = made["gates"][0]["id"]
    after = _made(
        client,
        created,
        f"/gates/{plan}/deliverables",
        {"name": "참고 자료", "isRequired": False},
    )
    item = after["gates"][0]["deliverables"][0]
    assert (
        _post(client, created, f"/gates/{plan}/move", {"to": "PASSED"}).status_code
        == 200
    )

    # 판정한 게이트의 산출물은 지우지 못한다.
    answer = client.delete(
        f"{BASE}/deliverables/{item['id']}", headers=_headers(created)
    )
    assert answer.status_code == 409
