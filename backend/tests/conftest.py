from __future__ import annotations

import os
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import date
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from fs.common.db import reset_engine
from fs.core.service import _business_table_order, _cleanup_plan
from fs.main import create_app
from seed.copy import SCHEMAS, copy_module_seed
from seed.generate import create_template
from sqlalchemy import Engine, create_engine, inspect, text
from sqlalchemy.engine import make_url


def pytest_configure(config: pytest.Config) -> None:
    """W0-2 병렬(pytest-xdist): 작업자마다 테스트 DB를 복제해 쓴다(전체 DB를 비우는 테스트가 서로 겹치지 않게).

    원본 `*_test` DB를 템플릿으로 `<원본>_<gwN>_test`를 새로 만들고 TEST_DATABASE_URL을 바꾼다.
    원본은 마이그레이션을 마친 상태여야 하고, 복제하는 동안 원본에 다른 접속이 없어야 한다.
    """
    worker = getattr(config, "workerinput", {}).get("workerid")
    url = os.environ.get("TEST_DATABASE_URL")
    if not worker or not url:
        return
    base = make_url(url)
    database = base.database or ""
    if not database.endswith("_test"):
        raise pytest.UsageError("TEST_DATABASE_URL database must end in _test")
    clone = f"{database.removesuffix('_test')}_{worker}_test"
    admin = create_engine(base.set(database="postgres"), isolation_level="AUTOCOMMIT")
    with admin.connect() as connection:
        # 같은 원본을 동시에 템플릿으로 쓰면 실패하므로 작업자끼리 직렬화한다.
        connection.execute(
            text("SELECT pg_advisory_lock(hashtext('fs-test-db-clone'))")
        )
        try:
            connection.execute(text(f'DROP DATABASE IF EXISTS "{clone}" WITH (FORCE)'))
            connection.execute(text(f'CREATE DATABASE "{clone}" TEMPLATE "{database}"'))
        finally:
            connection.execute(
                text("SELECT pg_advisory_unlock(hashtext('fs-test-db-clone'))")
            )
    admin.dispose()
    os.environ["TEST_DATABASE_URL"] = base.set(database=clone).render_as_string(
        hide_password=False
    )


@pytest.fixture(scope="session")
def db_engine() -> Iterator[Engine]:
    url = os.environ.get("TEST_DATABASE_URL")
    if not url:
        pytest.skip("TEST_DATABASE_URL is required")
    if not (make_url(url).database or "").endswith("_test"):
        raise pytest.UsageError("TEST_DATABASE_URL database must end in _test")
    engine = create_engine(url)
    yield engine
    engine.dispose()


def _truncate_database(engine: Engine) -> None:
    with engine.begin() as connection:
        tables = [
            f'"{schema}"."{table}"'
            for schema in ("core", "mes", "erp", "fems")
            for table in inspect(connection).get_table_names(schema=schema)
        ]
        connection.execute(
            text(f"TRUNCATE {','.join(tables)} RESTART IDENTITY CASCADE")
        )


@pytest.fixture
def clean_database(db_engine: Engine) -> Iterator[Engine]:
    """Legacy seed/portal tests own the whole database, before guest_template starts."""
    _truncate_database(db_engine)
    yield db_engine
    _truncate_database(db_engine)


@pytest.hookimpl(trylast=True)
def pytest_collection_modifyitems(items: list[pytest.Item]) -> None:
    """Run whole-database fixtures before the shared-template session, even with CLI file order."""
    for item in items:
        fixtures = set(getattr(item, "fixturenames", ()))
        if "guest_template" in fixtures and fixtures.intersection(
            {"clean_database", "common_env", "seed_env"}
        ):
            raise pytest.UsageError(
                f"{item.nodeid}: whole-DB and guest fixtures cannot mix"
            )
    items.sort(key=lambda item: "guest_template" in getattr(item, "fixturenames", ()))


@dataclass(frozen=True)
class GuestTemplate:
    engine: Engine
    workspace_id: int
    business_tables: tuple[str, ...]


def _template_snapshot(template: GuestTemplate) -> tuple[str, ...]:
    tables = (
        *template.business_tables,
        "core.workspace",
        "core.data_generation",
        "core.workspace_module",
    )
    with template.engine.connect() as connection:
        return tuple(
            connection.execute(
                text(
                    "SELECT md5(COALESCE(string_agg(row_to_json(t)::text, '' ORDER BY id), '')) "
                    f"FROM {table} t WHERE {'id' if table == 'core.workspace' else 'workspace_id'}=:w"
                ),
                {"w": template.workspace_id},
            ).scalar_one()
            for table in tables
        )


# 한 트랜잭션이 잡는 표의 수. 230개 표를 한 번에 지우면 작업자 10개가 동시에 쓰는
# 공유 잠금표가 바닥나 "out of shared memory"가 난다(max_locks_per_transaction).
# 자식 → 부모 순서는 그대로 두고 중간에 커밋만 한다 — 순서가 지켜지면 나눠 지워도 같다.
_CLEANUP_CHUNK = 40


def _delete_test_guests(template: GuestTemplate) -> None:
    """Remove all guests created by this test, including extra clients and retired generations."""
    with template.engine.connect() as connection:
        guests = (
            connection.execute(
                text("SELECT id FROM core.workspace WHERE workspace_kind='GUEST'")
            )
            .scalars()
            .all()
        )
        if not guests:
            return
        # 서로를 가리키는 FK(재작업 지시 ↔ LOT)는 먼저 비워 고리를 끊는다 — 제품 정리와 같은 순서.
        cycles = _cleanup_plan(connection)[1]
    params = {"guests": guests}
    statements = [
        f"UPDATE {table_name} SET "
        + ",".join(f"{c}=NULL" for c in columns)
        + " WHERE workspace_id=ANY(:guests)"
        for table_name, columns in cycles
    ]
    # Resolve the FK order once per session; self-references are deleted in one statement.
    statements += [
        f"DELETE FROM {table} WHERE workspace_id=ANY(:guests)"
        for table in reversed(template.business_tables)
    ]
    statements += [
        f"DELETE FROM core.{table} WHERE workspace_id=ANY(:guests)"
        for table in (
            "holiday",
            "request_receipt",
            "audit_event",
            "job_run",
            "workspace_module",
        )
    ]
    statements += [
        "UPDATE core.workspace SET active_generation_id=NULL WHERE id=ANY(:guests)",
        "DELETE FROM core.data_generation WHERE workspace_id=ANY(:guests)",
        "DELETE FROM core.workspace WHERE id=ANY(:guests)",
    ]
    for start in range(0, len(statements), _CLEANUP_CHUNK):
        with template.engine.begin() as connection:
            for sql in statements[start : start + _CLEANUP_CHUNK]:
                connection.execute(text(sql), params)


@pytest.fixture(scope="session")
def guest_template(db_engine: Engine) -> Iterator[GuestTemplate]:
    """One seed generation for all guest-space tests; legacy destructive fixtures run first."""
    _truncate_database(db_engine)
    with db_engine.begin() as connection:
        workspace_id, _, _ = create_template(connection, date(2026, 9, 24))
        tables = tuple(_business_table_order(connection))
    template = GuestTemplate(db_engine, workspace_id, tables)
    snapshot = _template_snapshot(template)
    yield template
    assert _template_snapshot(template) == snapshot, (
        "A guest test modified the shared template"
    )
    with db_engine.connect() as connection:
        assert (
            connection.execute(
                text("SELECT count(*) FROM core.workspace WHERE workspace_kind='GUEST'")
            ).scalar_one()
            == 0
        )


# W0-1 지연 복사: 테스트 파일이 쓰는 솔루션 + 그 솔루션이 interface로 읽는 솔루션(직접 제공자)만 미리 복사한다.
# interface는 다른 interface를 다시 부르지 않으므로(FS-030 §3) 직접 제공자로 충분하다.
PROVIDERS = {
    "mes": ("qms",),
    "erp": ("gw", "wms", "mes", "hr"),
    "fems": ("mes", "hr"),
    "qms": ("mes", "spc", "wms"),
    "wms": ("erp", "mes"),
    "bems": ("fems",),
    "spc": ("mes",),
    "gw": ("erp",),
    # POP는 스캔할 때 MES·WMS에 "이 바코드가 무엇인가"를 묻는다(DSN-22 §6).
    "pop": ("mes", "wms"),
    # TMS는 배차 대상(ERP 출하지시)·피킹 완료(WMS)·단위 중량(MES)을 읽는다(DSN-23 §6).
    "tms": ("erp", "wms", "mes"),
    # PLM은 표준 단가(ERP)·진행 작업지시(MES)와 네 솔루션의 가져가기 현황을 읽는다(DSN-24 §6).
    "plm": ("erp", "mes", "wms", "qms"),
    # CRM은 수주·매출·채권(ERP)·고객 클레임(QMS)·배송(TMS)을 읽는다(DSN-25 §6).
    "crm": ("erp", "qms", "tms"),
    # SCM은 출하·발주(ERP)·능력·생산계획(MES)·재고·입고(WMS)·공급처 등급(QMS)·
    # 파이프라인(CRM)을 읽는다(DSN-26 §6).
    "scm": ("erp", "mes", "wms", "qms", "crm"),
}


def _test_seeds(request: pytest.FixtureRequest) -> tuple[str, ...]:
    """모듈 변수 SEEDS가 있으면 그것, test_<솔루션>… 파일이면 그 솔루션 + 제공자, 나머지는 전체."""
    declared = getattr(request.module, "SEEDS", None)
    if declared is not None:
        return tuple(declared)
    name = request.module.__name__.rsplit(".", 1)[-1].removeprefix("test_")
    solution = name.split("_", 1)[0]
    if solution in PROVIDERS:
        return (solution, *PROVIDERS[solution])
    return SCHEMAS


def _copy_seeds(engine: Engine, workspace_id: int, modules: tuple[str, ...]) -> None:
    with engine.begin() as connection:
        for module in modules:
            copy_module_seed(connection, workspace_id, module)


def _lock_empty(engine: Engine, workspace_id: int, modules: tuple[str, ...]) -> None:
    """시드 없이 시작하고 싶은 솔루션을 '복사 끝'으로 표시한다.

    표시해 두지 않으면 화면을 처음 열 때 지연 복사가 시드를 넣는다(W0-1).
    """
    if not modules:
        return
    with engine.begin() as connection:
        generation_id = connection.execute(
            text("SELECT active_generation_id FROM core.workspace WHERE id=:w"),
            {"w": workspace_id},
        ).scalar_one()
        connection.execute(
            text(
                "UPDATE core.workspace_module SET seeded_generation_id=:g "
                "WHERE workspace_id=:w AND module_key=ANY(:keys)"
            ),
            {"w": workspace_id, "g": generation_id, "keys": list(modules)},
        )


@pytest.fixture
def guest_space(
    guest_template: GuestTemplate,
    monkeypatch: pytest.MonkeyPatch,
    request: pytest.FixtureRequest,
):
    """A fresh API-created guest per test; the immutable template survives guest cleanup."""
    engine = guest_template.engine
    monkeypatch.setenv("DATABASE_URL", engine.url.render_as_string(hide_password=False))
    monkeypatch.setenv("FS_TODAY", "2026-09-24")
    monkeypatch.setenv("GUEST_LIMIT", "10000")
    monkeypatch.setenv(
        "SESSION_SECRET", "fs018-synthetic-test-secret-at-least-32-characters"
    )
    reset_engine()
    try:
        with TestClient(create_app(), base_url="https://testserver") as client:
            response = client.post(
                "/api/v1/core/guest-sessions",
                json={"nickname": "테스트 게스트"},
                headers={"Idempotency-Key": str(uuid4())},
            )
            assert response.status_code == 201, response.text
            data = response.json()["data"]
            _copy_seeds(engine, data["workspaceId"], _test_seeds(request))
            _lock_empty(
                engine,
                data["workspaceId"],
                tuple(getattr(request.module, "EMPTY_MODULES", ())),
            )
            yield client, data, engine
    finally:
        reset_engine()
        _delete_test_guests(guest_template)
