"""PLM-1d: E-BOM 구성·대체 부품과 전개 (DSN-24 F11~F14, 화면 PD-03·PD-04).

여기서 보는 것은 **전개가 무엇을 따라가는가**다. 하위는 리비전이 아니라 품목이라, 한 단계
내려갈 때마다 그 품목의 **현재 배포 리비전**을 찾아간다. 배포본이 없으면 거기서 멈춘다 —
작업 중 리비전을 몰래 쓰지 않는다.
"""

from datetime import UTC, datetime
from uuid import uuid4

import pytest
from sqlalchemy import text

# PLM 시드는 1g에 생긴다. 다른 솔루션을 읽지 않는 화면이라 PLM만 열어 둔다.
SEEDS = ()
# PLM 시드는 1g에 생겼다. 이 검사는 빈 대장에서 시작한다.
EMPTY_MODULES = ("plm",)

BASE = "/api/v1/plm"
RELEASED_AT = datetime(2026, 12, 20, 3, 0, tzinfo=UTC)


def _headers(created):
    return {"X-CSRF-Token": created["csrfToken"], "Idempotency-Key": uuid4().hex}


def _post(client, created, path, body=None):
    return client.post(f"{BASE}{path}", json=body, headers=_headers(created))


def _made(client, created, path, body=None):
    answer = _post(client, created, path, body)
    assert answer.status_code == 201, answer.text
    return answer.json()["data"]


def _rows(client, path):
    return client.get(f"{BASE}{path}").json()["data"]


def _release(engine, created, revision_id: int, eco_no: str) -> None:
    """ECO 없이는 배포 리비전이 생기지 않는다(DB CHECK). 1e 화면 대신 여기서 직접 만든다."""
    scope = {"w": created["workspaceId"], "g": created["generationId"]}
    with engine.begin() as connection:
        eco = connection.execute(
            text(
                "INSERT INTO plm.eco (workspace_id, generation_id, eco_no, title, "
                "description, status, reviewer_name, approved_at, released_at) VALUES "
                "(:w, :g, :no, :no, '합성 변경', 'RELEASED', '검토자 가', :at, :at) "
                "RETURNING id"
            ),
            {**scope, "no": eco_no, "at": RELEASED_AT},
        ).scalar_one()
        connection.execute(
            text(
                "UPDATE plm.part_revision SET status='RELEASED', eco_id=:e, "
                "released_at=:at WHERE workspace_id=:w AND generation_id=:g AND id=:id"
            ),
            {**scope, "e": eco, "at": RELEASED_AT, "id": revision_id},
        )


@pytest.fixture
def design(guest_space):
    """부품 셋(TOP·MID·LEAF)과 각자의 작업 중 리비전 A."""
    client, created, engine = guest_space
    parts, revisions = {}, {}
    for code, name in (("TOP", "조립품"), ("MID", "하위 조립"), ("LEAF", "핀")):
        made = _made(
            client,
            created,
            "/parts",
            {"partNo": f"PT-{code}", "name": name, "unit": "EA"},
        )
        parts[code] = made["id"]
        revisions[code] = _made(client, created, f"/parts/{made['id']}/revisions")["id"]
    return client, created, engine, parts, revisions


def test_a_line_numbers_come_from_the_server(design):
    """줄 번호는 서버가 센다. 같은 부품을 두 번 넣거나 자기를 넣을 수 없다."""
    client, created, _, parts, revisions = design
    first = _made(
        client,
        created,
        f"/part-revisions/{revisions['TOP']}/bom",
        {"childPartId": parts["MID"], "qty": "2"},
    )
    assert [(r["lineNo"], r["childPartNo"]) for r in first] == [(1, "PT-MID")]
    second = _made(
        client,
        created,
        f"/part-revisions/{revisions['TOP']}/bom",
        {"childPartId": parts["LEAF"], "qty": "4"},
    )
    assert [r["lineNo"] for r in second] == [1, 2]

    twice = _post(
        client,
        created,
        f"/part-revisions/{revisions['TOP']}/bom",
        {"childPartId": parts["MID"], "qty": "1"},
    )
    assert twice.status_code == 400
    assert "childPartId" in twice.json()["error"]["details"]["fields"]

    itself = _post(
        client,
        created,
        f"/part-revisions/{revisions['TOP']}/bom",
        {"childPartId": parts["TOP"], "qty": "1"},
    )
    assert itself.status_code == 409
    assert itself.json()["error"]["details"]["reason"] == "BOM_CYCLE"


def test_b_cycles_are_blocked_through_any_revision(design):
    """TOP이 MID를 쓰면 MID는 TOP을 쓸 수 없다. **작업 중 리비전도 타고 본다.**"""
    client, created, _, parts, revisions = design
    _made(
        client,
        created,
        f"/part-revisions/{revisions['TOP']}/bom",
        {"childPartId": parts["MID"], "qty": "2"},
    )
    back = _post(
        client,
        created,
        f"/part-revisions/{revisions['MID']}/bom",
        {"childPartId": parts["TOP"], "qty": "1"},
    )
    assert back.status_code == 409
    assert back.json()["error"]["details"]["reason"] == "BOM_CYCLE"


def test_c_substitutes_get_a_priority(design):
    """대체품 우선순위는 비워 두면 서버가 센다. 같은 부품은 대체품이 될 수 없다."""
    client, created, _, parts, revisions = design
    lines = _made(
        client,
        created,
        f"/part-revisions/{revisions['TOP']}/bom",
        {"childPartId": parts["MID"], "qty": "2"},
    )
    line_id = lines[0]["id"]
    with_sub = _made(
        client,
        created,
        f"/bom-lines/{line_id}/substitutes",
        {"substitutePartId": parts["LEAF"]},
    )
    assert [s["priority"] for s in with_sub[0]["substitutes"]] == [1]

    same = _post(
        client,
        created,
        f"/bom-lines/{line_id}/substitutes",
        {"substitutePartId": parts["MID"]},
    )
    assert same.status_code == 400

    twice = _post(
        client,
        created,
        f"/bom-lines/{line_id}/substitutes",
        {"substitutePartId": parts["LEAF"]},
    )
    assert twice.status_code == 409


def test_d_explode_stops_where_there_is_no_released_revision(design):
    """배포본이 없으면 거기서 멈춘다. 멈춘 자리 수를 화면에 알려 준다."""
    client, created, _, parts, revisions = design
    _made(
        client,
        created,
        f"/part-revisions/{revisions['TOP']}/bom",
        {"childPartId": parts["MID"], "qty": "2"},
    )
    _made(
        client,
        created,
        f"/part-revisions/{revisions['MID']}/bom",
        {"childPartId": parts["LEAF"], "qty": "3"},
    )
    tree = _rows(client, f"/part-revisions/{revisions['TOP']}/explode")
    assert [(r["level"], r["partNo"], r["qty"]) for r in tree["rows"]] == [
        (1, "PT-MID", "2.000000")
    ]
    # 표가 쓰는 행 id는 전개 경로다 — 저장된 id가 아니다.
    assert tree["rows"][0]["id"] == "0001"
    assert tree["rows"][0]["releasedRev"] is None
    assert tree["blockedCount"] == 1


def test_e_explode_follows_the_released_revision_and_multiplies(design):
    """MID를 배포하면 그 아래까지 내려가고 **수량이 곱해진다**(2 × 3 = 6)."""
    client, created, engine, parts, revisions = design
    _made(
        client,
        created,
        f"/part-revisions/{revisions['TOP']}/bom",
        {"childPartId": parts["MID"], "qty": "2"},
    )
    _made(
        client,
        created,
        f"/part-revisions/{revisions['MID']}/bom",
        {"childPartId": parts["LEAF"], "qty": "3"},
    )
    _release(engine, created, revisions["MID"], "ECO-0001")

    tree = _rows(client, f"/part-revisions/{revisions['TOP']}/explode")
    got = [(r["level"], r["partNo"], r["qty"]) for r in tree["rows"]]
    assert got == [(1, "PT-MID", "2.000000"), (2, "PT-LEAF", "6.000000")]
    assert tree["rows"][0]["releasedRev"] == "A"
    # LEAF는 구성이 없으니 막힌 것이 아니라 끝난 것이다 — 배포본이 없어 멈춘 자리만 센다.
    assert tree["blockedCount"] == 1

    # 배포한 리비전의 구성은 바꿀 수 없다.
    locked = _post(
        client,
        created,
        f"/part-revisions/{revisions['MID']}/bom",
        {"childPartId": parts["TOP"], "qty": "1"},
    )
    assert locked.status_code == 409


def test_f_where_used_climbs_to_the_top(design):
    """역전개는 작업 중 리비전도 센다 — 영향 분석의 근거다."""
    client, created, _, parts, revisions = design
    _made(
        client,
        created,
        f"/part-revisions/{revisions['TOP']}/bom",
        {"childPartId": parts["MID"], "qty": "2"},
    )
    _made(
        client,
        created,
        f"/part-revisions/{revisions['MID']}/bom",
        {"childPartId": parts["LEAF"], "qty": "3"},
    )
    used = _rows(client, f"/parts/{parts['LEAF']}/where-used")
    assert [(r["level"], r["partNo"], r["status"]) for r in used] == [
        (1, "PT-MID", "WORKING"),
        (2, "PT-TOP", "WORKING"),
    ]
    assert _rows(client, f"/parts/{parts['TOP']}/where-used") == []


def test_g_compare_shows_only_what_changed(design):
    """비교는 같은 줄을 돌려주지 않는다 — 추가·삭제·수량 변경만 본다."""
    client, created, engine, parts, revisions = design
    _made(
        client,
        created,
        f"/part-revisions/{revisions['TOP']}/bom",
        {"childPartId": parts["MID"], "qty": "2"},
    )
    _made(
        client,
        created,
        f"/part-revisions/{revisions['TOP']}/bom",
        {"childPartId": parts["LEAF"], "qty": "4"},
    )
    _release(engine, created, revisions["TOP"], "ECO-0001")

    # 배포본 A 위에 새 리비전 B를 만들어 구성을 바꾼다.
    second = _made(client, created, f"/parts/{parts['TOP']}/revisions")
    assert second["rev"] == "B"
    _made(
        client,
        created,
        f"/part-revisions/{second['id']}/bom",
        {"childPartId": parts["MID"], "qty": "5"},
    )

    diff = _rows(client, f"/bom-compare?left={revisions['TOP']}&right={second['id']}")
    assert diff["left"]["rev"] == "A" and diff["right"]["rev"] == "B"
    assert [(r["partNo"], r["change"]) for r in diff["rows"]] == [
        ("PT-LEAF", "REMOVED"),
        ("PT-MID", "CHANGED"),
    ]
    assert diff["rows"][1]["leftQty"] == "2.000000"
    assert diff["rows"][1]["rightQty"] == "5.000000"
