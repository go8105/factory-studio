"""PLM-1b: PLM이 소비·제공하는 교차 조회 함수 (DSN-24 §6).

PLM은 ERP 표준 단가와 MES 진행 작업지시를 읽어 원가·영향을 보여 주고, **배포한 리비전**을 내준다.
**PLM은 남의 스키마에 쓰지 않는다**(Q1) — MES·ERP·WMS·QMS가 "가져오기"로 자기 마스터에 반영한다.
여기서 보는 것은 그 계약이다. 꺼진 솔루션은 None이고, 어느 함수도 상대의 행을 건드리지 않는다.
"""

from datetime import UTC, date, datetime

import pytest
from fs.common.auth import AuthContext
from fs.erp import interface as erp
from fs.mes import interface as mes
from fs.plm import interface as plm
from fs.qms import interface as qms
from fs.wms import interface as wms
from sqlalchemy import text

# PLM 시드는 1g에 생긴다. 받는 쪽 넷은 시드가 필요하다(품목·작업지시·단가).
# PLM은 **빈 채로 열어 둔다** — 복사 표시가 없으면 module_available이 '꺼짐'으로 본다(W0-1).
SEEDS = ("erp", "mes", "wms", "qms")
EMPTY_MODULES = ("plm",)

MONTH = "2026-12"
# 배포 시각은 한국 날짜로 센다. UTC로 적어도 같은 달 안이어야 한다.
RELEASED = datetime(2026, 12, 10, 3, 0, tzinfo=UTC)
LATER = datetime(2026, 12, 20, 3, 0, tzinfo=UTC)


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


def _insert(connection, context, table: str, **values) -> int:
    columns = ", ".join(["workspace_id", "generation_id", *values])
    binds = ", ".join([":w", ":g", *(f":{k}" for k in values)])
    return connection.execute(
        text(f"INSERT INTO {table} ({columns}) VALUES ({binds}) RETURNING id"),
        {**_scope(context), **values},
    ).scalar_one()


def _eco(connection, context, no, status="RELEASED", released_at=RELEASED) -> int:
    """배포 ECO. 배포 리비전은 ECO 없이는 생기지 못한다(DB CHECK)."""
    done = status in ("APPROVED", "RELEASED")
    return _insert(
        connection,
        context,
        "plm.eco",
        eco_no=no,
        title=f"{no} 설계 변경",
        description="합성 변경 사유",
        effective_on=date(2026, 12, 15),
        status=status,
        reviewer_name="검토자 가" if done else None,
        approved_at=released_at if done else None,
        released_at=released_at if status == "RELEASED" else None,
    )


def _part(connection, context, part_no, name, class_id=None) -> int:
    return _insert(
        connection,
        context,
        "plm.part",
        part_no=part_no,
        name=name,
        class_id=class_id,
        unit="EA",
    )


def _revision(connection, context, part, rev, status, **values) -> int:
    return _insert(
        connection,
        context,
        "plm.part_revision",
        part_id=part,
        rev=rev,
        status=status,
        **values,
    )


@pytest.fixture
def design(scoped):
    """부품 셋과 배포 리비전 하나. 상위 PT-100(B 배포) → PT-200·PT-300, 대체품 PT-300."""
    engine, context = scoped
    with engine.begin() as connection:
        klass = _insert(connection, context, "plm.part_class", code="MECH", name="기구")
        eco = _eco(connection, context, "ECO-0001")
        top = _part(connection, context, "PT-100", "커넥터 하우징", klass)
        child = _part(connection, context, "PT-200", "핀")
        alt = _part(connection, context, "PT-300", "핀(대체)")
        # A는 폐기본, B가 현재 배포본이다. 품목당 배포는 하나뿐(UK_PARTIAL).
        _revision(
            connection,
            context,
            top,
            "A",
            "OBSOLETE",
            eco_id=eco,
            released_at=RELEASED,
            obsoleted_at=LATER,
        )
        head = _revision(
            connection,
            context,
            top,
            "B",
            "RELEASED",
            eco_id=eco,
            released_at=LATER,
            material="PBT",
            unit_weight_kg="0.0450",
            dimensions="30x20x10",
            color="흑색",
            surface="무도금",
            spec_note="합성 사양",
        )
        # 작업 중 리비전은 밖으로 나가지 않는다.
        _revision(connection, context, child, "A", "WORKING")
        line = _insert(
            connection,
            context,
            "plm.bom_line",
            parent_revision_id=head,
            line_no=1,
            child_part_id=child,
            qty="2.000000",
            unit="EA",
        )
        _insert(
            connection,
            context,
            "plm.substitute",
            bom_line_id=line,
            substitute_part_id=alt,
            priority=1,
        )
        _insert(
            connection,
            context,
            "plm.eco_item",
            eco_id=eco,
            part_revision_id=head,
            change_note="재질 변경",
        )
    return engine, context


def test_a_plm_off_gives_none(design):
    """PLM을 끄면 네 함수 모두 None이다. 빈 목록('아직 배포한 것이 없다')과 구분된다."""
    engine, context = design
    with engine.begin() as connection:
        assert plm.enabled(connection, context) is True
        assert len(plm.released_parts(connection, context)) == 1
        _disable(connection, context, "plm")
        assert plm.enabled(connection, context) is False
        assert plm.released_parts(connection, context) is None
        assert plm.released_bom(connection, context, "PT-100") is None
        assert plm.eco_releases(connection, context) is None
        assert plm.monthly_summary(connection, context, MONTH) is None


def test_b_released_parts_hides_working_revisions(design):
    """배포본만 나간다. 작업 중·폐기본은 빠지고 사양 속성은 리비전에서 온다."""
    engine, context = design
    with engine.begin() as connection:
        rows = plm.released_parts(connection, context)
        assert [r["partNo"] for r in rows] == ["PT-100"]
        got = rows[0]
        assert got["rev"] == "B"
        assert got["material"] == "PBT"
        assert got["unitWeightKg"] == "0.0450"
        assert got["classCode"] == "MECH"
        assert got["ecoNo"] == "ECO-0001"
        # since는 그 시각 뒤에 배포한 것만 — 폐기한 A의 시각으로는 B만 남는다.
        assert len(plm.released_parts(connection, context, since=RELEASED)) == 1
        assert plm.released_parts(connection, context, since=LATER) == []


def test_c_released_bom_carries_substitutes(design):
    """현재 배포본의 구성과 대체 부품. 모르는 부품이면 None이고 꺼짐과는 enabled()로 가린다."""
    engine, context = design
    with engine.begin() as connection:
        bom = plm.released_bom(connection, context, "PT-100")
        assert bom["rev"] == "B"
        assert [line["childPartNo"] for line in bom["lines"]] == ["PT-200"]
        assert bom["lines"][0]["qty"] == "2.000000"
        assert [s["partNo"] for s in bom["lines"][0]["substitutes"]] == ["PT-300"]
        # 폐기본도 리비전을 대면 읽을 수 있다. 구성이 없으면 lines는 빈 목록이다.
        assert plm.released_bom(connection, context, "PT-100", "A")["lines"] == []
        assert plm.released_bom(connection, context, "PT-999") is None
        # 작업 중 리비전은 대어도 나오지 않는다.
        assert plm.released_bom(connection, context, "PT-200") is None


def test_d_eco_releases_feed_qms(design):
    """배포한 ECO만 QMS 4M 후보가 된다. 검토 중 ECO는 빠진다."""
    engine, context = design
    with engine.begin() as connection:
        _eco(connection, context, "ECO-0002", status="REVIEW", released_at=None)
        rows = plm.eco_releases(connection, context)
        assert [r["ecoNo"] for r in rows] == ["ECO-0001"]
        assert rows[0]["effectiveOn"] == "2026-12-15"
        assert rows[0]["parts"] == [
            {"partNo": "PT-100", "rev": "B", "changeNote": "재질 변경"}
        ]
        assert plm.eco_releases(connection, context, since=RELEASED) == []


def test_e_monthly_summary_counts_the_release_month(design):
    """배포는 그 달 것만, 열린 ECR·진행 프로젝트는 지금 상태다."""
    engine, context = design
    with engine.begin() as connection:
        _insert(
            connection,
            context,
            "plm.ecr",
            ecr_no="ECR-0001",
            title="핀 재질 검토",
            reason="원가 절감",
            requested_by="설계 가",
            requested_on=date(2026, 12, 1),
            status="OPEN",
        )
        _insert(
            connection,
            context,
            "plm.project",
            project_no="PJ-0001",
            name="신형 커넥터",
            owner_name="설계 나",
            start_on=date(2026, 11, 1),
            target_on=date(2027, 3, 1),
            status="ACTIVE",
        )
        summary = plm.monthly_summary(connection, context, MONTH)
        assert summary["releasedPartCount"] == 1
        assert summary["releasedEcoCount"] == 1
        assert summary["openEcrCount"] == 1
        assert summary["activeProjectCount"] == 1
        assert (
            plm.monthly_summary(connection, context, "2026-11")["releasedEcoCount"] == 0
        )


def test_f_erp_standard_costs_skip_what_it_cannot_price(scoped):
    """단가가 없는 품목은 0이 아니라 **키가 없다**. ERP를 끄면 None."""
    engine, context = scoped
    with engine.begin() as connection:
        codes = (
            connection.execute(
                text(
                    "SELECT item_code FROM erp.item WHERE workspace_id=:w "
                    "AND generation_id=:g ORDER BY item_code"
                ),
                _scope(context),
            )
            .scalars()
            .all()
        )
        connection.execute(
            text(
                "UPDATE erp.item SET standard_cost=NULL WHERE workspace_id=:w "
                "AND generation_id=:g AND item_code=:c"
            ),
            {**_scope(context), "c": codes[0]},
        )
        connection.execute(
            text(
                "UPDATE erp.item SET standard_cost=1500 WHERE workspace_id=:w "
                "AND generation_id=:g AND item_code=:c"
            ),
            {**_scope(context), "c": codes[1]},
        )
        found = erp.standard_costs(connection, context, [codes[0], codes[1], "NOPE"])
        assert codes[0] not in found
        assert found[codes[1]] == "1500.0000"
        assert "NOPE" not in found
        assert erp.standard_costs(connection, context, []) == {}
        _disable(connection, context, "erp")
        assert erp.standard_costs(connection, context, codes) is None


def test_g_mes_open_work_orders_count_what_is_still_running(scoped):
    """끝났거나 취소된 작업지시는 세지 않는다. 0건인 품목은 키가 없다."""
    engine, context = scoped
    with engine.begin() as connection:
        rows = connection.execute(
            text(
                "SELECT i.item_code, o.status, count(*) n FROM mes.work_order o "
                "JOIN mes.item i ON i.workspace_id=o.workspace_id "
                " AND i.generation_id=o.generation_id AND i.id=o.item_id "
                "WHERE o.workspace_id=:w AND o.generation_id=:g "
                "GROUP BY i.item_code, o.status"
            ),
            _scope(context),
        ).all()
        open_by_item: dict[str, int] = {}
        for code, status, n in rows:
            if status in ("draft", "released", "in_progress"):
                open_by_item[code] = open_by_item.get(code, 0) + n
        codes = sorted({code for code, _, _ in rows})
        found = mes.open_work_orders_by_item(connection, context, codes)
        assert found == open_by_item
        assert all(n > 0 for n in found.values())
        assert mes.open_work_orders_by_item(connection, context, []) == {}
        _disable(connection, context, "mes")
        assert mes.open_work_orders_by_item(connection, context, codes) is None


def test_h_plm_imports_have_one_shape_everywhere(scoped):
    """가져가기 현황은 네 솔루션이 같은 모양으로 답한다. QMS만 품목이 아니라 ECO다."""
    engine, context = scoped
    with engine.begin() as connection:
        for table in ("erp.item", "mes.item", "wms.item"):
            connection.execute(
                text(
                    f"UPDATE {table} SET plm_part_no='PT-100', plm_revision='B' "
                    "WHERE workspace_id=:w AND generation_id=:g AND id = ("
                    f"  SELECT min(id) FROM {table} "
                    "   WHERE workspace_id=:w AND generation_id=:g)"
                ),
                _scope(context),
            )
        connection.execute(
            text(
                "UPDATE mes.bom_version SET plm_bom_ref='PT-100:B' "
                "WHERE workspace_id=:w AND generation_id=:g AND id = ("
                "  SELECT min(id) FROM mes.bom_version "
                "   WHERE workspace_id=:w AND generation_id=:g)"
            ),
            _scope(context),
        )
        _insert(
            connection,
            context,
            "qms.change_notice",
            cn_no="CN-PLM-001",
            change_type="MATERIAL",
            item_code="FG-C100",
            description="ECO 배포에 따른 재질 변경",
            requested_on=date(2026, 12, 20),
            effective_on=date(2026, 12, 24),
            status="REQUESTED",
            plm_eco_no="ECO-0001",
        )

        keys = {"kind", "ref", "revision", "localCode", "localName"}
        for name, module in (
            ("erp", erp),
            ("mes", mes),
            ("wms", wms),
            ("qms", qms),
        ):
            rows = module.plm_imports(connection, context)
            assert rows, name
            assert all(set(r) == keys for r in rows), name
            assert all(r["ref"] for r in rows), name

        assert [r["kind"] for r in erp.plm_imports(connection, context)] == ["PART"]
        assert sorted(r["kind"] for r in mes.plm_imports(connection, context)) == [
            "BOM",
            "PART",
        ]
        bom = next(
            r for r in mes.plm_imports(connection, context) if r["kind"] == "BOM"
        )
        assert (bom["ref"], bom["revision"]) == ("PT-100", "B")
        eco = qms.plm_imports(connection, context)[0]
        assert (eco["kind"], eco["ref"], eco["revision"]) == ("ECO", "ECO-0001", None)

        for name, module in (("erp", erp), ("mes", mes), ("wms", wms), ("qms", qms)):
            _disable(connection, context, name)
            assert module.plm_imports(connection, context) is None, name
