"""PLM-1g: 가져오기 고리와 가져가기 현황 (DSN-24 F41·F42·Q1·Q3·Q4, 화면 PD-11 외 넷).

**PLM은 남의 스키마에 쓰지 않는다.** 각 솔루션이 자기 품목표에 복사해 넣고, PD-11은 그
솔루션들에게 되물어 현황을 만든다. 꺼진 솔루션은 '안 가져감'이 아니라 '모름'이다.
"""

from uuid import uuid4

import pytest

SEEDS = ("mes", "erp", "wms", "qms")
# PLM 시드는 1g에 생겼다. 이 검사는 빈 대장에서 시작한다(시드 상태는 test_plm_seed).
EMPTY_MODULES = ("plm",)

PLM = "/api/v1/plm"


@pytest.fixture
def space(guest_space):
    return guest_space[0], guest_space[1]


def _headers(created):
    return {"X-CSRF-Token": created["csrfToken"], "Idempotency-Key": uuid4().hex}


def _post(client, created, path, body=None):
    return client.post(path, json=body, headers=_headers(created))


def _made(client, created, path, body=None):
    answer = _post(client, created, path, body)
    assert answer.status_code == 201, answer.text
    return answer.json()["data"]


def _data(client, path):
    answer = client.get(path)
    assert answer.status_code == 200, answer.text
    return answer.json()["data"]


def _module(client, created, key, enabled):
    answer = client.patch(
        f"/api/v1/core/workspace/modules/{key}",
        json={"enabled": enabled},
        headers=_headers(created),
    )
    assert answer.status_code == 200, answer.text


@pytest.fixture
def released(space):
    """배포 품목 셋과 그 E-BOM 한 건. PT-ROLL은 받는 쪽이 모르는 단위다."""
    client, created = space
    made = {}
    for code, name, unit in (
        ("PT-TOP", "조립품", "EA"),
        ("PT-CHILD", "하위 부품", "EA"),
        ("PT-ROLL", "테이프", "ROLL"),
    ):
        part = _made(
            client,
            created,
            f"{PLM}/parts",
            {"partNo": code, "name": name, "unit": unit},
        )
        made[code] = {
            "part": part["id"],
            "rev": _made(client, created, f"{PLM}/parts/{part['id']}/revisions")["id"],
        }
    _made(
        client,
        created,
        f"{PLM}/part-revisions/{made['PT-TOP']['rev']}/bom",
        {"childPartId": made["PT-CHILD"]["part"], "qty": "2"},
    )
    eco = _made(
        client,
        created,
        f"{PLM}/ecos",
        {"title": "초판 배포", "description": "설계 1차", "effectiveOn": "2026-10-01"},
    )
    for code in made:
        _made(
            client,
            created,
            f"{PLM}/ecos/{eco['ecoNo']}/items",
            {"partRevisionId": made[code]["rev"], "changeNote": f"{code} 초판"},
        )
    for to, extra in (
        ("REVIEW", {}),
        ("APPROVED", {"reviewerName": "검토 가"}),
        ("RELEASED", {}),
    ):
        answer = _post(
            client, created, f"{PLM}/ecos/{eco['ecoNo']}/move", {"to": to, **extra}
        )
        assert answer.status_code == 200, answer.text
    return client, created, made, eco["ecoNo"]


def test_a_erp_import_is_idempotent_and_blocks_unknown_units(released):
    """두 번 눌러도 같은 리비전이면 아무것도 바뀌지 않는다. 받을 수 없는 단위는 이유를 말한다."""
    client, created, _, _ = released
    rows = {r["partNo"]: r for r in _data(client, "/api/v1/erp/plm-candidates")["rows"]}
    assert rows["PT-TOP"]["state"] == "NEW"
    # erp.item의 기준 단위 CHECK에 없는 단위는 저장하다 터지는 대신 막는다.
    assert rows["PT-ROLL"]["state"] == "BLOCKED"
    assert "단위" in rows["PT-ROLL"]["blockedReason"]

    first = _post(
        client, created, "/api/v1/erp/plm-imports", {"partNos": list(rows)}
    ).json()["data"]
    assert (first["created"], first["updated"], first["blocked"]) == (2, 0, 1)

    again = _post(
        client, created, "/api/v1/erp/plm-imports", {"partNos": list(rows)}
    ).json()["data"]
    assert (again["created"], again["updated"], again["same"]) == (0, 0, 2)

    after = {
        r["partNo"]: r for r in _data(client, "/api/v1/erp/plm-candidates")["rows"]
    }
    assert after["PT-TOP"]["state"] == "SAME"
    assert after["PT-TOP"]["localCode"] == "PT-TOP"
    assert after["PT-TOP"]["localRevision"] == "A"

    item = next(
        r
        for r in _data(client, "/api/v1/erp/items?limit=200")
        if r["itemCode"] == "PT-TOP"
    )
    # PLM은 과세 구분을 모른다 — ERP 기본값으로 시작한다.
    assert item["taxCategory"] == "TAXABLE" and item["baseUnit"] == "EA"


def test_b_wms_takes_the_roll_erp_refused(released):
    """WMS 품목에는 단위 CHECK가 없다. 같은 부품이라도 받는 쪽 규칙이 다르다."""
    client, created, _, _ = released
    rows = {r["partNo"]: r for r in _data(client, "/api/v1/wms/plm-candidates")["rows"]}
    assert rows["PT-ROLL"]["state"] == "NEW"
    done = _post(
        client, created, "/api/v1/wms/plm-imports", {"partNos": ["PT-ROLL"]}
    ).json()["data"]
    assert done["created"] == 1


def test_c_mes_bom_needs_the_items_first(released):
    """BOM은 상위·하위가 MES 품목으로 있어야 만들어진다. 가져온 BOM은 작성 중이다(Q4)."""
    client, created, _, _ = released
    candidates = _data(client, "/api/v1/mes/plm-bom-candidates")["rows"]
    assert [r["partNo"] for r in candidates] == ["PT-TOP"]
    assert candidates[0]["lineCount"] == 1
    assert sorted(candidates[0]["missingItems"]) == ["PT-CHILD", "PT-TOP"]

    blocked = _post(
        client, created, "/api/v1/mes/plm-bom-imports", {"partNo": "PT-TOP"}
    )
    assert blocked.status_code == 409
    assert blocked.json()["error"]["details"]["reason"] == "ITEMS_MISSING"

    _post(
        client,
        created,
        "/api/v1/mes/plm-imports",
        {"partNos": ["PT-TOP", "PT-CHILD"]},
    )
    made = _made(client, created, "/api/v1/mes/plm-bom-imports", {"partNo": "PT-TOP"})
    assert made["created"] is True and made["ref"] == "PT-TOP:A"

    # 같은 리비전을 다시 눌러도 버전이 늘지 않는다.
    again = _post(
        client, created, "/api/v1/mes/plm-bom-imports", {"partNo": "PT-TOP"}
    ).json()["data"]
    assert again["created"] is False and again["bom"] == made["bom"]

    settled = _data(client, "/api/v1/mes/plm-bom-candidates")["rows"][0]
    assert settled["state"] == "SAME" and settled["localCode"] == made["bom"]

    # 가져온 BOM은 작성 중이다 — 공정 투입은 생산이 채우고 그다음 게시한다(Q4).
    mine = next(
        b
        for b in _data(client, "/api/v1/mes/boms?limit=50")
        if b["bomCode"] == made["bom"].split(":")[0]
    )
    assert mine["status"] == "draft"


def test_d_qms_takes_the_eco_as_a_4m_notice(released):
    """QMS가 받는 것은 품목이 아니라 ECO다. 품목마다 신고 한 건이 생긴다."""
    client, created, _, eco_no = released
    rows = _data(client, "/api/v1/qms/plm-candidates")["rows"]
    assert [r["ecoNo"] for r in rows] == [eco_no]
    assert rows[0]["state"] == "NEW" and len(rows[0]["parts"]) == 3

    made = _made(
        client,
        created,
        "/api/v1/qms/plm-imports",
        {"ecoNo": eco_no, "changeType": "MATERIAL"},
    )
    assert len(made["created"]) == 3

    again = _post(
        client,
        created,
        "/api/v1/qms/plm-imports",
        {"ecoNo": eco_no, "changeType": "MATERIAL"},
    ).json()["data"]
    assert again["created"] == [] and again["same"] == 3

    notices = _data(client, "/api/v1/qms/change-notices?limit=50")
    mine = [n for n in notices if n["plmEcoNo"] == eco_no]
    assert len(mine) == 3
    assert {n["itemCode"] for n in mine} == {"PT-TOP", "PT-CHILD", "PT-ROLL"}
    assert all(n["status"] == "REQUESTED" for n in mine)
    # 적용일은 신고일보다 앞설 수 없다(DB CHECK) — 지난 적용일은 오늘로 맞춘다.
    assert all(n["effectiveOn"] >= n["requestedOn"] for n in mine)


def test_e_takeaway_shows_who_reflected_what(released):
    """PD-11 — 각 솔루션에게 되물어 만든다. 가져가지 않은 칸은 비어 있다."""
    client, created, _, eco_no = released
    _post(client, created, "/api/v1/erp/plm-imports", {"partNos": ["PT-TOP"]})
    _post(
        client,
        created,
        "/api/v1/mes/plm-imports",
        {"partNos": ["PT-TOP", "PT-CHILD"]},
    )
    _made(client, created, "/api/v1/mes/plm-bom-imports", {"partNo": "PT-TOP"})
    _made(
        client,
        created,
        "/api/v1/qms/plm-imports",
        {"ecoNo": eco_no, "changeType": "METHOD"},
    )

    found = _data(client, f"{PLM}/takeaway")
    assert found["sourceOff"] == []
    top = next(p for p in found["parts"] if p["partNo"] == "PT-TOP")
    assert top["erp"]["current"] is True and top["mes"]["current"] is True
    assert top["wms"] is None
    assert top["bom"]["localCode"].startswith("BOM-PT-TOP-A")
    child = next(p for p in found["parts"] if p["partNo"] == "PT-CHILD")
    assert child["erp"] is None and child["bom"] is None
    assert found["ecos"][0]["ecoNo"] == eco_no
    assert len(found["ecos"][0]["noticeCodes"]) == 3


def test_f_an_off_solution_is_unknown_not_zero(released):
    """꺼진 솔루션은 '안 가져감'이 아니라 '모름'이다 — 칸을 0으로 채우지 않는다."""
    client, created, _, _ = released
    _post(client, created, "/api/v1/wms/plm-imports", {"partNos": ["PT-TOP"]})
    _module(client, created, "wms", False)
    found = _data(client, f"{PLM}/takeaway")
    assert "wms" in found["sourceOff"]
    assert all(p["wms"] is None for p in found["parts"])


def test_g_overview_counts_what_is_waiting(released):
    """PD-01 — 배포·작업 중·열린 요청과 **승인하고 아직 배포하지 않은 지시**."""
    client, created, made, _ = released
    found = _data(client, f"{PLM}/overview")
    assert found["partCount"] == 3 and found["releasedCount"] == 3
    assert found["draftCount"] == 0 and found["waitingEcos"] == []

    _made(
        client, created, f"{PLM}/parts/{made['PT-TOP']['part']}/revisions"
    )  # B 작업 중
    eco = _made(
        client, created, f"{PLM}/ecos", {"title": "2차", "description": "치수 변경"}
    )
    after = _data(client, f"{PLM}/overview")
    assert after["draftCount"] == 1 and after["openEcoCount"] == 1
    assert eco["ecoNo"] not in [e["ecoNo"] for e in after["waitingEcos"]]
