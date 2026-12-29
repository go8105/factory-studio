"""PLM-1g: 시드가 깔린 공간 (DSN-24 1g).

다른 PLM 검사는 빈 대장에서 시작한다. 여기만 **시드를 그대로 두고** 방문자가 처음 보는
화면을 확인한다 — 시드와 화면이 어긋나면 여기서 걸린다.

시드의 약속: **가져오기는 하나도 해 두지 않는다.** 미리 채워 두면 PD-11에 할 일이 없다.
"""

from uuid import uuid4

import pytest

SEEDS = ("plm", "mes", "erp", "wms", "qms")

PLM = "/api/v1/plm"


@pytest.fixture
def space(guest_space):
    return guest_space[0], guest_space[1]


def _data(client, path):
    answer = client.get(path)
    assert answer.status_code == 200, answer.text
    return answer.json()["data"]


def _post(client, created, path, body=None):
    return client.post(
        path,
        json=body,
        headers={
            "X-CSRF-Token": created["csrfToken"],
            "Idempotency-Key": uuid4().hex,
        },
    )


def test_a_overview_opens_with_work_left_to_do(space):
    """PD-01 — 배포본이 있고, 작업 중 리비전과 열린 요청이 남아 있다."""
    client, _ = space
    found = _data(client, f"{PLM}/overview")
    assert found["partCount"] == 7
    assert found["releasedCount"] == 6
    # FG-C100 B(작업 중)와 FG-T300 A(검토) — 아직 밖으로 나가지 않았다.
    assert found["draftCount"] == 2
    assert found["openEcrCount"] == 1
    assert found["openEcoCount"] == 1
    # 승인까지 끝난 지시는 없다 — 방문자가 검토·승인을 직접 눌러야 한다.
    assert found["waitingEcos"] == []
    assert found["activeProjectCount"] == 1
    # 설계 원가는 깔아 두지 않는다. 확정해 두면 그 리비전이 처음부터 잠긴다.
    assert found["confirmedCostCount"] == 0


def test_b_nothing_has_been_taken_yet(space):
    """PD-11 — 시드는 가져오기를 하나도 해 두지 않는다. 누를 것이 남아 있어야 한다."""
    client, _ = space
    found = _data(client, f"{PLM}/takeaway")
    assert found["sourceOff"] == []
    assert len(found["parts"]) == 6
    assert all(
        p["mes"] is None and p["erp"] is None and p["wms"] is None and p["bom"] is None
        for p in found["parts"]
    )
    assert len(found["ecos"]) == 1 and found["ecos"][0]["noticeCodes"] == []


def test_c_part_numbers_line_up_with_the_other_solutions(space):
    """부품 번호가 품목 코드의 원천이다 — 시드 품목과 번호가 겹쳐야 가져오기가 맞물린다."""
    client, created = space
    rows = {r["partNo"]: r for r in _data(client, "/api/v1/erp/plm-candidates")["rows"]}
    assert rows["FG-C100"]["state"] == "UPDATE"
    assert rows["FG-C100"]["localCode"] == "FG-C100"
    assert rows["FG-C100"]["localRevision"] is None
    # PLM에만 있는 대체 핀은 새로 들어온다.
    assert rows["RM-PIN-ALT"]["state"] == "NEW"
    # 검토 중인 FG-T300은 배포본이 아니라 후보에 없다.
    assert "FG-T300" not in rows

    done = _post(
        client,
        created,
        "/api/v1/erp/plm-imports",
        {"partNos": ["FG-C100", "RM-PIN-ALT"]},
    ).json()["data"]
    assert (done["created"], done["updated"]) == (1, 1)

    after = next(
        p for p in _data(client, f"{PLM}/takeaway")["parts"] if p["partNo"] == "FG-C100"
    )
    assert after["erp"]["current"] is True and after["erp"]["revision"] == "A"


def test_d_the_open_eco_still_needs_a_reviewer(space):
    """작성 중 지시 하나가 남아 있다 — 검토 → 승인 → 배포를 직접 눌러 볼 수 있다."""
    client, _ = space
    ecos = _data(client, f"{PLM}/ecos")["rows"]
    draft = [e for e in ecos if e["status"] == "DRAFT"]
    assert len(draft) == 1 and draft[0]["itemCount"] == 1
    detail = _data(client, f"{PLM}/ecos/{draft[0]['ecoNo']}")
    assert detail["items"][0]["partNo"] == "FG-C100"
    assert detail["items"][0]["partRev"] == "B"
    # 그 대상을 쓰는 상위 구성은 없다(FG-C100이 최상위다).
    assert detail["impact"]["parents"] == []


def test_e_the_design_gate_is_one_deliverable_short(space):
    """개발 프로젝트의 설계 게이트가 열려 있고 필수 산출물 하나가 남아 있다."""
    client, created = space
    project = _data(client, f"{PLM}/projects")[0]
    assert project["passedCount"] == 1 and project["currentGate"] == "DESIGN"
    detail = _data(client, f"{PLM}/projects/{project['id']}")
    design = detail["gates"][1]
    assert design["gateKind"] == "DESIGN" and design["status"] == "OPEN"
    pending = [d for d in design["deliverables"] if d["doneAt"] is None]
    assert [d["name"] for d in pending] == ["설계 검증 보고서"]

    blocked = _post(
        client, created, f"{PLM}/gates/{design['id']}/move", {"to": "PASSED"}
    )
    assert blocked.status_code == 409
    assert blocked.json()["error"]["details"]["reason"] == "DELIVERABLE_PENDING"
