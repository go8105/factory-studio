"""PLM-1c: 기준정보와 리비전 (DSN-24 F01~F05, 화면 PD-02·PD-05·PD-10).

여기서 보는 것은 **누가 글자를 세고, 무엇이 불변인가**다. 리비전 글자는 사람이 적지 않고,
배포는 ECO만 한다 — 이 화면들이 만들 수 있는 것은 작업 중과 검토까지다.
"""

from uuid import uuid4

import pytest

# PLM 시드는 1g에 생긴다. 다른 솔루션을 읽지 않는 화면이라 PLM만 열어 둔다.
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


def _patch(client, created, path, body):
    return client.patch(f"{BASE}{path}", json=body, headers=_headers(created))


def _delete(client, created, path):
    return client.delete(f"{BASE}{path}", headers=_headers(created))


def _made(client, created, path, body=None):
    answer = _post(client, created, path, body)
    assert answer.status_code == 201, answer.text
    return answer.json()["data"]


def _rows(client, path):
    return client.get(f"{BASE}{path}").json()["data"]


@pytest.fixture
def part(space):
    """분류 하나와 그 아래 부품 하나."""
    client, created = space
    klass = _made(client, created, "/part-classes", {"code": "MECH", "name": "기구"})
    made = _made(
        client,
        created,
        "/parts",
        {
            "partNo": "PT-0001",
            "name": "커넥터 하우징",
            "unit": "EA",
            "classId": klass["id"],
        },
    )
    return client, created, made


def test_a_class_tree_refuses_self_parent(space):
    """분류는 선택이고 자기 자신을 상위로 둘 수 없다. 코드는 공간 안에서 유일하다."""
    client, created = space
    top = _made(client, created, "/part-classes", {"code": "MECH", "name": "기구"})
    child = _made(
        client,
        created,
        "/part-classes",
        {"code": "MECH-CONN", "name": "커넥터", "parentId": top["id"]},
    )
    assert child["parentId"] == top["id"]

    # 중복은 칸을 가리키는 400이다(공통 Master 엔진).
    same = _post(client, created, "/part-classes", {"code": "MECH", "name": "중복"})
    assert same.status_code == 400, same.text
    assert "code" in same.json()["error"]["details"]["fields"]

    itself = _patch(
        client, created, f"/part-classes/{child['id']}", {"parentId": child["id"]}
    )
    assert itself.status_code == 400
    assert "parentId" in itself.json()["error"]["details"]["fields"]


def test_b_server_counts_the_revision_letter(part):
    """리비전 글자는 서버가 센다. **열린 리비전이 있으면 다음 것을 만들지 않는다.**"""
    client, created, made = part
    first = _made(client, created, f"/parts/{made['id']}/revisions")
    assert (first["rev"], first["status"]) == ("A", "WORKING")

    again = _post(client, created, f"/parts/{made['id']}/revisions")
    assert again.status_code == 409
    assert again.json()["error"]["details"]["reason"] == "REVISION_IN_PROGRESS"

    # 검토로 옮겨도 아직 '열린' 리비전이다 — 배포는 ECO만 한다.
    moved = _post(
        client, created, f"/part-revisions/{first['id']}/move", {"to": "REVIEW"}
    )
    assert moved.status_code == 200 and moved.json()["data"]["status"] == "REVIEW"
    assert _post(client, created, f"/parts/{made['id']}/revisions").status_code == 409

    # 화면은 배포로 옮길 수 없다(본문 검사에서 걸린다).
    release = _post(
        client, created, f"/part-revisions/{first['id']}/move", {"to": "RELEASED"}
    )
    assert release.status_code == 400, release.text


def test_c_spec_lives_on_the_revision(part):
    """사양은 품목이 아니라 리비전에 붙는다. 비우면 '없음'이다."""
    client, created, made = part
    revision = _made(client, created, f"/parts/{made['id']}/revisions")
    saved = _patch(
        client,
        created,
        f"/part-revisions/{revision['id']}",
        {
            "material": "PBT",
            "unitWeightKg": "0.0450",
            "dimensions": "30x20x10",
            "color": "흑색",
        },
    )
    assert saved.status_code == 200, saved.text
    got = saved.json()["data"]
    assert (got["material"], got["unitWeightKg"]) == ("PBT", "0.0450")

    cleared = _patch(
        client, created, f"/part-revisions/{revision['id']}", {"color": None}
    )
    assert cleared.json()["data"]["color"] is None
    # 품목 쪽에는 사양 칸이 없다 — 보내면 거절한다.
    rejected = _patch(client, created, f"/parts/{made['id']}", {"material": "PBT"})
    assert rejected.status_code == 400, rejected.text


def test_d_documents_link_to_a_revision(part):
    """문서 리비전을 품목 리비전에 건다. 끊어도 문서는 남는다."""
    client, created, made = part
    revision = _made(client, created, f"/parts/{made['id']}/revisions")
    document = _made(
        client,
        created,
        "/documents",
        {"docNo": "DWG-0001", "title": "커넥터 하우징 도면", "docKind": "DRAWING"},
    )
    doc_rev = _made(client, created, f"/documents/{document['id']}/revisions")
    assert doc_rev["rev"] == "A"

    linked = _post(
        client,
        created,
        f"/part-revisions/{revision['id']}/documents",
        {"documentRevisionId": doc_rev["id"]},
    )
    assert linked.status_code == 201, linked.text
    rows = linked.json()["data"]
    assert [(r["docNo"], r["rev"]) for r in rows] == [("DWG-0001", "A")]

    twice = _post(
        client,
        created,
        f"/part-revisions/{revision['id']}/documents",
        {"documentRevisionId": doc_rev["id"]},
    )
    assert twice.status_code == 409

    # 걸린 문서 리비전은 지울 수 없다.
    blocked = _delete(client, created, f"/document-revisions/{doc_rev['id']}")
    assert blocked.status_code == 409
    assert blocked.json()["error"]["details"]["reason"] == "REVISION_REFERENCED"

    cut = client.delete(
        f"{BASE}/part-revisions/{revision['id']}/documents/{rows[0]['id']}",
        headers=_headers(created),
    )
    assert cut.status_code == 200 and cut.json()["data"] == []
    # 문서는 남는다 — 연결만 끊었다.
    assert len(_rows(client, f"/documents/{document['id']}/revisions")) == 1
    assert (
        _delete(client, created, f"/document-revisions/{doc_rev['id']}").status_code
        == 204
    )


def test_e_part_with_a_revision_cannot_be_deleted(part):
    """리비전이 걸린 품목은 지울 수 없다. 리비전을 먼저 지워야 한다."""
    client, created, made = part
    revision = _made(client, created, f"/parts/{made['id']}/revisions")
    blocked = _delete(client, created, f"/parts/{made['id']}")
    assert blocked.status_code == 409, blocked.text

    assert (
        _delete(client, created, f"/part-revisions/{revision['id']}").status_code == 204
    )
    assert _delete(client, created, f"/parts/{made['id']}").status_code == 204
    assert _rows(client, "/parts") == []
