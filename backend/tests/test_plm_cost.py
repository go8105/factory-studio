"""PLM-1f: 설계 원가 롤업 (DSN-24 F43·Q6, 화면 PD-09).

E-BOM 말단 × ERP 표준 단가. **단가 없는 부품은 합에서 빼고 개수만 센다** — 0원으로 세면 합이
조용히 틀린다. 확정은 리비전당 하나라서 새 확정은 이전 것을 먼저 내린다.
"""

from uuid import uuid4

import pytest

# 단가는 ERP가 준다. PLM 시드는 1g에 생긴다.
SEEDS = ("erp",)
# PLM 시드는 1g에 생겼다. 이 검사는 빈 대장에서 시작한다.
EMPTY_MODULES = ("plm",)

BASE = "/api/v1/plm"
# 시드 품목의 표준 단가(backend/seed/codebook.json).
PBT, PIN = "3400", "18"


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


@pytest.fixture
def assembly(space):
    """조립품 하나와 하위 셋. 둘은 ERP에 단가가 있고 하나는 없다."""
    client, created = space
    made = {}
    for code, name in (
        ("PT-TOP", "조립품"),
        ("RM-PBT", "PBT 수지"),
        ("RM-PIN", "단자 핀"),
        ("PT-NEW", "신규 부품"),
    ):
        part = _made(
            client, created, "/parts", {"partNo": code, "name": name, "unit": "EA"}
        )
        made[code] = {
            "part": part["id"],
            "rev": _made(client, created, f"/parts/{part['id']}/revisions")["id"],
        }
    for code, qty in (("RM-PBT", "2"), ("RM-PIN", "10"), ("PT-NEW", "1")):
        _made(
            client,
            created,
            f"/part-revisions/{made['PT-TOP']['rev']}/bom",
            {"childPartId": made[code]["part"], "qty": qty},
        )
    return client, created, made


def test_a_rollup_uses_erp_prices_and_counts_what_is_missing(assembly):
    """2×3400 + 10×18 = 6,980원. 단가 없는 부품은 개수로만 남는다."""
    client, created, made = assembly
    rollup = _made(
        client, created, f"/part-revisions/{made['PT-TOP']['rev']}/cost-rollups"
    )
    assert rollup["version"] == 1 and rollup["status"] == "draft"
    assert rollup["materialCost"] == "6980.00"
    assert rollup["missingPriceCount"] == 1
    assert rollup["currency"] == "KRW"

    lines = {line["partNo"]: line for line in rollup["lines"]}
    assert set(lines) == {"RM-PBT", "RM-PIN", "PT-NEW"}
    assert lines["RM-PBT"]["unitCost"] == f"{PBT}.0000"
    assert lines["RM-PBT"]["cost"] == "6800.00"
    assert lines["RM-PIN"]["unitCost"] == f"{PIN}.0000"
    # 단가가 없으면 금액도 없다 — 0원이 아니다.
    assert lines["PT-NEW"]["unitCost"] is None and lines["PT-NEW"]["cost"] is None
    assert all(line["level"] == 1 for line in rollup["lines"])


def test_b_confirming_steps_the_previous_one_down(assembly):
    """확정은 리비전당 하나다. 새 확정이 이전 것을 대체한다."""
    client, created, made = assembly
    revision = made["PT-TOP"]["rev"]
    first = _made(client, created, f"/part-revisions/{revision}/cost-rollups")
    assert (
        _post(client, created, f"/cost-rollups/{first['id']}/confirm").status_code
        == 200
    )

    second = _made(client, created, f"/part-revisions/{revision}/cost-rollups")
    assert second["version"] == 2
    assert (
        _post(client, created, f"/cost-rollups/{second['id']}/confirm").status_code
        == 200
    )

    rows = client.get(f"{BASE}/parts/{made['PT-TOP']['part']}/cost-rollups").json()[
        "data"
    ]
    status = {row["version"]: row["status"] for row in rows}
    assert status == {1: "superseded", 2: "confirmed"}
    assert all(row["confirmedAt"] for row in rows)


def test_c_confirmed_rollups_are_kept(assembly):
    """확정한 원가는 다시 확정하지도, 지우지도 못한다. 계산만 해 둔 것은 지운다."""
    client, created, made = assembly
    revision = made["PT-TOP"]["rev"]
    rollup = _made(client, created, f"/part-revisions/{revision}/cost-rollups")
    assert (
        _post(client, created, f"/cost-rollups/{rollup['id']}/confirm").status_code
        == 200
    )

    again = _post(client, created, f"/cost-rollups/{rollup['id']}/confirm")
    assert again.status_code == 409
    assert again.json()["error"]["details"]["reason"] == "ROLLUP_NOT_DRAFT"
    assert (
        client.delete(
            f"{BASE}/cost-rollups/{rollup['id']}", headers=_headers(created)
        ).status_code
        == 409
    )

    draft = _made(client, created, f"/part-revisions/{revision}/cost-rollups")
    assert (
        client.delete(
            f"{BASE}/cost-rollups/{draft['id']}", headers=_headers(created)
        ).status_code
        == 204
    )
    rows = client.get(f"{BASE}/parts/{made['PT-TOP']['part']}/cost-rollups").json()[
        "data"
    ]
    assert [row["version"] for row in rows] == [1]


def test_d_multi_level_explodes_through_released_revisions(space):
    """말단까지 내려간다 — 중간 조립품은 명세에 오르지 않고 그 아래가 오른다."""
    client, created = space
    parts = {}
    for code in ("PT-TOP", "PT-MID", "RM-PIN"):
        part = _made(
            client, created, "/parts", {"partNo": code, "name": code, "unit": "EA"}
        )
        parts[code] = {
            "part": part["id"],
            "rev": _made(client, created, f"/parts/{part['id']}/revisions")["id"],
        }
    _made(
        client,
        created,
        f"/part-revisions/{parts['PT-TOP']['rev']}/bom",
        {"childPartId": parts["PT-MID"]["part"], "qty": "2"},
    )
    _made(
        client,
        created,
        f"/part-revisions/{parts['PT-MID']['rev']}/bom",
        {"childPartId": parts["RM-PIN"]["part"], "qty": "3"},
    )
    # 중간 조립품을 ECO로 배포해야 전개가 그 아래로 내려간다(F11).
    eco = _made(
        client,
        created,
        "/ecos",
        {"title": "중간 조립 배포", "description": "원가 계산용"},
    )
    _made(
        client,
        created,
        f"/ecos/{eco['ecoNo']}/items",
        {"partRevisionId": parts["PT-MID"]["rev"]},
    )
    for to, extra in (
        ("REVIEW", {}),
        ("APPROVED", {"reviewerName": "검토 가"}),
        ("RELEASED", {}),
    ):
        answer = _post(
            client, created, f"/ecos/{eco['ecoNo']}/move", {"to": to, **extra}
        )
        assert answer.status_code == 200, answer.text

    rollup = _made(
        client, created, f"/part-revisions/{parts['PT-TOP']['rev']}/cost-rollups"
    )
    lines = {line["partNo"]: line for line in rollup["lines"]}
    assert set(lines) == {"RM-PIN"}
    assert lines["RM-PIN"]["level"] == 2
    assert lines["RM-PIN"]["extendedQty"] == "6.000000"
    assert rollup["materialCost"] == "108.00"  # 6 × 18


def test_e_an_empty_bom_is_refused(space):
    """구성이 없으면 계산하지 않는다 — 0원짜리 기록을 남기지 않는다."""
    client, created = space
    part = _made(
        client, created, "/parts", {"partNo": "PT-BARE", "name": "단품", "unit": "EA"}
    )
    revision = _made(client, created, f"/parts/{part['id']}/revisions")["id"]
    answer = _post(client, created, f"/part-revisions/{revision}/cost-rollups")
    assert answer.status_code == 409
    assert answer.json()["error"]["details"]["reason"] == "BOM_EMPTY"


def test_f_erp_off_refuses_instead_of_pricing_everything_at_zero(assembly):
    """ERP가 꺼져 있으면 계산하지 않는다. 모두 '단가 없음'인 기록은 원가가 아니다."""
    client, created, made = assembly
    off = client.patch(
        "/api/v1/core/workspace/modules/erp",
        json={"enabled": False},
        headers=_headers(created),
    )
    assert off.status_code == 200, off.text
    answer = _post(
        client, created, f"/part-revisions/{made['PT-TOP']['rev']}/cost-rollups"
    )
    assert answer.status_code == 409
    assert answer.json()["error"]["details"]["source"] == "erp"
