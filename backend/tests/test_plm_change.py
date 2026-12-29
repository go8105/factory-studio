"""PLM-1e: 설계 변경 ECR·ECO (DSN-24 F21~F26·Q3, 화면 PD-06·PD-07).

**배포는 여기서만 일어난다.** 1c·1d는 작업 중·검토 리비전까지 만들 수 있었고, 그것을 실제로
내보내는 길은 ECO 하나뿐이다. 배포할 때 이전 배포본을 먼저 폐기한다 — 품목당 배포 리비전은
하나라는 부분 유니크가 반대 순서를 거부한다.
"""

from uuid import uuid4

import pytest

# PLM 시드는 1g에 생긴다. ECO 영향 분석이 MES를 읽으므로 MES도 깐다.
SEEDS = ("mes",)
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


def _moved(client, created, no, to, **values):
    return _post(client, created, f"/ecos/{no}/move", {"to": to, **values})


def _rows(client, path):
    return client.get(f"{BASE}{path}").json()["data"]


@pytest.fixture
def parts(space):
    """부품 둘과 작업 중 리비전 A. TOP은 MID를 쓴다(영향 분석의 근거)."""
    client, created = space
    made = {}
    for code, name in (("TOP", "조립품"), ("MID", "하위 조립")):
        part = _made(
            client,
            created,
            "/parts",
            {"partNo": f"PT-{code}", "name": name, "unit": "EA"},
        )
        made[code] = {
            "part": part["id"],
            "rev": _made(client, created, f"/parts/{part['id']}/revisions")["id"],
        }
    _made(
        client,
        created,
        f"/part-revisions/{made['TOP']['rev']}/bom",
        {"childPartId": made["MID"]["part"], "qty": "2"},
    )
    return client, created, made


def test_a_ecr_number_comes_from_the_server(space):
    """요청 번호는 서버가 센다. 반려는 사유가 필요하고, 두 번 결정하지 못한다."""
    client, created = space
    first = _made(
        client,
        created,
        "/ecrs",
        {
            "title": "핀 재질 변경",
            "reason": "원가 절감",
            "requestedBy": "설계 가",
            "requestedOn": "2026-12-20",
        },
    )
    assert first["ecrNo"].startswith("ECR-") and first["ecrNo"].endswith("-001")
    assert first["status"] == "OPEN"
    second = _made(
        client,
        created,
        "/ecrs",
        {
            "title": "표면 처리 변경",
            "reason": "외관",
            "requestedBy": "설계 나",
            "requestedOn": "2026-12-21",
        },
    )
    assert second["ecrNo"].endswith("-002")

    blank = _post(client, created, f"/ecrs/{second['id']}/reject", {"note": ""})
    assert blank.status_code == 400
    rejected = _post(
        client, created, f"/ecrs/{second['id']}/reject", {"note": "이번 분기 보류"}
    )
    assert rejected.status_code == 200
    assert rejected.json()["data"]["status"] == "REJECTED"
    again = _post(client, created, f"/ecrs/{second['id']}/reject", {"note": "또"})
    assert again.status_code == 409


def test_b_making_an_eco_accepts_the_request(space):
    """수락 단추는 없다 — 그 요청으로 지시를 만들면 수락이다. 반려한 요청으로는 못 만든다."""
    client, created = space
    ecr = _made(
        client,
        created,
        "/ecrs",
        {
            "title": "핀 재질 변경",
            "reason": "원가 절감",
            "requestedBy": "설계 가",
            "requestedOn": "2026-12-20",
        },
    )
    eco = _made(
        client,
        created,
        "/ecos",
        {"title": "핀 재질 PA66", "description": "PBT → PA66", "ecrId": ecr["id"]},
    )
    assert eco["ecoNo"].startswith("ECO-")
    assert eco["status"] == "DRAFT" and eco["ecrNo"] == ecr["ecrNo"]
    assert [r["status"] for r in _rows(client, "/ecrs") if r["id"] == ecr["id"]] == [
        "ACCEPTED"
    ]

    other = _made(
        client,
        created,
        "/ecrs",
        {
            "title": "보류건",
            "reason": "나중에",
            "requestedBy": "설계 나",
            "requestedOn": "2026-12-21",
        },
    )
    _post(client, created, f"/ecrs/{other['id']}/reject", {"note": "보류"})
    blocked = _post(
        client,
        created,
        "/ecos",
        {"title": "안 됨", "description": "반려건", "ecrId": other["id"]},
    )
    assert blocked.status_code == 409


def test_c_only_draft_revisions_become_targets(parts):
    """작업 중·검토 중 리비전만 대상이 된다. **리비전은 지시 하나에만 들어간다.**"""
    client, created, made = parts
    eco = _made(client, created, "/ecos", {"title": "초판", "description": "초판 배포"})
    no = eco["ecoNo"]
    items = _made(
        client,
        created,
        f"/ecos/{no}/items",
        {"partRevisionId": made["MID"]["rev"], "changeNote": "초판"},
    )
    assert [(i["partNo"], i["partRev"]) for i in items] == [("PT-MID", "A")]

    both = _post(
        client,
        created,
        f"/ecos/{no}/items",
        {"partRevisionId": made["TOP"]["rev"], "documentRevisionId": 1},
    )
    assert both.status_code == 400

    other = _made(client, created, "/ecos", {"title": "둘째", "description": "둘째"})
    twice = _post(
        client,
        created,
        f"/ecos/{other['ecoNo']}/items",
        {"partRevisionId": made["MID"]["rev"]},
    )
    assert twice.status_code == 409
    assert twice.json()["error"]["details"]["reason"] == "REVISION_IN_ANOTHER_ECO"


def test_d_approval_needs_a_reviewer_and_a_target(parts):
    """승인에는 검토자가 필요하고, 대상이 없으면 승인하지 못한다. 승인은 물릴 수 있다."""
    client, created, made = parts
    eco = _made(client, created, "/ecos", {"title": "초판", "description": "초판 배포"})
    no = eco["ecoNo"]
    assert _moved(client, created, no, "REVIEW").status_code == 200
    empty = _moved(client, created, no, "APPROVED", reviewerName="검토자 가")
    assert empty.status_code == 409
    assert empty.json()["error"]["details"]["reason"] == "ECO_EMPTY"

    _made(client, created, f"/ecos/{no}/items", {"partRevisionId": made["MID"]["rev"]})
    nameless = _moved(client, created, no, "APPROVED")
    assert nameless.status_code == 400

    approved = _moved(client, created, no, "APPROVED", reviewerName="검토자 가")
    assert approved.status_code == 200
    assert approved.json()["data"]["reviewerName"] == "검토자 가"
    # 승인 뒤에는 묶음을 바꾸지 못한다.
    locked = _post(
        client,
        created,
        f"/ecos/{no}/items",
        {"partRevisionId": made["TOP"]["rev"]},
    )
    assert locked.status_code == 409

    back = _moved(client, created, no, "REVIEW")
    assert back.status_code == 200
    assert back.json()["data"]["reviewerName"] is None


def test_e_release_promotes_and_demotes_in_one_step(parts):
    """배포하면 대상이 RELEASED가 되고 **이전 배포본은 OBSOLETE**가 된다."""
    client, created, made = parts
    first = _made(client, created, "/ecos", {"title": "초판", "description": "초판"})
    _made(
        client,
        created,
        f"/ecos/{first['ecoNo']}/items",
        {"partRevisionId": made["MID"]["rev"]},
    )
    _moved(client, created, first["ecoNo"], "REVIEW")
    _moved(client, created, first["ecoNo"], "APPROVED", reviewerName="검토자 가")
    released = _moved(client, created, first["ecoNo"], "RELEASED")
    assert released.status_code == 200, released.text
    assert released.json()["data"]["releasedAt"]

    revisions = _rows(client, f"/parts/{made['MID']['part']}/revisions")
    assert [(r["rev"], r["status"]) for r in revisions] == [("A", "RELEASED")]
    assert revisions[0]["ecoNo"] == first["ecoNo"]

    # 새 리비전 B를 만들어 두 번째 ECO로 배포하면 A가 폐기된다.
    second_rev = _made(client, created, f"/parts/{made['MID']['part']}/revisions")
    second = _made(client, created, "/ecos", {"title": "개정", "description": "B 배포"})
    _made(
        client,
        created,
        f"/ecos/{second['ecoNo']}/items",
        {"partRevisionId": second_rev["id"]},
    )
    _moved(client, created, second["ecoNo"], "REVIEW")
    _moved(client, created, second["ecoNo"], "APPROVED", reviewerName="검토자 나")
    assert _moved(client, created, second["ecoNo"], "RELEASED").status_code == 200

    revisions = _rows(client, f"/parts/{made['MID']['part']}/revisions")
    assert [(r["rev"], r["status"]) for r in revisions] == [
        ("B", "RELEASED"),
        ("A", "OBSOLETE"),
    ]
    # 배포한 지시는 더 옮길 수 없다.
    assert (
        _moved(
            client, created, second["ecoNo"], "CANCELLED", cancelReason="X"
        ).status_code
        == 409
    )


def test_f_impact_counts_parents_and_asks_mes(parts):
    """영향 분석 — 역전개 상위 품목과 MES 진행 작업지시. **조회 스냅샷이고 저장하지 않는다.**"""
    client, created, made = parts
    eco = _made(client, created, "/ecos", {"title": "초판", "description": "초판"})
    no = eco["ecoNo"]
    _made(client, created, f"/ecos/{no}/items", {"partRevisionId": made["MID"]["rev"]})
    detail = _rows(client, f"/ecos/{no}")
    assert [p["partNo"] for p in detail["impact"]["parents"]] == ["PT-TOP"]
    # MES는 켜져 있다 — PT-MID를 쓰는 작업지시가 없으니 빈 묶음이지 '모름'이 아니다.
    assert detail["impact"]["sourceOff"] is None
    assert detail["impact"]["workOrders"] == {}
    assert detail["approval"] is None


def test_g_cancel_needs_a_reason(parts):
    """취소에는 사유가 필요하다. 취소한 지시의 대상은 바꾸지 못한다."""
    client, created, made = parts
    eco = _made(client, created, "/ecos", {"title": "초판", "description": "초판"})
    no = eco["ecoNo"]
    assert _moved(client, created, no, "CANCELLED").status_code == 400
    done = _moved(client, created, no, "CANCELLED", cancelReason="요건 변경")
    assert done.status_code == 200
    assert done.json()["data"]["cancelReason"] == "요건 변경"
    blocked = _post(
        client, created, f"/ecos/{no}/items", {"partRevisionId": made["MID"]["rev"]}
    )
    assert blocked.status_code == 409


def test_h_released_eco_reaches_qms_and_mes(parts):
    """배포한 ECO는 교차 조회로 나간다(1b 계약) — QMS 4M 후보, 가져오기 목록."""
    from fs.common.auth import AuthContext
    from fs.plm import interface as plm

    client, created, made = parts
    eco = _made(client, created, "/ecos", {"title": "초판", "description": "초판 배포"})
    _made(
        client,
        created,
        f"/ecos/{eco['ecoNo']}/items",
        {"partRevisionId": made["MID"]["rev"], "changeNote": "초판"},
    )
    _moved(client, created, eco["ecoNo"], "REVIEW")
    _moved(client, created, eco["ecoNo"], "APPROVED", reviewerName="검토자 가")
    _moved(client, created, eco["ecoNo"], "RELEASED")

    context = AuthContext(
        actor_kind="GUEST",
        actor_key="test",
        workspace_id=created["workspaceId"],
        generation_id=created["generationId"],
        user_id=None,
        roles=("GUEST",),
        token=None,
    )
    from fs.common.engine import read

    with read() as connection:
        released = plm.eco_releases(connection, context)
        parts_out = plm.released_parts(connection, context)
    assert [r["ecoNo"] for r in released] == [eco["ecoNo"]]
    assert released[0]["parts"] == [
        {"partNo": "PT-MID", "rev": "A", "changeNote": "초판"}
    ]
    assert [p["partNo"] for p in parts_out] == ["PT-MID"]
